# 07 — Season endings, a fresh install, and a league without signups or reserves

The ways a season ends other than running it to completion, and the two ways the bot starts over:
`/season cancel` of the running base season, `/season abort` and `/season cancel` of a season not yet
raced, `/bot pack` and `/bot init` on the same server again, and `/bot factory-reset`. Then, from the
fresh install the reset leaves, a second league that never turns the signup module on and runs
without reserves: its configuration is confirmed straight into placements, its drivers are seated by
`/driver assign` straight from Not Signed Up, each of its two reviews is refused once the season has
changed since it was posted, one driver is seated in both divisions, and a league manager sets a
driver's nationality. Read [the README](README.md) first for the step format and how to report a
failure, and run [`00-base.md`](00-base.md) first: this spec reuses its **Fixture** throughout, and
its conventions.

Its script, `tools/e2e/specs/spec_07_endings_and_a_new_league.py`, runs these steps by itself, by the same numbers: change the two
together.

> **It erases everything but the saved backup.** Part E is a factory reset, which replaces
> the bot's database with a fresh one and deletes the bot's messages from the test server. The spec
> ends in a season of its own, from which the backup is restored as after any other spec.

## Why the parts come in this order

- **Part B** cancels Season #1, the base's running season: the one end an ongoing season has short
  of completing it.
- **Part C** sets up a season twice and ends it before it is raced: it aborts it in configuration,
  and cancels it in placements with test mode on, after a signup window. Either leaves nothing of
  the season, not even its number.
- **Part D** packs the bot, which a current season refuses, and claims the same server again with
  `/bot init`. The same server is allowed: a pack frees the claim, and `/bot init` then claims
  whichever server it is given on (`BotCog.handle_bot_init`, `ConfigService.claim_on`).
- **Part E** factory-resets the bot.
- **Parts F to I** build the second league from the fresh install. The base's season fixed the
  signup module **on** when its configuration was confirmed, so no restore reaches this case.

**You must be the server owner for Part E.** `/bot factory-reset` is the server owner's alone,
whatever roles or permissions anybody else holds (`channel_guard.server_owner_only`). If you do not
own the server, have the owner run step 11, with `<you>` standing for the owner.

**Allow the owner direct messages from server members** (Discord: the server's *Privacy Settings*,
*Direct Messages*). The factory reset reports its clean-up in a direct message; where it cannot send
one, the progress goes to the host's log alone, and step 11 says what changes.

**The saved backup is kept by every end here**, cancel, abort, pack and factory reset alike: none of
them deletes `bot.bkup.db`, `scheduler.bkup.db` or `backup.lock`. They are left in the bot host
folder at the end. `00-base.md` step 2 deletes them.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Reply:** is the outcome of the change; `<you>` in a log line is your display name and
mention.

**A refusal** is answered to you alone, and writes one line to `#bot-log`:

```
⛔ <what> refused for <you> — <reason>
```

`<what>` is the command in backticks and `<reason>` the reply's first line without the mark it
opens with. A step writes **Log:** with the whole line. A refusal changes nothing and posts
nothing.

**A view records nothing** in the log channel, a refusal of it included (`changes_nothing`).

**A refusal while no server is claimed goes to the host's log alone.** Between the pack (step 7)
and `/bot init` (step 8), and after the factory reset (step 11), the bot serves no server and has
no log channel, so a refusal is answered to you and written only to the host's log
(`channel_guard._refuse`, `bot_cog._refuse_on_host`).

**Optional checks on the host.** A few steps read the database where Discord shows nothing, with
the `sqlite3` command, from the bot host folder, while the bot runs. Skip them where the host has
no `sqlite3`; they are marked **Host check (optional)**.

**Under test mode `/driver` takes a driver as text**, a mention, and a team by its shorthand.

---

## Part A — Restoring the base

1. **Restore the base**, as [the README](README.md) sets out under "Restoring the base", and
   reload Discord.

---

## Part B — Cancelling Season #1

Season #1 is ongoing, nothing advanced. A cancellation is a league admin's, and announces itself in
every division before it records the season's end (`cancellation_changes`, `season_cancel_change`).

