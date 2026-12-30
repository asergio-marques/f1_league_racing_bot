# End-to-end specs

Each spec walks the whole bot through a part of a league's life, step by step, in test mode, and says
what it answers and posts at each. They are written for a person at a Discord server. Each that has a
script is played without one, against a fake Discord server, and that is how a release is tested. They
are **not** part of the pytest suite: pytest collects only `.py` files, and nothing in this folder is
one. Keep it that way — no Python, no `conftest.py`.

They check what the unit tests cannot: that a message really posts, that a role is really
granted, that a picture really draws. The logic itself is the suite's to check.

## Running them

They are for maintainers, before a release or after a change that touches what a league sees.

**By themselves.** The `e2e-tester` skill of a Claude Code session runs one spec, or all of them, has each
run judged, and brings back a report: each spec's result, and each finding with what is to blame and a
draft. On a release candidate it opens with the verdict (`CONTRIBUTING.md`, "Release candidates"). A
script alone is run with `python tools/e2e 00-base`, and says which steps did not go as expected.
`tools/e2e/__main__.py` says what it needs and what it leaves behind.

- The bot is the real one, unmodified, and its pictures are drawn by Inkscape. Only Discord's servers are
  faked, on the same machine: a run needs no token, reaches nothing outside, and touches no database of
  the checkout.
- **A script does what its spec says, by the same step numbers.** Each spec with a script names it. The two
  are always changed together, and a spec that names none cannot be run this way yet.
- It passes over what only a person needs, such as reloading Discord, and compares every reply, post and
  log line word for word.
- It cannot show how Discord's own app displays a message, or an outage of Discord's.

**By hand,** for whoever wants to, on a live test server; no release waits for it. You need to be able to
stop and start the bot on its host and delete files beside it. On the test server you are the owner or
hold Discord's Administrator permission, which `/bot init` needs, and hold the league admin role. The
`e2e-assist-live` skill can assist: you still type every command, and it starts and restarts the bot,
keeps the run's log and report, and checks what the bot posted and logged at each step against the spec.
It depends on a read-only helper bot, the logs and the reports kept on the host in `~/e2e-tests/`, outside
the repo.

## The specs, and the order to run them in

| Spec | What it does |
|---|---|
| [00-base.md](00-base.md) | Builds the base from no database file: the server's roles and channels, every module on, teams, and a two-division test season taken through its signup window — fake drivers signed up in bulk, then seated with one `/driver assign-bulk` — with its calendar, approved. Saves that state as a **locked backup**, then previews every picture kind once, as a league setting up its first season would. |
| [01-calendar-changes.md](01-calendar-changes.md) | Changes the calendar mid-season: rounds amended before and after their work begins, a calendar channel moved, rounds and then a division cancelled. |
| [02-points-and-syncs.md](02-points-and-syncs.md) | Works the points configurations, a mid-season amendment of the season's points, a round called off with standings up, and a standings channel moved. |
| [03-modules-off-and-on.md](03-modules-off-and-on.md) | Switches the modules off mid-season and on again once the season is cancelled, checking what each keeps. |
| [04-settings-and-teams.md](04-settings-and-teams.md) | Works the bot's own settings and the teams, then, the season cancelled, the team list and the signup settings a season fixes. |
| [05-image-config.md](05-image-config.md) | Works the image configuration (templates, asset folders, outputs, colours and driver portraits), checking each change by preview. |
| [06-signup-and-drivers.md](06-signup-and-drivers.md) | Opens signups mid-season, takes fake drivers through the real wizard with a league admin answering for them, reviews and seats them, and works `/driver sack`, `/driver move` and a pasted list of further seats. |
| [07-endings-and-a-new-league.md](07-endings-and-a-new-league.md) | Ends seasons short of completion, packs the bot and factory-resets it; then, from that fresh install, sets up a second league with no signup module and no reserves, its reviews refused once stale and a driver seated in two divisions. **It erases everything.** |
| [08-full-season.md](08-full-season.md) | Runs the season to completion: every forecast, check-in, submission, penalty and appeal of three rounds in two divisions, a driver racing in both, the attendance thresholds crossed, the results and standings syncs, what a standings channel keeps, an amendment, and the completion. |

Run **`00-base.md` first**, from no database file. It fixes, in its **Fixture** table, every
name and value the other specs reuse: channels, roles, divisions, teams and drivers.

**Every other spec restores the base first**, and run in this order they need it built only once.
Any of 01 to 07 may also be run alone, or in another order. The last two come last for a reason:

- `07-endings-and-a-new-league.md` erases everything the bot holds and deletes its messages, but
  leaves the saved backup, so the base can still be restored after it. The base's own posts are gone
  by then: where a later step says one of them is replaced, there is none left to delete.
- `08-full-season.md` completes the season, which switches test mode off and **deletes the saved
  backup**, lock and all. To save building the base again, copy `bot.bkup.db` and
  `scheduler.bkup.db` somewhere safe once `00-base.md` is done. To go back to them, stop the bot,
  copy the two into the bot host folder as `bot.staged.db` and `scheduler.staged.db`, and start the
  bot: it swaps them in as it starts, and the host's log says `Started on a restored database.`

## Restoring the base