2. **Do:** `/season cancel`, then press `🗑️ Cancel the season` on its panel.

   **Expect:**
   - **Reply:** `✅ Season cancelled.`, followed, where a picture drew with notices, by a blank line
     and a `⚠️ **Image notices**` section naming each attendance sheet, standings table and calendar
     with its notices; then, after a blank line, the reload notice, the cancellation having
     swapped `/driver` and `/signup` back; and last, after another or in a
     message of its own where the reply is too long for one, that weather's notes are up:
     ```
     🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just changed. Reloading clears every reply only you can see, this one included.

     ✅ Saved, and the season cancellation note of **Division 1** and the season cancellation note of **Division 2** are posted.
     ```
   - **Posts**, for each division in turn, Division 1 then Division 2 (`N` being its number):
     - `#dN-rsvp`:
       ```
       <@&<Division N role id>>
       📢 **Season Cancelled**
       The season has been cancelled. There are no further check-ins to answer.
       ```
     - `#dN-weather`:
       ```
       📢 **Season Cancelled**
       No further weather forecasts will be posted this season.
       ```
     - `#dN-results`:
       ```
       📢 **Season Cancelled**
       No further results will be posted this season.
       ```
     - `#dN-calendar`: the division's calendar, posted again as a picture with every round covered
       by its cancellation overlay, and the calendar posted at the base's approval deleted.
     - `#dN-attendance`: the opening attendance sheet, posted again as a picture, no round having
       been scored: every racing driver on zero, the **heading of every round veiled**, a dark panel
       with a red cross over its number and flag; then the sheet posted at the base's approval
       deleted.
     - `#dN-standings`: the opening classification, posted again as two pictures, drivers then
       teams, no round having been raced: all on zero, the heading of every round veiled in both in
       the same way; then the two posted at the base's approval deleted. No notice.
     - Nothing in `#dN-lineup`.
   - **Roles:** none taken. Fake drivers hold none.
   - **Log:** `<you> | /season cancel | Success`, and nothing beneath it: no check-in call stood.
   - **Test mode is off**, and every fake driver kept, at Not Signed Up, hidden while it is off.
     **The saved backup is kept**: `bot.bkup.db`, `scheduler.bkup.db` and `backup.lock` are still in
     the bot host folder. Completing a season deletes it; cancelling does not.
   - **Host check (optional):**
     `sqlite3 bot.db "SELECT season_number, status, stage FROM seasons;"` answers
     `1|CANCELLED|CANCELLED`: the season is **archived, not deleted**.
     `sqlite3 bot.db "SELECT season_number, division_name, cancelled, COUNT(*) FROM driver_history_entries GROUP BY 1, 2, 3;"`
     answers `1|Division 1|1|24` and `1|Division 2|1|21`: each fake driver keeps a history entry for
     the division they were placed in, **marked cancelled**
     (`write_driver_history_entries_on`, `force_cancelled`).

---

## Part C — Ending a season before it is raced

A season not yet raced is ended **as if it had never been**: it is deleted with every record of it,
and takes no number (`season_end_changes.season_abort_change`). `/season abort` ends it in
configuration or waiting, before its signup window first opens, and `/season cancel` from then on,
in signups or placements. Each is shown once.

3. **In configuration.** Run `/season setup game_edition:25`, which sets up **Season #2 (F1 25)**.
   **Do:** `/season abort`, then press `⛔ Abort the season` on its panel.

   **Expect:**
   - **Panel**, to you alone: a question naming season 2 and what its abort does, ending
     `**This cannot be undone.**`, with the buttons `⛔ Abort the season` and `Keep it`; it lapses after two
     minutes. Nothing is changed yet, and nothing logged.
   - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
   - **Reply:** ``✅ The season has been aborted. Nothing of it remains, and a new season may be set up with `/season setup`.``
   - **Posts:** nothing. No signup window stood open, and test mode is off.
   - **Log:**
     ```
     <you> | /season abort | Success
       drivers returned to Not Signed Up: 0
       drivers deleted: 0
     ```

4. **The abort took no number.** **Do:** `/season setup game_edition:25`

   **Expect:** **Season #2 (F1 25)** again. The aborted season was deleted whole; a season
   cancelled once raced is kept, so the number after Season #1 is still 2
   (`SeasonService.begin_setup_on`).

5. **Season #2 brought into placements, in test mode.** **Do**, one after another:
   1. `/test-mode toggle`, then **reload Discord**, once you have read the reply;
   2. `/results config append name:Standard`;
   3. `/season config-review`, then, within five minutes, press **✅ Confirm configuration**;
   4. `/signup open`;
   5. `/test-mode roster sign-up-bulk`: paste the following and submit;

      ```
      9000000000000000047,Bruno Bianchi,
      9000000000000000003,Carlos Cortes,Spanish
      ```
   6. `/signup close`.

   **Expect:**
   - The toggle's reply names no `📌 Added default point configs`: the server already holds
     `Standard` and `Half Points`.
   - The signup's reply: ``✅ Signed up and approved **2** fake driver(s). Close signups with `/signup close`, then seat each with `/driver assign`.``
     Bruno Bianchi is created, his nationality left blank as the form allows, and Carlos Cortes,
     kept from Season #1, is taken as he stands, keeping his ID, name and history.
   - The season is in placements, both drivers Unassigned.

6. **Do:** `/season cancel`, then press `🗑️ Cancel the season` on its panel.

   **Expect:**
   - **Reply:** ``✅ The season has been cancelled. Nothing of it remains, and a new season may be set up with `/season setup`.``
     After a blank line the reply ends with the reload notice, the cancel of a test season having
     swapped `/driver` and `/signup` back (step 3's, of a season in no test mode, ends with none):
     ```
     🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just changed. Reloading clears every reply only you can see, this one included.
     ```
     Reload Discord then: step 10 uses `/signup`.
   - **Posts:** nothing. No signup window stands open, and under test mode the cancel first clears
     what test mode posted, and nothing was posted. Nothing is posted to the division's channels:
     a season cancelled before it is raced is ended as an abort ends one.
   - **Roles:** none taken. Fake drivers hold none.
   - **Log:**
     ```
     <you> | /season cancel | Success
       drivers returned to Not Signed Up: 2
       drivers deleted: 0
     ```
     Both drivers, Unassigned, are returned to Not Signed Up. The pass deletes only real drivers
     who never raced, so no fake driver is deleted (`run_driver_pass_on`).
   - **Test mode is off**, every fake driver is kept, hidden while it is off, and **the saved backup
     is kept**.

---

## Part D — Packing the bot, and claiming the server again

No season is live and test mode is off. A pack readies the bot to serve the league from another
server: what is the league's it keeps, what is the server's it clears, and it touches nothing in
Discord (`pack_service`). Here the "other" server is this one again: `/bot init` claims whichever
server it is given on once the claim is free.

### The pack

7. **Do:** `/bot pack`, then press `📦 Pack` on its panel.

   **Expect:**
   - **Panel**, to you alone: a question naming what the pack clears and that the bot will no longer serve this server, ending
     `**This cannot be undone.**`, with the buttons `📦 Pack` and `Keep it`; it lapses after two
     minutes. Nothing is changed yet, and nothing logged.
   - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
   - **Log**, written as the pack begins, before it clears the log channel:
     ```
     <you> | /bot pack | Pack under way
       Clearing the four bot settings, the base and driver roles, the team roles, the hub and signup channels, the signup wizards, undelivered messages and scheduled jobs. The bot will no longer serve this server; `/bot init` on another claims it.
     ```
     It is the last line the log channel takes until step 8: once the pack is done there is no
     log channel.
   - **Reply:**
     ```
     ✅ The bot no longer serves this server.
     Cleared: the four bot settings, the base role and the driver role, **12** team role(s), the hub channel, the signup channel, **0** signup wizard(s), **<n: undelivered log lines, 0 unless one was waiting for a retry>** undelivered message(s) and **<n: scheduled jobs>** scheduled job(s).
     Kept: every driver, past seasons, the team list, points configurations and module settings.
     Run `/bot init` on the league's new server to claim it. The bot's messages stay on this server, and their buttons now refuse.
     ```
     Twelve team roles: the eleven teams' and the Reserve team's, which `/team modify team:Reserve` keeps
     in the same table (`team_changes`, `TeamRoleService.set_team_role_config_on`). No signup
     wizard: nobody signed up through the wizard, and a fake driver's signup is made without one
     (`signup/services/fake_signups.py`).
     The scheduled jobs cleared are **0**, or **1** where this step comes within five minutes of
     step 5's review, whose `review_expiry` timer is then still armed. Any other number names
     jobs that outlived the season. The results module's sweep of lapsed amendments is kept and not
     counted.
   - **Nothing in Discord changed.** Every post stands: the lineups `00-base.md` step 33 posted,
     the cancellation notices, standings, attendance sheets and calendars of step 2,
     and the `🔒 Signups are now closed.` notice in `#signup`. The pack changes the database alone.

### Claiming the server again

8. **Do:** `/bot init manager_role:@League Manager league_admin_role:@League Admin interaction_channel:#bot-commands log_channel:#bot-log`

   **Expect:** as `00-base.md` step 4:
   - **Reply:** `✅ Bot configuration saved!`, with the four settings beneath.
   - **Log** (`#bot-log`): `<you> | /bot init | Success`, with the four settings beneath.

   The same server, channels and roles as before are allowed: the pack freed the claim, so no
   server is foreign, and the two channels are judged afresh and pass.

   - **Host check (optional):**
     `sqlite3 scheduler.db "SELECT id FROM apscheduler_jobs WHERE id = 'amend_sweep';"` answers
     `amend_sweep`: the results module's sweep of lapsed amendments outlived the pack (step 7),
     so an amendment left unapproved on the new server still lapses.

### What the pack kept, and what it cleared

9. **The team list is kept; its roles are not.** **Do:** `/team list`

   **Expect:**
   - **Reply:** headed `**Server team list:**`, then the eleven teams of the Fixture
     alphabetically by full name and `Reserve` last, each ending `→ no role`:
     ```
     **Server team list:**
       Alpha Racing — `ALP` → no role
       …one line per team, as 00-base.md step 16, each → no role…
       Kilo Racing — `KLO` → no role
       Reserve — `Reserve` → no role
     ```
   - **Log:** nothing.

   **Then do:** `/results config list scope:Server`

   **Expect:**
   - **Reply:** headed `**Points configurations — this server**`, `Half Points` and `Standard`, and
     `2 configurations.` The command answers at all because the Results & Standings module is still
     enabled: the pack keeps every module setting.
   - **Log:** nothing.

10. **The roles and the signup channel were cleared; the cancelled season is kept.** **Do**, one
    after another: `/bot base-role role:@Members`, `/signup channel channel:#signup`,
    `/season setup game_edition:25`.

    **Expect:**
    - The base role's **Log:** `  role: Members (<@&<Members role id>>) (was not set)`, and the signup
      channel's `  channel: #signup (was not set)`. Both are set afresh, not answered that nothing
      changed. With its channel set again, the reset clears `#signup` too.
    - The season is **Season #2 (F1 25)**: Season #1, cancelled, travelled with the league, so the
      numbering carries on from it. It is left in configuration: the factory reset erases it.

---

## Part E — The factory reset

Season #2 is in configuration, the server claimed again. A factory reset takes a backup of both
databases first, then replaces the league database with a freshly migrated one and empties the job
store, then deletes the bot's own messages from this server (`factory_reset_service`). It is the
server owner's alone, from any channel, and nothing inside the bot can undo it.

### The reset

11. **Do**, as the owner, in `#bot-commands`: `/bot factory-reset`, then press
    `💥 Erase everything` on its panel.

    **Expect:**
    - **Panel**, to you alone: a question naming everything the reset erases, ending
      `**This cannot be undone.**`, with the buttons `💥 Erase everything` and `Keep it`; it lapses
      after two minutes.
    - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
    - **Reply**, to you alone:
      ```
      ✅ The bot is back to a fresh install, and serves no server.
      A backup was taken first, as `bot.factory-<moment>.db` and `scheduler.factory-<moment>.db`, beside the live database on the host; restoring it is the host's job.
      The bot's channels and messages on this server are being deleted now. That can take a long while, and progress is reported in a direct message to you.
      ```
      `<moment>` is the moment of the reset in UTC, written `YYYYMMDDTHHMMSSZ`
      (`factory_reset_service.take_backup`), the same in both names. Where the bot could not send
      you a direct message, the last words read `in the host's log` instead. Either way the host's
      log records the progress below, each channel as it is worked and the closing report, as
      `factory reset: <its first line>` (`BotCog._factory_reset`, `report`, and `_close_progress` for
      the closing report). The opening message is not recorded there.
    - **Direct message** from the bot, a progress message edited as the clean-up goes:
      - first `🧹 Factory reset: starting the Discord clean-up.`;
      - then, before each channel it works,
        ```
        🧹 Factory reset: cleaning up Discord — <n> of <total> channel(s) done, now clearing #<channel name>.
        If this message stops changing, the clean-up stopped there; every channel before it was finished.
        ```
    - **Direct message**, once the clean-up ends, a **new** one from the bot, so that Discord
      notifies you, and the progress message above disappears:
      `✅ Factory reset: Discord cleaned up — 0 channel(s) deleted and <m: the messages deleted> of the bot's message(s) deleted, across <total> channel(s).`
      No channel deleted: the bot deletes only the channels it created, a signup wizard's or a
      round's results submission or amendment channel, and no round was run and nobody
      signed up through the wizard. Where a channel could not be cleaned, `These could not be cleaned:` and a
      line `- <fault>` for each follow.
    - **Discord:** every message **of the bot's** is deleted from the channels it posts to, in
      every season: the lineups of `00-base.md` step 33, the cancellation notices, calendars,
      standings and attendance sheets of step 2, the closed notice in `#signup`, and every line in
      `#bot-log`. A message of anybody else's is left where it is. No channel is deleted.
    - **Log**, once the clean-up ends, in `#bot-log`, the one message of the bot's left there:
      ```
      <you> | /bot factory-reset | Clean-up finished
        Erased: the league's database and its scheduled jobs, after a backup was taken.
        Discord: 0 channel(s) and <m: as in the direct message> message(s) deleted.
      ```
      Where a channel could not be cleaned, the first line ends `Clean-up finished with faults`
      and each fault follows on a line of its own.
    - **Host log**, at WARNING:
      `/bot factory-reset by <your user> (id=<your id>): the league was erased; backup at <path of bot.factory-<moment>.db>`.

### What the reset left

12. **On the host.** List the bot host folder.

    **Expect:**
    - `bot.factory-<moment>.db` and `scheduler.factory-<moment>.db`, with the moment of step 11,
      each a single file with no `-wal` or `-shm` beside it: the copy is taken out of WAL so that a
      host can hand it on whole (`factory_reset_service._self_contained`).
    - `bot.db` and `scheduler.db`, the live files, still there: the database is replaced in place
      by a freshly migrated one, not deleted.
    - `bot.bkup.db`, `scheduler.bkup.db` and `backup.lock` still there, and `bot.prerestore.db` and
      `scheduler.prerestore.db` from step 1: the factory reset's backup is kept apart from the
      test-mode backup, and neither overwrites it nor heeds its lock.
    - **Host check (optional):**
      ```
      sqlite3 bot.db "SELECT COUNT(*) FROM seasons; SELECT COUNT(*) FROM default_teams; SELECT COUNT(*) FROM server_configs WHERE server_id IS NOT NULL;"
      sqlite3 scheduler.db "SELECT COUNT(*) FROM apscheduler_jobs;"
      sqlite3 bot.factory-<moment>.db "SELECT season_number, status FROM seasons ORDER BY id;"
      ```
      answer `0`, `1` and `0`: no season; the team list holding the Reserve team alone, which the
      migrations seed and no change may remove (`001_baseline.sql`); no claim. Then `0`: the job
      store is empty. Then `1|CANCELLED` and `2|SETUP`: the backup holds the league as step 10
      left it.
      The job store stays empty, after a restart too: a fresh install has no scheduled work, and
      the daily portrait refresh is armed at start-up only where a league asked for it
      (`driver_portrait_service.rearm_daily_refresh`).

---

## Part F — A second league: no signup module, no reserves

From here on the league is new. Test mode is needed again, and four fake drivers, the first four of
the Fixture:

| ID | Driver | Becomes |
|---|---|---|
| 9000000000000000001 | Adam Archer | `ALP`, Division 1 |
| 9000000000000000002 | Bruno Bianchi | `ALP`, Division 1 |
| 9000000000000000003 | Carlos Cortes | `BRV`, Division 1: placed, unassigned (step 20), placed again (step 23), then moved to `DLT` (step 25) |
| 9000000000000000004 | Dirk Dekker | placed twice and turned down (step 22), then `CHL` in both divisions (step 23) |

**A real driver is not walked here.** Under test mode a real member is never placed. The driver role
granted at the approval with the signup module off is held by the unit tests
(`test_driver_assign.py`, `test_season_approval_change.py`).

13. **Build the league.** The reset left a fresh install, so neither stop the bot nor delete
    anything. **Do** these steps of `00-base.md`, in order:
    - step 4 to step 6: `/bot init`, `/bot base-role` and `/bot driver-role`;
    - step 7, step 8, step 9 and step 11: `/module enable` for `results`, `attendance`, `weather` and
      `images`. **Leave out step 10, the signup module, and step 12, its channel;**
    - step 13 and step 14: the image outputs and the eleven teams. **Leave out step 15: the Reserve
      team is never given a role**, so the league runs without reserves;
    - step 17 and step 18: `/season setup game_edition:25`, then `/test-mode toggle`, and **reload
      Discord**. **Leave out step 19**, the slot being the signup module's.

14. **Do:** `/season config-review`

    **Expect:** as `00-base.md` step 20, except that:
    - the first message reads `  Signup: ❌ Disabled — fixed for the season once the configuration
      is confirmed` in place of the `✅ Enabled` line, with no channel note;
    - under `**Teams**` the last line is ``  Reserve — `Reserve` → no role``, and nothing warns of it;
    - no message carries the signup module's settings, and nothing reports the signup channel.

15. **A review the season has outrun.** Leave step 14's review standing. **Do**, within its five
    minutes: `/attendance config no-show-penalty points:2`; then `/team modify team:KLO`, set
    **Full name** to `Kilo Motorsport`, and submit; then press **✅ Confirm configuration** on the
    review.

    **Expect:**
    - **Reply:**
      ```
      ⛔ The season has changed since this review:
      - the attendance configuration
      - the team list and its roles
      Run `/season config-review` again and confirm from the fresh report. **Nothing has been confirmed.**
      ```
    - **Posts:** every message of the review is deleted, then, pinging you:
      ```
      ⛔ @<you> your review was closed because the season has changed. Run `/season config-review` again.
      ```
    - **Log:**
      ```
      ⛔ the ✅ Confirm configuration button of `/season config-review` refused for <you> — the season has changed since this review:
      - the attendance configuration
      - the team list and its roles
      ```

16. **Do:** `/season config-review` again, then, within five minutes, press **✅ Confirm
     configuration** on the fresh question.

    **Expect:**
    - **Reply:** ``✅ Season #1's configuration is confirmed. The season is now in placements — build its divisions and calendar, place its drivers, then run `/season placements-review`.``
      There is no waiting for a signup window.
    - **Posts:** every message of the review in `#bot-commands` is deleted.
    - **Log:**
      ```
      <you> | /season config-review | Confirmed
        season: Season #1
        stage: PLACEMENTS
      ```

17. **Do** `00-base.md` step 25 to step 29: the two divisions, the calendar with `/round add-xml`,
    and each division's channels. All are accepted at once: the season is already in placements.

    **A calendar pasted wrong.** Once the divisions are made, and before the calendar's XML, **do:**
    `/round add-bulk division_name:Division 1`. In the form **Add rounds in bulk**, paste into
    **datetime UTC, format, track — one per line**, and submit:

    ```
    2035-03-29T20:00, Rally, 12
    2035-04-05T20:00, Mystery, 12
    ```

    **Expect:** both faults named at once, the second because a mystery round names no track.
    - **Reply:**
      ```
      ❌ Import rejected — 2 problem(s). **No rounds were added.**
      - Line 1: unknown format `Rally`. Choose from: NORMAL, SPRINT, MYSTERY, ENDURANCE.
      - Line 2: a Mystery round names no track: its circuit is decided when it is run. Leave the track out.
      ```
    - **Log:**
      ```
      ⛔ the “Add rounds in bulk” form refused for <you> — Line 1: unknown format `Rally`. Choose from: NORMAL, SPRINT, MYSTERY, ENDURANCE.
      Line 2: a Mystery round names no track: its circuit is decided when it is run. Leave the track out.
      ```

---

## Part G — Placing drivers straight from Not Signed Up

18. **Do:** `/test-mode roster add-bulk`, paste the following into **Paste roster.csv, header and
    all** in the form **Import a test roster**, and submit.

    ```
    ID,Driver name
    9000000000000000001,Adam Archer
    9000000000000000002,Bruno Bianchi
    9000000000000000003,Carlos Cortes
    9000000000000000004,Dirk Dekker
    ```

    **Expect:**
    - **Reply:**
      ```
      ✅ Added **4** test driver(s).
      `/test-mode roster list` shows them with the mentions result submission wants.
      ```
    - **Log:**
      ```
      <you> | /test-mode roster add-bulk | Success
        drivers added: 4
      ```
    The four are at Not Signed Up, with no seat and no signup, and no signup is to come.

19. **A fake driver is placed from Not Signed Up.** **Do:** `/driver assign user:<@9000000000000000001> division:Division 1 team:ALP`

    **Expect:**
    - **Reply:** ``✅ Assigned **`Adam Archer`** to **Alpha Racing** in **Division 1**.``
    - **Log:**
      ```
      <you> | /driver assign | Success
        user: `Adam Archer` (<@9000000000000000001>)
        team: Alpha Racing
        division: Division 1
      ```
    - No role is granted and no lineup is posted: the placement is unconfirmed until the season
      is approved. With the signup module on, the same command is refused for this driver, who
      is at Not Signed Up: only an Unassigned or Assigned driver is placed.

    **Then do** the same for Bruno Bianchi, `/driver assign user:<@9000000000000000002> division:Division 1 team:ALP`,
    and Carlos Cortes, `/driver assign user:<@9000000000000000003> division:Division 1 team:BRV`.

20. **A last placement removed returns the driver to Not Signed Up.**
    **Do:** `/driver unassign user:<@9000000000000000003> division:Division 1`

    **Expect:**
    - **Reply:** ``✅ Removed **`Carlos Cortes`** from **Bravo Motorsport** in **Division 1**.``
    - **Log:**
      ```
      <you> | /driver unassign | Success
        user: `Carlos Cortes` (<@9000000000000000003>)
        division: Division 1
      ```
    The seat is free again, and with the signup module off Carlos has no signup to fall back to:
    he is at Not Signed Up, not Unassigned.

21. **A refusal names the state in plain words.**
    **Do:** `/driver unassign user:<@9000000000000000003> division:Division 1`

    **Expect:**
    - **Reply:** `⛔ Driver must be in Assigned state to be unassigned (current state: Not Signed Up).`
    - **Log:** ``⛔ `/driver unassign` refused for <you> — Driver must be in Assigned state to be unassigned (current state: Not Signed Up).``

22. **Reject takes the driver's every placement.** Place Dirk Dekker in both divisions,
    `/driver assign user:<@9000000000000000004> division:Division 1 team:CHL` and
    `/driver assign user:<@9000000000000000004> division:Division 2 team:CHL`. **Do:**
    `/driver reject user:<@9000000000000000004>`

    **Expect:**
    - **Reply:** ``✅ Turned down **`Dirk Dekker`**. They are no longer signed up.``
    - **Log:**
      ```
      <you> | /driver reject | Success
        user: `Dirk Dekker` (<@9000000000000000004>)
      ```
    - Both of Dirk's placements are gone and their seats free, and he is at Not Signed Up. No
      role is taken: none was given for an unconfirmed placement.

23. **One driver, two divisions.** **Do**, one after another:
    - `/driver assign user:<@9000000000000000003> division:Division 1 team:BRV`
    - `/driver assign user:<@9000000000000000004> division:Division 1 team:CHL`
    - `/driver assign user:<@9000000000000000004> division:Division 2 team:CHL`

    **Expect**, for each, step 19's reply and line, for the driver, the team and the division of
    the command. Dirk Dekker, turned down before, now holds a seat in each division.

---

## Part H — Confirming the placements

24. **Do:** `/season placements-review`

    **Expect:** as `00-base.md` step 31, except that:
    - the lineups hold what Part G placed: Division 1's `Alpha Racing` block with Adam Archer and
      Bruno Bianchi, its `Bravo Motorsport` block with Carlos Cortes and its `Charlie GP` block with
      Dirk Dekker, and Division 2's `Charlie GP` block with Dirk Dekker again; every other seat is
      blank, and **no reserve block is drawn at all**, heading included;
    - the report's `**Modules**` section lists Signup as `❌ Disabled — fixed for the season once the
      configuration is confirmed`, with no settings message for it;
    - nothing warns that the Reserve team has no role.

25. **A review the season has outrun.** Leave step 24's review standing. **Do**, within its five
    minutes, one after another:
    - `/division calendar-channel name:Division 2 channel:#signup`, a channel this league uses for
      nothing else, first giving the bot Attach Files there in Discord if it lacks it;
    - `/driver unassign user:<@9000000000000000003> division:Division 1`, then
      `/driver assign user:<@9000000000000000003> division:Division 1 team:DLT`;
    - press **✅ Approve** on the review.

    **Expect:**
    - **Reply:**
      ```
      ⛔ Your season has changed since this review, so the report above no longer describes it:
      - the channels
      - the seated drivers
      Run `/season placements-review` again and approve from the fresh report. **Nothing has been approved.**
      ```
      No question about the backup comes first.
    - **Posts:** every message of the review is deleted, then, pinging you:
      ```
      ⛔ @<you> your review was closed because the season has changed. Run `/season placements-review` again.
      ```
      Nothing in any division's channel.
    - **Log:**
      ```
      ⛔ the ✅ Approve button of `/season placements-review` refused for <you> — the season has changed since this review:
      - the channels
      - the seated drivers
      ```

26. **Do:** `/season placements-review` again, then, within five minutes, press **✅ Approve** on
    the fresh question, then **Approve without saving**.

    **Expect:** the review as step 24's, but for Carlos Cortes in Division 1's `Delta Racing` and
    Division 2's calendar channel, `#signup`; then as `00-base.md` step 33, except that:
    - **The lineups, standings and attendance sheets** name the drivers placed, and only them: Adam
      Archer, Bruno Bianchi, Carlos Cortes and Dirk Dekker in Division 1, Dirk Dekker alone in
      Division 2. No lineup draws a reserve block. Division 2's calendar is in `#signup`.
    - **Flags:** none is drawn, and each lineup, each opening standings picture and each attendance
      sheet reports a driver's flag as emptied, once per driver, among its image notices: none of
      the four holds a nationality, and the image module's nationality switch is on, as a fresh
      database holds it.
    - **Log:**
      ```
      <you> | /season placements-review | Placements confirmed
        season: 1
      ```

27. **The check-in without reserves.** **Do:** `/test-mode advance`, as many times as it takes for
    Division 1's check-in call to be posted, waiting for each step's posts.

    **Expect:** the call in `#d1-rsvp` lists the drivers of Division 1 by team, and has **no Reserve
    heading**.

---

## Part I — A nationality set by a league manager

With the signup module off no driver is asked for a nationality, so a league manager gives one
with `/driver nationality`. It posts nothing and redraws nothing: the next graphic of the season
draws it.

28. **A nationality is set.** **Do:** `/driver nationality user:<@9000000000000000001> nationality:British`

    **Expect:**
    - **Reply:** ``✅ **`Adam Archer`**'s nationality is now **British** (was **not set**).``
    - **Posts:** none.
    - **Log:**
      ```
      <you> | /driver nationality | Success
        driver: `Adam Archer` (<@9000000000000000001>)
        nationality: British (was not set)
      ```

29. **A nationality left out clears it.** **Do:** `/driver nationality user:<@9000000000000000001>`

    **Expect:**
    - **Reply:** ``✅ **`Adam Archer`**'s nationality is now **not set** (was **British**).``
    - **Posts:** none.
    - **Log:**
      ```
      <you> | /driver nationality | Success
        driver: `Adam Archer` (<@9000000000000000001>)
        nationality: not set (was British)
      ```

---

## Where this leaves the server

A season in which the signup module has never been on, ongoing in test mode, with four fake drivers
placed. The base's posts are gone, but its saved backup stands, so the next spec restores it as any
other does. Nothing removes the factory reset's own backups: delete `bot.factory-*.db` and
`scheduler.factory-*.db` from the bot host folder by hand, or keep them elsewhere, since nothing in
the bot reads them.