Where the last run ended by restoring the base, its closing start of the bot having logged
`Started on a restored database.`, and nothing has been run since, the base is already in place:
skip these steps.

1. **Check that test mode is on:** `/test-mode backup status` answers. Every spec but the full season
   ends with it on, but a run broken off after its season was cancelled leaves it off, and the backup
   commands refuse. Only then, run `/season setup game_edition:25`, unless a season is already set
   up, and `/test-mode toggle`. **Never toggle while test mode is on:** switching it off deletes the
   backup.
2. `/test-mode backup restore`, and press **♻️ Restore** on the question it asks.
3. **Restart the bot.** A restore is only staged; the bot swaps the files in as it starts, so
   nothing changes until the restart. From a terminal, stop it and run it again; under a service,
   restart the service (`systemctl restart <unit>`). The host's log says
   `Started on a restored database.`
4. **Reload Discord** (Ctrl+R on desktop) once the bot is back: the restart swaps `/driver` and
   `/signup` to suit the restored state, and a client loaded before it may still offer the other
   forms.
5. Where posts of an earlier spec are in the way, `/test-mode purge` now clears those the restored
   base does not need. It is a convenience, and no spec checks it.

## How a step is written

Steps are numbered and grouped under headings. Each gives:

- **Do:** the exact command with the exact option values, or the exact text to paste, or the
  button to press. It is ready to paste: no value is left for the tester to work out, and a long
  run of commands stands together in one block, to copy in order. A long paste sent
  again unchanged is named by the step that gives it.
- **Expect:** what the bot answers, quoted **verbatim** from the string in `src/`:
  - **Reply** — the answer only you see;
  - **Posts** — what appears in each channel, by channel;
  - **Log** — the line written to the log channel.

Where a string carries a value — a size, a time, a mention, an id, a job number — it is shown as
`<placeholder: what it should be>`. Where a reply is long or a picture, the spec quotes the parts
that identify it (a title, a key line) and says so.

`<you>` in a log line stands for your server display name, in code, followed by your mention:
`` `Alex` (<@4242>) ``. In the log channel every mention is shown in code too, so it names without
notifying, and every line ends with a rule of `―` characters. Backticks round a name inside a
quoted string are the bot's own: Discord shows what they hold as code, and not the backticks.

**Set-up is not checked.** Where a step only gets the season to where the next one starts, it says
what to run and expects nothing.

**Wait for a step's last reply before the next step.** A change goes onto the bot's queue, and
asking for the same one again before the first has started is refused as a repeat.

### Writing or changing one

A run is slow, by hand above all, so a step has to earn its place:

1. **One step owns a behaviour, across all the specs.** Before adding one, look for a step in any
   spec that already tests the principle, and extend that instead. Where another spec needs the same
   action to get somewhere, it is a set-up line.
2. **A step checks a useful outcome, or an error a league would act on.** One refusal stands for each
   kind of mistake, and a mistake leagues are known to make has its own; how each refusal is worded
   is the unit tests' to check. So is test mode itself: the specs use it and do not test it.
3. **The change queue's first answer is never quoted.** It says the change is in hand, and the
   outcome replaces it within a second or so: quote the outcome.
4. **A step holds only what can be verified.** What neither `src/` nor a live run settles is left
   out: the part in doubt, or the whole step where nothing else is left to check. No step asks the
   tester to record what appears.
5. **A change to a step is a change to its script,** in the same commit, and neither is loosened to let a
   run pass. Where the spec and the bot disagree and nothing written settles it, neither is changed until
   the maintainer has decided.

## Dates

Rounds are dated in **2035**, written out, so that every command can be pasted as it stands. That
puts every round beyond the check-in notice and every weather phase deadline, which approval
requires. The base's rounds fall before British Summer Time begins, on 25 March 2035, so a time in
Europe/London is also UTC.

## Reporting a failure

After a run by hand, give three things: the **spec file**, the **step number**, and **what appeared
instead**, pasted whole — the reply, the post or the log line, not a summary of it. A screenshot helps
for a picture.

## What is in scope

**The bot's own behaviour only.** These specs assume a server set up as the Fixture says. A
Discord fault — a missing permission, a deleted channel, a role above the bot's own — is not a
failure of the bot, and a spec does not test for one. If a step fails because the server is not
as the Fixture says, put the server right and run the step again.

## Not covered

**Everything that needs a real driver.** The specs run in test mode, on fake drivers who have no
Discord account, so no driver presses a button, receives a role or is pinged: a step that would
grant a real driver a role, or need one to act for themselves, is not walked. Test mode keeps the
signup flow, and the specs walk it on fake drivers instead: `00-base.md` signs its drivers up in
bulk while its window is open, and `06-signup-and-drivers.md` takes fake drivers through the real
signup wizard, with a league admin answering each question for them, and works the `/driver`
commands, each taking a fake driver by mention or ID.

**What the bot does with a timer it missed while it was down.** Its moment cannot be timed by hand;
the unit tests cover it, and `/round rearm` and `/season rearm` with it.

## Keeping them true

When a command, an option or a message a spec quotes changes in `src/`, **correct the step in
the same change**, and its script with it. A spec quoting a string the bot no longer says is a spec that fails for the
wrong reason. A step the change makes redundant is removed.
