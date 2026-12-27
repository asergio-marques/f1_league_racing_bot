# F1 League Racing Bot

A Discord bot for F1 league racing servers that includes the following functionality:
  - Management of a driver signup procedure;
  - Assignment of drivers across teams and divisions;
  - Submission and management of results and standings for multiple divisions;
  - Automated, three-phase weather generation pipeline for every race round.

Made using GitHub Copilot Spec Kit and Claude as an experiment.

---

## Prerequisites

- Python 3.12 or higher (3.13 recommended — it is what CI runs)
- A Discord Bot Token ([Discord Developer Portal](https://discord.com/developers/applications)), for a bot application of the league's own — see [One bot, one server](#one-bot-one-server)

---

## Setup

### 1. Clone & install dependencies

```bash
git clone <repository-url>
cd f1_league_racing_bot
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
```

The last line installs the bot itself into the virtualenv, as the package `leaguebot`, which is how
it is started (below). Install into the virtualenv, not system-wide. `requirements.txt` pins exact versions, and a
virtualenv is what makes those pins apply. On Debian and Raspberry Pi OS especially, a
system-wide install leaves the interpreter importing apt's own copies from
`/usr/lib/python3/dist-packages` — which pip never writes to — so the bot runs against
whatever the distribution ships rather than against what was tested.

**Versions.** Releases are numbered `vMAJOR.MINOR.PATCH` and listed on the repository's
Releases page, each with notes of what changed. A clone gives you the latest work on `main`;
to run a release instead, check out its tag — `git checkout v0.4.0`. Every release before
`v1.0.0` is a pre-release. Where an upgrade needs you to do something, this README says so
beside the behaviour concerned and names the version it applies from.

**Which version is running.** The bot writes it to its log as it starts, with the date and
time that version was made: `Running v0.5.0, made 2026-10-01T18:04:12+01:00` for a release,
or `Running v0.4.0-230, made …` for a copy taken between releases, the number counting the
changes merged since `v0.4.0`. Members see the same through **About** on the
[hub](#bot-hub-channel--set-the-hub)'s panel. Quote it when you report a problem. A copy
downloaded from GitHub, as a release's zip or with **Download ZIP**, carries both in the
`VERSION` file and needs nothing else; a copy made with `git clone` asks git for them
instead. Where neither can tell, the log says `Running an unknown version`.

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```
BOT_TOKEN=your_discord_bot_token_here
DB_PATH=bot.db
SCHEDULER_DB_PATH=
```

`SCHEDULER_DB_PATH` names the scheduler's job store. Leave it empty and the bot puts
`scheduler.db` beside `DB_PATH`, which is what most installations want.

### 3. Run the bot

```bash
python -m leaguebot
```

Run it from the repository's root, with the virtualenv active: a relative `DB_PATH` is read from
the folder the bot is started in.

**Upgrading before v1.0.0.** Until `v1.0.0`, a release that changes the database's layout needs
the database created anew: the league's records are lost, and no backup saved before that release
can be restored. `v0.5.0` and `v0.5.1` are both such releases, and this will recur until `v1.0.0`
is released. Upgrade across such a release with no signups open and no season racing. To create the
database anew, stop the bot and, before the first start, delete `bot.db` (or the file `DB_PATH`
names), any `-wal` and `-shm` files beside it, and the scheduler's job store (`scheduler.db` beside
it, or the file `SCHEDULER_DB_PATH` names).

**Upgrading to v0.5.1.** Create the database anew, as above, before the first start. The bot does
not refuse a `v0.5.0` database: it starts without a warning, and the first results table it goes to
post stops the change queue.

**Upgrading to v0.5.0.** The bot became an installed package in v0.5.0. After updating to it, run
`pip install -e .` once in the virtualenv, and start the bot with `python -m leaguebot` rather
than `python src/bot.py`, changing a service's start command to match. Timed work saved by an
earlier version cannot be carried over, because each job names the code it runs by where that code
used to be. Upgrade with no signups open and no season racing, and create the database anew, as
above, before the first start: that deletes the scheduler's job store with it. A job store left in
place holds jobs the bot can no longer run, and one of them can stop the start from finishing. For
the same reason, do not restore a backup saved before v0.5.0: it brings the old job store back with
it.

On first run the bot creates **two** database files and applies all schema migrations
automatically:

| File | Holds |
|---|---|
| `bot.db` | Every league record — seasons, divisions, rounds, drivers, teams, results. |
| `scheduler.db` | Pending scheduled work: weather phases, RSVP notices, result submissions. |

They are separate on purpose. The scheduler writes synchronously, so sharing a file with the
league data made those writes stall everything else the bot was doing.

### Backing up

Both files matter. `bot.db` alone is **not** a complete backup: restoring it without
`scheduler.db` leaves a season whose pending weather phases, RSVP notices and result
submissions will never fire. A season under way cannot be approved again, but its scheduled work can
be armed again: [`/round rearm`](#round-rearm--arm-a-rounds-or-a-divisions-timed-work-again) does it for a
round or a division, and [`/season rearm`](#season-rearm--arm-every-rounds-timed-work-again) for the whole season,
once the bot is back up.

The databases run in WAL mode, which means recent changes may sit in a `bot.db-wal` file
beside the database. **Copying `bot.db` on its own while the bot is running can therefore
miss them.** Either of these is safe:

```bash
# With the bot running — the online backup API, one archive per database
sqlite3 bot.db ".backup backup-bot.db"
sqlite3 scheduler.db ".backup backup-scheduler.db"
```

```bash
# With the bot stopped — copy each database together with its -wal and -shm files
cp bot.db bot.db-wal bot.db-shm  /your/backup/location/   # -wal/-shm may not exist
```

Back both up in the same run, so the pair comes from one moment. Each `.backup` archive is
self-contained and can be restored by copying it back into place under the original name.

> **Upgrading from v0.4.0 or earlier.** No season can go on after the upgrade. The bot refuses to
> start on a database from `v0.4.0` or earlier, so the database is
> [created anew](#3-run-the-bot): the league's records, and the weather phases, RSVP notices and
> result submissions its seasons had scheduled, are not carried across. Upgrade between seasons.

---

## Required Permissions

When inviting the bot, grant it the following OAuth2 bot permissions. All are used in normal operation.

### Bot Permissions (OAuth2 scopes: `bot`, `applications.commands`)

| Permission | Why it's needed |
|---|---|
| **View Channels** | Required before any channel operation — the bot must be able to see forecast channels, log channels, and signup wizard channels before it can read or write them |
| **Send Messages** | Posts weather forecasts to division channels, signup wizard messages to private channels, the hub's panel to the hub, and audit logs to the log channel |
| **Send Messages in Threads** | Required if any configured channels are threads |
| **Embed Links** | Posts the division lineup and the check-in call, and is asked of the hub channel |
| **Attach Files** | Attaches the picture where an output is drawn as an image (the calendar, lineup, session results, standings, attendance sheet, check-in call, weather forecasts, verdicts and verdict banner), in that output's channel only while its picture is on |
| **Manage Channels** | Creates private signup wizard channels; applies and removes channel permission overwrites for the signup module, the hub and per-driver wizard channels; deletes the channels it created during a `/bot factory-reset` |
| **Manage Messages** | Deletes the old forecast message when a newer phase supersedes it (`forecast_cleanup_service`); deletes its own messages for `/test-mode purge` and `/bot factory-reset`; deletes a season review's messages, those of a calendar, attendance sheet, check-in notice or forecast posted as several, and results' old messages of one channel (tables, standings, a review's prompt and approval parts, a verdict announcement and a posting's parts at a switch-off), in one request where it holds the permission in the channel and they are under 14 days old, and one at a time otherwise. A round's submission and amendment channels, which the bot creates itself, always grant it, so there several messages under 14 days old always go in one request |
| **Read Message History** | Reads back through a channel to find its own messages, for `/test-mode purge` and `/bot factory-reset`, and to post again and take down what it posted in the results, standings, verdicts and attendance channels, and to read the check-in call back to redraw it |
| **Manage Roles** | Grants the driver role on signup approval, or, with the signup module off, when placements are confirmed; grants/revokes division and team roles on driver placement, unassignment, and sacking |
| **Mention @everyone, @here, and All Roles** | Pings the division role in a division's weather forecast messages (phase 1–3), in the check-in call (posted again when an amendment calls for it), in the attendance notice of a division's or a season's cancellation and in the weather notice that an amended round's forecasts no longer stand, and the manager role when a round's results submission channel opens, and the base role in the message that opens signups. Required when those roles are not set to "Allow anyone to @mention this role" (the typical default for private league roles) |

The bot needs more than a server-wide grant in the channels it posts to: a channel's own settings can take a permission away. Each division channel, below, names the permissions it needs, and confirming placements names any the bot lacks.

### Privileged Gateway Intents

These must be enabled in the **Discord Developer Portal → Bot → Privileged Gateway Intents** for the bot to function:

| Intent | Why it's needed |
|---|---|
| **Server Members Intent** | Resolves `guild.get_member()` / `fetch_member()` for role management; handles `on_member_remove` to auto-withdraw in-progress signups |
| **Message Content Intent** | Reads message content in the signup wizard's `on_message` handler (drivers submit answers by typing in their private channel) |

> **Note:** Without the Server Members Intent the bot cannot grant or revoke roles. Without the Message Content Intent the signup wizard will not receive driver responses.

---

## One bot, one server

One bot serves one league, and a league is one Discord server. Host a bot application for your league alone and add it to that one server.

- **Switch *Public Bot* off** in the **Discord Developer Portal → Bot**. Then only the application's owner can add the bot to a server, and nobody else can invite it into theirs.
- **`/bot init` claims the server.** From then on the bot answers commands there and nowhere else. On any other server it stays, but refuses every command — and every button or form left over from before a move — with *"⛔ This bot serves another server's league and takes no commands here."*, and ignores everything else that happens there. Those refusals are not written to the log channel, only to the host's log.
- **The host log warns you.** Whenever the bot sits in more than one server, it logs a warning at startup and each time it joins a server, naming every server it is in. Remove it from the ones that are not the league's.
- **Moving the league to another server** takes [`/bot pack`](#bot-pack--ready-the-bot-for-another-server) on the old one, which frees the claim, then `/bot init` on the new one. Drivers, past seasons, the team list, points configurations and module settings go with the league; the old server's roles and channels do not.
- **Between servers the bot acts on nothing.** After `/bot pack` and until `/bot init` claims a new server, every button and form the bot ever posted — on any server, and in direct messages — is refused with *"⛔ This bot is between servers and acts on nothing until `/bot init` claims one."*

---

## First-time Server Setup

After inviting the bot, somebody holding Discord's **Administrator** permission must run:

```
/bot init manager_role:@YourRole league_admin_role:@YourAdmins interaction_channel:#commands log_channel:#bot-logs
```

This registers:
- **Manager role** -- the role a league manager holds; its holders can use bot commands
- **League admin role** -- who governs the bot, and who may do what cannot be undone
- **Interaction channel** -- the only channel where commands are accepted
- **Log channel** -- where computation audit logs are posted

The league's two roles — the **base role** its members hold and the **driver role** its drivers hold — are set afterwards with [`/bot base-role` and `/bot driver-role`](#bot-base-role-bot-driver-role--set-the-leagues-two-roles). Neither is needed until you turn the signup module on. With it off, a driver role you have set is given to each driver as placements are confirmed.

A **hub** — one channel every member can use the bot from — can be set with [`/bot hub-channel`](#bot-hub-channel--set-the-hub). It is optional, and offers **About** — which bot this is and which version it runs — until modules add options of their own.

> **Setting a league up for the first time?** This README is the reference — every command, in its own right. For the order to do them in, from an invited bot to an approved season, follow [Configuring the core bot](docs/how-to/configuring-the-core-bot.md).

---

## Prefix Commands (Bot Owner)

These are traditional `!` prefix commands restricted to the **bot owner** (the account that owns the Discord application). They are hidden from the slash command menu.

### `!sync` — Sync slash command tree

Clears any guild-scoped command overrides and pushes the latest global slash command schema. Use this immediately after deploying changes to avoid waiting up to an hour for Discord's default propagation delay.

**What it does:**
1. Clears any guild-specific command overrides for the current server (sent in a direct message there is no server, so none is cleared and the global commands are left as they are)
2. Syncs the cleared guild state (removes leftover duplicates)
3. Pushes the full global command tree to Discord, and leaves the server showing the right [`/driver`](#driver-commands) and `/signup`: with test mode on, the test-mode ones on the server and none on the global list; off, the member ones on the global list and none on the server. Where no server is claimed it syncs the global commands, the member `/driver` and `/signup` among them, and takes both off every server the bot is on, as a start-up does
4. Confirms with the count of synced commands, and ends the reply with the notice to reload Discord (Ctrl+R on desktop) before using `/driver` and `/signup` (message auto-deletes after 15 seconds)

If the sync fails, it replies "⚠️ The commands could not be synced; the failure is in the log channel." (also auto-deleted after 15 seconds), and posts the failure to the log channel.

> **Note:** The bot requires **Manage Messages** in the channel you run this from to delete your `!sync` invocation. If it lacks that permission the command still runs successfully — the original message just won't be removed.

---

## Words this README uses

A handful of terms turn up throughout the commands below without being explained where they
appear. For the order to do things in, and a fuller treatment of a season's stages, follow
[Configuring the core bot](docs/how-to/configuring-the-core-bot.md).

**Division** — one championship within your league, with its own drivers, its own calendar
and its own Discord role. A one-division league is perfectly normal; the bot simply has one
of them.

**Tier** — where a division sits in the pecking order. Tier 1 is your top division. Every
division needs one, they must all be different, and across the season they must run
**1, 2, 3…** with no gaps. Tier is not the same as the division's name: you might call
tier 1 "Pro" and tier 2 "Academy".

**Seat** — one place in a team, held by at most one driver. Every team but Reserve holds
two; Reserve holds as many as you put in it, and takes nobody in a league
[running without reserves](#running-without-reserves).

**Full-time seat** — a seat in any team other than Reserve. A driver in one is a full-time
driver of that division; a driver in a Reserve seat is a **reserve driver**, called up to
races as they are needed.

**Principal division** — the highest tier division in which a driver holds a full-time
seat. A driver may race in several divisions at once — full-time in one, reserve in
others — and this is the one the rules name when exactly one is needed. A driver who is
full-time in tier 2 and a reserve in tier 1 has tier 2 as their principal division; a
driver who only reserves, or who holds no seat, has none. You never set it: the bot works
it out from the seats the driver holds, so placing, moving or releasing them changes it.
No command shows it today — it is the term later rules are written against.

---

## Slash Commands

Every command below carries an `*Access:*` line naming the level of permission it asks for.
There are two, and both are **roles you configure**, not Discord permissions. (These are
nothing to do with a division's *tier*, which is where it sits in your pecking order.)

| Level | Held by | What it covers |
|---|---|---|
| **League manager** | the manager role, or the league admin role | Running the league — seasons, divisions, rounds, tracks, teams, drivers and seats; the configuration of every module and the artwork it draws from; the channels each division posts to; and the results, standings, verdicts, check-ins and signups that follow |
| **League admin** | the league admin role | Governing the bot upon the server, and anything that may undo a league entire — moving the league to another server, enabling and disabling a module, every command of test mode, `/season rearm`, and the commands that destroy something no other command puts back |

A league admin can do everything a league manager can, so nobody needs both roles. Drivers
need neither: they reach the bot through the buttons it posts and through their own channels.

**A Discord permission is not a route to either.** Administrator, Manage Server and the rest
govern the *server*; these two roles govern the *league*, and the bot only reads the roles.
The single exception is `/bot init` and the four commands that change one setting each —
those accept Discord's **Administrator** permission as well, because they are what repairs
the settings everything else depends on.

**One command stands outside both levels.** [`/bot factory-reset`](#bot-factory-reset--return-the-bot-to-a-fresh-install)
erases the league entire, and only the Discord **server owner** may run it — whatever roles
or permissions anybody else holds.

Every command is given in the interaction channel, except those same five and
`/bot factory-reset`.

**When a command fails.** If a command, button or form runs into a fault in the bot, it tells
you so, and nobody else sees the reply: *"❌ `/round amend` stopped on a fault in the bot,
not on anything you entered, and did not finish. It may have been partly done — check before
running it again. The fault is recorded in the log channel."* It also writes a line to the log
channel naming who ran what and the kind of fault. Most failed commands are not undone, so check
what the command was meant to change before you run it again. A few undo themselves and say so in
place of "may have been partly done", with what to do next: a change to a setting saved nothing
(a module that could not be enabled is still off, a bulk points paste or an XML import saved
nothing), and a results amendment says whether the round was put back. `/bot init` says nothing was
saved and that the fault is recorded in the bot host's log, there being no log channel yet. A
change carried out on the change queue whose job fails, other than a setting, is not answered this
way: the job stops the queue, as set out below, and your reply says so. If it keeps happening, give
that log-channel line to whoever hosts the bot. The full detail is in the host's log.

**The log channel records everything that acts, whoever uses it.** Every command, button and
form that changes something, or tries to, writes its outcome there: a success with the values it
set, in words (and, for a setting, the value each replaced), a refusal as *"⛔ `/signup open`
refused for `Alex` (@Alex) — Signups are already open."*, a failure, and a confirmation cancelled
(*"↩️ … cancelled by …"*) or left to lapse (*"⌛ … lapsed unconfirmed (started by …)"*). A
confirmation replaced by a newer one is one line naming both members (*"↪️ `/round cancel` started
by … was replaced by a newer one from …"*, with *"Nothing was done from the older one."*
beneath), and so is a points review closed by a change to what it listed (*"↪️
`/results amend review` started by … was closed by `/results amend session` from …"*, with
*"Nothing has been approved. Run /results amend review again."* beneath). A
refusal, a cancel or a lapse names the member by their display name on the server and their
mention, which notifies nobody. A member's name is written in code, here and wherever else only
managers or the member can read it, so that it shows as it is written: `_liam_` keeps its
underscores. A public post or answer gives it as plain text. Views, lists, previews and the hub's About change nothing and
record nothing. A refusal to someone on another server, to a command used in a direct message,
or made before `/bot init` or after `/bot pack` is answered as ever but written to the host's
log alone: there is no log channel to write it in, or no way to tell whether the person belongs
to the league. A results paste into a submission channel is a message, not a command, and is not
covered; so is an answer typed into the signup wizard, which records only its refusal. Where the
bot's handling of something Discord tells it — a message posted, a member leaving, the
connection made — fails, one line says so: *"❌ The bot's handling of the Discord event
`on_message` failed — the bot hit an internal fault. The details are in the host's log."* It is
kept and delivered later like any line. A timed job or the bot's own background work that fails,
with no member to answer, is reported the same way: *"❌ The bot's timed job `rsvp_notice` (key
12) failed — the bot hit an internal fault. The details are in the host's log."* A job that
repeats runs again at its next time. A round of retrying the lines the log channel refused that
fails, whole or for some of the lines, is reported by one such line; if the log channel refuses
that line it is not kept, and the host's log alone records it. One line failing never stops the
others being retried.

**A confirmation closes where it stands.** `/round amend`, `/round cancel`, `/division cancel`,
`/season cancel`, `/season abort`, `/bot pack`, `/bot factory-reset`, disabling results with `/module disable`,
`/test-mode backup restore` and the backup question put to a season's approval under test mode each
ask in a message only you can see, with buttons, and so does every other private panel offering one
decision, a confirmation or a choice: the results module's own are named in their commands below.
However it ends — a button pressed, Cancel, a refusal for the state of what it acts on, or the
time running out — that message is changed in place to say what became of it, with the buttons gone,
and nothing is sent beside it. A second press made before the first has taken effect is refused,
saying the confirmation has already been answered, and recorded. Where Discord will not let the bot
take the buttons off, the outcome stands all the same and the log channel gets one line naming you
and the command, or the panel as it is named where no command opened it, saying the confirmation's
buttons could not be removed and that a press of one is refused. Noting that a confirmation is open, and that it ended, is the bot's own bookkeeping on the
change queue: it adds no message and no line, unless its job fails and stops the queue, which then
shows the usual notice naming it as *"recording that a confirmation opened"* or *"…ended"*. The
notice of the second adds *"Discarding it may make the next start record this confirmation as
lapsed."*, since the confirmation's note is then left behind though it was answered, replaced or
closed by a change.

**Only one confirmation is open on one thing.** Running a command again for the same thing, by you
or by anyone else, closes the older message where it stands, with no buttons, reading *"ℹ️ A newer
confirmation has replaced this one. Nothing was done from this one."* It records no cancel and no
lapse, and the newer one works as usual. Messages about different things stay open side by side:
cancelling round 2 and cancelling round 3, or cancelling round 3 and amending round 3. Two `/round
amend`s of one round asking for different changes both stay open, and two asking for the same
change are cut to the newer. A setting that holds one value, the no-show penalty or the daily
portraits, is one thing whatever value is asked for, so the newer replaces the older. A replaced
choice of sessions for `/results rounds amend` starts no amendment, and a replaced backup question
approves nothing and leaves the season review up to be pressed again.

**A button the bot no longer answers is refused, and says so.** A press on a button or menu whose
panel has closed, or that a restart has left behind, no longer ends in Discord's "This interaction
failed", whichever module posted it. On a message only you can see, its text becomes "⛔ This is no
longer in use. Nothing was changed." and the buttons go; on a public message you are refused
privately in the same words and the message is left as it is, since others may hold live buttons on
it. Either way the log channel records the press, naming you and the control. A press from another
server, or before `/bot init` or after `/bot pack`, is refused as any button's is. A press made while
the bot is still starting, which the start-up has not ended within a couple of seconds, is told
privately *"⏳ The bot is starting. Try again in a moment. Nothing was changed."* and recorded, and the
message is left as it is: pressed again once the bot has started, a live button works and one no
longer in use is refused as above.

**A lapse and a Keep it claim only what that confirmation did.** Each says that nothing was done
from it, and nothing of how things stand, since the same change may have been made another way
meanwhile. A confirmation left unanswered reads *"⏱️ This confirmation lapsed. Nothing was done
from it. Run `/signup close` again if it is still needed."*, naming its own command, or the button
to press again, and beneath its line the log channel holds *"Nothing was done from this
confirmation. Run `/signup close` again if it is still needed."*, as it does beneath a cancel.

**A confirmation still open when the bot stops** is recorded when it starts again, as a lapse,
naming who opened it and ending *"It lapsed when the bot stopped."* The record is one job on the
queue, ahead of anything asked after the restart; should it fail, the notice names it as *"recording
the confirmations left open at the last stop"*, and Discard leaves them to be recorded at the next
start, not lost.

**When the log channel cannot take a line,** the line is kept and delivered later, and you are
told, by a reply only you can see, *"⚠️ Failed to write to log channel … Please check bot
permissions."* It is not posted in the channel where you gave the command. You are told once,
however many of your lines fail, and after the reply to your command where it has not been
answered yet. Where nobody's command can still be answered, such as a timed job, only the host's
log records it. A line waiting is delivered to the log channel as it is set when it goes out, so a
log channel that was deleted can be set again and receives the lines that waited for it.

**Changes are acknowledged at once and carried out in order, one at a time on each lane.** You are told the change
is under way, naming the number of its first job ("job #12"), that message is updated with what
became of it, and a longer outcome is sent in parts. Each step of a change is a job with a number of
its own, and the jobs run in order. Asking again for a change that has not started, with nothing
else asked for since on its lane, is refused, saying so. A command, button or form used just after a restart, while the bot is still catching up on what came due
while it was stopped, shows "thinking…" (a button that acknowledges itself first just waits) and is answered, as under way or refused, once the catch-up ends (so are the commands answered off the queue, below: they wait for the catch-up before they act); an
answer typed into a conversation's channel then is marked as seen and taken on its turn, and a second message
typed before the first is taken is turned away as at any other time. A change the bot was part-way through when it stopped
is finished when it starts again, but its message is not updated then: the log channel records the
outcome, as it does for any outcome that arrives after 14 minutes (the confirmation of a season's placements, at approval or mid-season, also
tells the review's channel, below). **Nearly every command, button and form that changes something works this way**: every `/season`, `/division`, `/round`, `/driver`, `/team` and `/module` command that changes something, every `/bot` command but `pack` and `factory-reset`, every `/test-mode` command that changes something but `/test-mode backup`, `/signup open`, `/signup close`, `/signup cancel` and `/signup start`, `/attendance sync`, `/attendance post-check-in` and `/attendance test rsvp`, a round's review (opening it, approving either of its stages, and approving either stage of an amendment), `/results rounds amend`, `/results rounds sync` and `/results standings sync`, approving a points amendment with `/results amend review`, the ✅ Confirm configuration, ✅ Approve and ✅ Confirm placements buttons, and the wind-down once every division is done. **So does every command that changes a setting of the results, weather, images and attendance modules**: the three `/weather config` deadlines; in `/results`, `config add`, `remove` (and its 🗑️ Remove it anyway button), `session`, `fl`, `fl-plimit`, `bulk-session`, `xml-import`, `append` and `detach`, `amend toggle`, `revert`, `session`, `fl`, `fl-plimit` and `bulk-session`, `reserves toggle` and `standings keep`; every `/images` command that sets something (`config`, `template` and `use-pfp`); the eight `/attendance config` settings (`rsvp-notice`, `rsvp-last-notice`, `rsvp-deadline`, `no-rsvp-penalty`, `absent-penalty`, `no-show-penalty`, `autosack` and `autoreserve`); and every `/signup` command that sets something (`channel`, `time-type`, `time-image`, `time-slot add` and `remove`, and the three `close-time` commands); and so do a division's eight channel commands (`/division lineup-channel` and `calendar-channel`, `/weather channel`, and the `/results channel` and `/attendance channel` commands). Each is acknowledged at once, naming what it is doing — *"⏳ Adding division **Pro** (Tier 1). This message will be updated when it is done; if it takes longer, the log channel will say so. It begins with job #12."* — and that message is updated with the reply the command always gave. A request refused on the spot is refused as ever. **Every refusal is judged again when the change's turn comes**, in the same words: a division deleted, a name or tier taken, a channel given another job, a module switched off or the season moved on while the change waited refuses it then, nothing is changed, and the queue goes on. A division, round or driver is held to the one you named when you asked, so one renamed or renumbered meanwhile is still the one changed, and another that has taken its name or number since is never changed in its place. **Only these still answer at once, off the queue**: `/bot pack`, `/bot factory-reset` and `/test-mode backup`, except just after a restart, when each that changes something (all but `/test-mode backup status`), waits for the catch-up to end before it acts, showing "thinking…" meanwhile. A settings change never stops the queue: see below. The lineups and attendance sheets that the `/driver` commands ask for once their own change is made are posted on the queue too, and so is every weather forecast, its deletion when the next phase supersedes it, its deletion a day after the round, and the clearing of the forecasts when test mode is switched off. A command that asks for such a post replies as it always has, saying what it did, and the post follows on the queue. `/attendance sync` asks for none: the sheets, lineups and cards it posts are later jobs of its own change, and its message is updated once they are done. In each, **the new post goes up first and the message it replaces is deleted after**: for a calendar, a lineup, an attendance sheet, a results table, a forecast or the standings as text, that deletion is a job of its own, after the new post, and the messages it replaces in one channel, standings pictures included, are deleted by that one job. A replaced calendar, lineup, attendance sheet, forecast, results table or standings message, picture or text, is deleted from the channel it was posted in, even after the division's channel for it has been changed; standings kept as text whose channel has been changed are posted afresh in the new channel, not edited where they stand. A post Discord refuses stops the queue and is tried again as text (a lineup, results or standings picture Discord refuses is posted as text at once instead, and stops nothing; the log channel records that the picture was refused, with Discord's reason), and a deletion job Discord refuses stops it too, the old message standing meanwhile, so a channel may briefly hold two posts but never none. A lineup or attendance sheet one of those commands or `/attendance sync` posts, or a forecast, whose channel is not set stops the queue as well, the notice naming the command that sets it. If a league admin discards a deletion, the log names each old message it left, with a link, for you to delete by hand. Approving a stage again while the first approval is in
hand, waiting, running or stopped on a failure, is refused as well, and so is approving a points
amendment again while the first is, or approving a season again (without naming the job), or cancelling a round or division again (naming the job). **While a season's completion, cancellation or abort is in hand** — waiting, running or stopped on a failure — every request about that season is refused at once, naming the job and telling you to press Retry or Discard on its notice if it has stopped: completing, cancelling or aborting it again, `/round cancel`, `/division cancel`, `/round amend`, `/results rounds amend`, `/round rearm` and `/season rearm` for any of its rounds. A round's or division's cancellation, a `/round amend` or a review already in hand does not refuse the season's end; the league's lane runs it first, and the end is judged when its turn comes.

**Every other message the bot posts, edits or deletes is a job of the queue too**: a calendar, a lineup, an attendance sheet, a results table, the standings, a forecast, a check-in call and what follows it, a notice, the hub's panel, a season's review, each question put to a member in a channel the bot keeps for one conversation, and the creation and deletion of those channels. Five things stay off it, so a refusal of any stops no lane: a log line, a reply to your command, button or form, the notice of a stop, a factory reset's clean-up and its progress and closing messages, and the note given to a member who types again while an earlier message of theirs waits (with the deletion of that message). A log line and the notice of a stop are kept and posted again later; a refusal of the other three is lost and not tried again.

**There is a lane for the league, and one for each conversation the bot keeps in a channel of its own**: a driver's signup channel, a round's submission channel and an amendment. Each lane runs in order and stops alone. Everything a command or a timer starts runs on the league's lane, a post or deletion in a conversation's channel included save those a conversation's lane takes below, and so does everything a button starts that is not an answer in a conversation, and "the queue" in this README means the league's lane unless a conversation's is named — save that the four repair settings (`/bot log-channel`, `/bot interaction-channel`, `/bot manager-role` and `/bot admin-role`) and every command that sets a channel the bot posts to (`/bot hub-channel`, `/signup channel` and a division's eight channel commands) may overtake a stopped job at the league lane's head: the stopped job stays stopped, and every other change still waits behind it. So where a post stopped the queue because its channel is gone, set the channel again and press Retry: the setting does not wait behind the stop it is meant to clear. A conversation's lane carries only the answers typed or pressed in its channel and what is posted there for them; what a conversation hands the league (a signup sent for review, a review opening, an approval) waits on the league's lane, and the member sees only the ⏳ on their message until it arrives. A conversation's own timers (deleting a held signup channel 24 hours after the signup ended, clearing a review channel's "channel locked" warning) run on its own lane. What a driver's signup hands back to that driver alone runs on their lane as well: the closing notice a withdrawal, an approval or a rejection asks, a correction's choices and its prompt to re-submit, and the review panel, whether posted as the signup is submitted or as a correction's five minutes lapse; a refusal by Discord stops that driver's lane and no league change waits on it. A change that ends a conversation, such as a season's end returning a driver mid-signup, marks it ended: the answers still waiting are dropped as no longer due, and a turn already stopped stays stopped until Retry or Discard. Cancelling a round is the exception for its submission: it closes the submission; a paste already waiting there whose turn comes before the round's submission channel is deleted is refused in the channel, and one whose turn comes after is dropped as no longer due, the channel and its conversation being gone. A conversation that ends itself (a submission whose every session was entered as cancelled, an amendment whose paste was refused) deletes its channel on its own lane, so a deletion Discord refuses stops that conversation alone; creating a channel, and deleting one a league change ends, are the league's.

**A message typed into a conversation's channel is marked ⏳ at once**, and answered, saved and followed by the next question when its turn on that lane comes. A second message typed while the first waits is not taken: at once, and off the queue, the bot posts a note that the earlier answer is still waiting and this one was not taken, and deletes the message, the note staying. A timed window runs from when the bot showed the question, so an answer typed in time counts though its turn waits. **Every button press is acknowledged privately** as under way, and the acknowledgement updated with what became of it.

**A job that fails stops its lane.** Nothing behind it on that lane runs until it is cleared, and the other lanes carry on: a stopped conversation holds only itself, and a stopped league lane leaves every conversation running. **The one exception is a change to a setting**: the module settings named above, a division's eight channel commands, the `/bot` settings, roles and hub, `/module enable`, `/module disable` (bar turning `results` or `signup` off, each a change like any other). When its save fails nothing is saved, the reply says so and tells you to run the command again (the pastes and imports say to paste or import again), the log channel records one ❌ line naming the kind of fault, and the queue goes on to the next change. The same holds when its check cannot be made as it comes up to run. So does work done before its save that the save waits on (`/module enable` checking the channels its module kept): where it fails nothing is saved, and where it finds a kept channel the bot cannot use, the setting is refused, saying why. A setting refused as it comes up to run is refused as ever, saying why, and the queue goes on. Work that follows a setting and that the setting does not need (checking a template against the new colour, arming or removing the daily portrait job) cannot hold the queue either: the setting stays saved, and the reply says what was not done. **An attendance penalty changed mid-season is the exception to that**: it recalculates the season as `/attendance sync` does, so its sanction announcements, lineups and sheets stop the queue where Discord refuses them, as the sync's do, while its save still fails as a setting's does. A change the bot asked for itself keeps the rule. **`/bot init` keeps it too**: one that fails saves nothing, tells you to run it again and holds nothing behind it, and its fault is recorded in the host's log alone, there being no log channel yet. **So does the swap of the `/driver` and `/signup` commands** that follows switching test mode on or off, and a test season's completion, abort or cancellation: where Discord refuses it, the change stands, the reply and the log line say the `/driver` and `/signup` commands could not be changed and will be put right when the bot next restarts, and the queue goes on. Run nothing again for it: only a restart puts it right. When a job stops its lane, the log channel
gets one ❌ message, with **Retry** and **Discard** buttons, naming the job's number, the lane's channel where it is a conversation's, what it was,
the request, who asked and the kind of fault in plain words (that the bot could not read or write its database, that Discord refused a request, that the bot hit an internal fault, or the job's own reason), never the error's technical name, and the acknowledgement says the request is stopped
and will be tried again. The notice of the league's lane always mentions the league admin role; a conversation's does only when no other conversation's stop notice is standing. A change asked for meanwhile is acknowledged, joins the back, and says
which job the queue is stopped at; one of the settings that overtake a stop says instead that it runs at once, past the stop, and that the stopped job stays stopped. The bot tries the job again 1, 5, 10, 15, 30 and 60 minutes
after it first failed, writing no line for a try that fails until the last, which says the bot has
stopped trying on its own. **Retry**, for a league manager or a league admin, tries the job at once
and works at any time but while the job is being tried; after the hour it is the only way on, and a Retry that fails is recorded,
naming who pressed it. **Discard**, for a league admin alone, drops that one job and the queue runs
on, the log channel recording who discarded it and what was not done, with a link to each message a
failed post left standing, for you to delete by hand; the request's later jobs run,
each checking it is still due. A change's save discarded makes none of the change, and its reply says so, what still stands, and to run the command again (*"Nothing was added: no division was created. Run `/division add` again."*). **A job whose loss could stop a season from being started or completed, or would leave you no way to put it right, cannot be discarded**: the arming of a season's timed work once it is approved and of an amended round's; the opening of a round's results submission, and the clearing of a cut-short one at a restart; the replacing of a submission channel deleted by hand; saving the new lineup of a round moved ahead after it started, and keeping in it the drivers of a session saved afterwards; the save of a round's, a division's or a season's cancellation; forgetting a review that was taken down; the closing jobs of a penalty review and of an appeals review, of both approvals, and the marking of a resubmission; the opening of an appeals review; the ending of a round whose every session was entered as not held; marking a round's check-in over and placing its reserves; and, for a signup, posting a driver's review panel, the lapse and the choice of a correction, the timers of a signup, saving a submitted signup and ending one. Discard on one is refused, saying what would follow without it, and the refusal is recorded; the job stays stopped. A request stopped at its check whose first job is one of these cannot be discarded either; one whose later jobs only are can be. The only way on is to put right what stopped it and press Retry (or let the bot's own tries run). A job that goes through says so, and so does a stop that clears because the job is found no longer due or its request is refused at its check; either way its buttons come off. If a
channel or permission was the fault, put it right first, then press Retry. After a restart a
stopped queue stays stopped: the bot makes no try of its own, a line in the log channel says so,
and only Retry or Discard moves it (Discard is refused on any job that cannot be discarded; one that stopped the arming of a round's timed work again is not among them, and `/round rearm` puts it right). A button pressed by someone who may not use it, or on a notice
whose job no longer stops the queue, is refused and recorded; so is Retry or Discard pressed while
that job is being tried, which tells you to press again once the try has ended.

### `/bot init` — One-time server setup
*Access: League admin · Can be run from any channel, or by a server administrator*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `manager_role` | Role | ✅ | The role a league manager holds |
| `league_admin_role` | Role | ✅ | The Discord role that governs the bot and may undo a league entire |
| `interaction_channel` | Channel | ✅ | The only channel where bot commands are accepted. The bot needs View Channel and Send Messages there, and Attach Files where a lineup or calendar picture is on. A channel lacking any is refused |
| `log_channel` | Channel | ✅ | Channel where computation audit logs are posted. The bot needs View Channel and Send Messages there. A channel lacking any is refused |

Exempt from the interaction-channel rule, since no channel is configured until it has run — and it accepts Discord's **Administrator** permission, since the league admin role is one of the things it is setting.

**It is refused while a factory reset is still cleaning up**, with a reply to run it again once the clean-up has finished. That refusal goes to the host's log alone, as no server is claimed then.

**Its reply and its log line name all four settings**, the league admin role among them.

**After a pack, with test mode still on**, its reply adds that the `/driver` and `/signup` commands will show correctly once the bot is restarted, then to reload Discord (Ctrl+R on desktop) before using them: `/bot init` does not change the commands the server shows.

**It refuses a channel the bot cannot use.** Where either channel lacks a permission the bot needs there, `/bot init` is refused naming each permission missing and the channel it is missing in, and where both fail it names both, the interaction channel first. Nothing is claimed or saved, and the refusal goes to the host's log alone, as no log channel is set yet. It is judged again as the server is claimed, so a channel that breaks while the command waits refuses it then. A server already configured is answered that it runs once, and neither channel is judged.

**It runs once.** A second `/bot init` on a configured server is refused, not applied — it names the four commands below instead. To move the league to another server, [`/bot pack`](#bot-pack--ready-the-bot-for-another-server) frees this one first.

**After a pack it claims the new server** and takes the four settings afresh. Test mode and every module's settings are kept from before; only the channels and roles are new.

**It claims the server.** Once one server is set up, `/bot init` on any other is refused like every command there — see [One bot, one server](#one-bot-one-server). Where two servers race to run it first, the loser is told *"⛔ This bot already serves the league on another server. One bot serves one league."*

**It is a change on the queue.** It answers at once that it is under way (*"⏳ Saving the bot configuration. …"*) and updates that reply once it has run. A second `/bot init` on this server, asked before the first has run, is refused as it starts with the same "already configured" reply the first would have met. A fault saves nothing and holds nothing behind it: the reply says so, tells you to run `/bot init` again, and the fault is recorded in the host's log alone, there being no log channel yet.

The team list always holds the **Reserve** team, which has unlimited seats and cannot be removed or renamed. No other team ships with the bot — build the rest of the list with `/team add`.

---

### `/bot log-channel`, `/bot interaction-channel`, `/bot manager-role`, `/bot admin-role` — Change one setting
*Access: League admin · Can be run from any channel, or by a server administrator*

| Command | Parameter | Changes |
|---|---|---|
| `/bot log-channel` | `channel` | Where the bot writes its calculation log. The bot needs View Channel and Send Messages there |
| `/bot interaction-channel` | `channel` | The only channel where bot commands are accepted. The bot needs View Channel and Send Messages there, and Attach Files where a lineup or calendar picture is on |
| `/bot manager-role` | `role` | The role a league manager holds |
| `/bot admin-role` | `role` | The role that governs the bot and may undo a league entire |

Each changes **one** setting and leaves everything else exactly as it stands — the other three settings, your module switches, and test mode. Each change is recorded in the log channel, giving the new value and the one it replaced, and audited, as `/bot init`'s four settings are. The command answers at once that the change is under way, then updates that reply once it has run.

> **These are deliberately usable from any channel, and by a server administrator as well as by a league admin.** They exist for when one of the four settings is wrong — a log channel deleted, an interaction channel archived, either role removed by mistake. Requiring the interaction channel or a league role to run them would lock you out of the very failure they repair, and requiring the league admin role would leave a server that has lost it with no way to set one. These five commands are the only place Discord's Administrator permission reaches the bot at all. For the same reason, each of the four may overtake a stopped job at the head of the league's lane — the stopped job stays stopped, but a repair asked behind it need not wait with everything else.

Setting `/bot manager-role` or `/bot admin-role` to the role it already holds changes nothing: you're told so, it's logged as nothing changed, no audit entry is written, and the hub's permissions are left alone. The two channel commands, by contrast, refuse outright if you give them the channel they already hold, and refuse a channel on which the bot lacks a permission it needs, once that is settled: *"❌ The bot is missing permissions it needs in #channel as the bot log channel: Send Messages. Give the bot them there, or pick another channel. Nothing was changed."* Nothing is saved or audited then. The check is made again as the change starts, and a channel deleted meanwhile is refused as no longer on the server. Where the bot cannot tell, because the server is not to be had or Discord answers with an error, the channel is set.

If the bot has never been configured on the server, these refuse and point you at `/bot init`.

---

### `/bot base-role`, `/bot driver-role` — Set the league's two roles
*Access: League manager*

| Command | Parameter | Sets |
|---|---|---|
| `/bot base-role` | `role` | The role the league's members hold. Where the signup module is enabled, only it and the two league roles can see the signup channel, and opening signups pings it |
| `/bot driver-role` | `role` | The role the league's drivers hold. The bot grants it when a signup is approved, or, with the signup module off, when the driver's placement is confirmed, and takes it back whenever the driver returns to Not Signed Up |

Both roles are the league's, not the signup module's. Disabling a module does not clear them. Neither is required unless the signup module is enabled; while it is, `/signup open` and confirming a season's configuration each refuse until both are set, both are still on the server, and the bot can grant the driver role.

**The driver role must be one the bot can grant.** `/bot driver-role` refuses `@everyone`, a role managed by Discord or a bot (a bot's own role, Server Booster, a linked role), a role at or above the bot's own highest role, and any role at all while the bot lacks **Manage Roles** — each with the reason. Every approval grants it, and with the signup module off every confirmation of placements, and a grant Discord refuses would otherwise only reach the host's log.

Setting a new base role, while the signup module is enabled, moves the signup channel's permissions to it, and the role it replaces loses its access; while the module is off it moves the kept channel's permissions to the new role all the same, except where another setting has taken that channel, which it leaves alone. If Discord refuses the permission change, the role is still set and the channel can be fixed by hand. The driver role touches no channel.

Setting either role to the role it already holds changes nothing: you're told so, it's logged as nothing changed, no audit entry is written, and neither the hub's permissions nor, for the base role, the signup channel's are set again.

> **Both roles are fixed once a season's configuration is confirmed — unless one is deleted.** From then until the season ends, both commands refuse. A role deleted from the server can be replaced all the same: nobody holds it any more, and without it no signup window could open. The bot gives the replacement to every driver — everyone Unassigned or Assigned, test drivers aside — and names anyone it could not give it to, for you to give by hand. With the signup module off, a replaced driver role goes only to drivers whose placement is confirmed, the others being given it as theirs is. That holds for the base role too, the one time the bot grants it: it knows its drivers but not the rest of your members, so the reply reminds you to give it to them yourself. Where the grant itself cannot be carried out, the role is still saved: you're told it's saved but could not be given to the drivers, to give it to them by hand, and the base role's reply still reminds you to give it to your other members yourself.

**Both are fixed once a season's configuration is confirmed**, until that season ends. A driver role changed mid-season would leave every current driver holding the old one. Each change is recorded in the log channel and audited, each giving the new value and the one it replaced. Unlike the four settings above, these are ordinary commands, given in the interaction channel. The command answers at once that the change is under way, then updates that reply once it has run.

---

### `/bot hub-channel` — Set the hub
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `channel` | Channel | ✅ | The channel to hold the hub's panel |

The hub is the one channel every member of your league can use the bot from, rather than only its managers. The bot posts a single panel of buttons there, and each button answers whoever presses it; no role is needed beyond being able to see the channel.

**What the panel offers.** **About** is always there: pressing it tells you alone the bot's name, the version it is running — `v0.5.0` for a release, or `v0.4.0-230` for a copy taken between releases, counting the changes merged since `v0.4.0` — the date and time that version was made, shown in your own time zone, and a link to the project's repository. Quote that version when you report a problem. Modules add their own options as they are built, offered while they are enabled, and About stays after them. The panel is brought up to date whenever a module is switched on or off, and posted again if somebody deletes it, at the latest when the bot next starts. Each of these is a job of the change queue, and the start asks the queue for it. Its buttons keep working across a restart.

**Who can see it.** Holders of the league's [base role](#bot-base-role-bot-driver-role--set-the-leagues-two-roles), or every member where you have set none, and holders of the manager role and the league admin role. Nobody but the bot can post there, so the panel stays in view. Setting the hub replaces the channel's own permissions, so use a channel of its own. Changing the base role or either league role later sets them again. If the base role you set has since been deleted from the server, the hub stays closed to members and the reply says so.

**Moving it** posts the panel in the new channel and then deletes it from the old one, each a job of the change queue, and clears the permissions the bot set in the old one. The hub may not share a channel with anything else the bot posts to. The bot needs View Channel, Send Messages, Embed Links, **Manage Channel** and **Manage Permissions** on the channel, and refuses before changing anything if it lacks any, naming each permission missing, as every command setting a channel does. A permission Discord refuses is named in the reply and the log channel, and the hub stays set. A panel Discord refuses or cannot post stops the change queue like any post, with Retry and Discard on its notice, and the hub stays set.

This is a change on the queue: you are told at once that it is under way ("⏳ Setting **Hub channel** to <#…>. This message will be updated when it is done; if it takes longer, the log channel will say so."), and that message is updated once it has run. Where the permissions cannot be set at all — a fault of the bot's own, not Discord refusing one — the hub is still set, and the reply adds "⚠️ The setting is saved, but the hub's permissions could not be updated.".

---

### `/bot pack` — Ready the bot for another server
*Access: League admin*

No parameters. Where it is refused, it is refused at once (see below). Otherwise it asks first, in a message only you can see, naming what it will clear and ending **This cannot be undone.**, with **📦 Pack** and **Keep it**. The question lapses after two minutes, changing nothing, and only you can press either button. **📦 Pack** turns it into "✅ Confirmed. The outcome follows." and the pack is carried out; **Keep it** turns it into "↩️ Kept. Nothing was done from this confirmation." and the log channel records the cancel.

Frees the bot from this server so that `/bot init` on another can claim it. What belongs to the league goes with it; what belongs to this server stays behind.

| Kept | Cleared |
|---|---|
| Every driver profile, with its accounts, history and portrait — test drivers too | The four bot settings, which frees the claim |
| Every completed and cancelled season | The base role and the driver role, every team's role, the hub channel, and the signup channel |
| The team list and the points configurations | Open signup wizards, undelivered log lines waiting to be retried, the confirmations noted as open, and the season review prompt |
| Test mode, and every module setting that is not a channel or a role | The bot's record of which messages it posted, and all scheduled work (the daily portrait refresh and the results module's sweep of lapsed amendments aside) |

**Refused while there is a current season** — one at any stage short of completed or cancelled — naming the season and its stage as the stages are named elsewhere ("Ongoing, signups open"; "no stage" where it has none). The refusal ends with the one command that ends the season at that stage, and no other: `/season abort` in Configuration and Waiting, `/season cancel` in Signups and Placements, `/season complete` in Pending completion, and in the three ongoing states `/season complete` once every round is finished, or `/season cancel`. A season with no stage is told only to end it. **Refused while any lane of the change queue holds a job**, one waiting, running or stopped on a failure; the note that its own question is open, while still waiting, is not such a job, and a stopped job is never passed over. A job in hand is named first, whether or not a season is current, so the season's refusal is met only once the queue is clear. The refusal names the job, and its lane, it would wait on: let the queue finish, or press Retry (a league manager or admin) or Discard (a league admin) on a stopped job's notice in the log channel, then pack again. It is allowed in test mode.

**Nothing in Discord changes.** The bot's messages stay on this server, and their buttons are refused from then on. The bot stays in the server too, refusing every command there once another server has claimed it; remove it when you are ready. The pack is written to the log channel as it begins, saying it is under way, before the log channel is cleared, and audited with every setting and role it cleared. Once it is done no log channel remains, so a fault after that point goes to the host's log alone.

---

### `/bot factory-reset` — Return the bot to a fresh install
*Access: The Discord server owner alone · Can be run from any channel*

No parameters. It asks first, in a message only you can see, naming what it will erase and ending **This cannot be undone.**, with **💥 Erase everything** and **Keep it**. The question lapses after two minutes, changing nothing, and only you can press either button. **💥 Erase everything** turns it into "✅ Confirmed. The outcome follows." and the reset is carried out; **Keep it** turns it into "↩️ Kept. Nothing was done from this confirmation." and the log channel records the cancel. Where the bot holds no server configuration (it was packed, or never set up), there is no log channel to write to, and a cancel or a lapse goes to the host's log alone.

Erases the league entire and cleans the bot out of this server. Only the server's **owner** may run it — no role and no permission lets anybody else, however much of the server they administer.

1. **A backup first, always.** Both of the bot's databases are copied on the host, beside the live ones, as `bot.factory-<moment>.db` and `scheduler.factory-<moment>.db`. If the backup cannot be taken, nothing is erased: the reply says so and the failure is written to the log channel. Each factory reset keeps its own backup. **Restoring one is done on the host**, not by a command.
2. **Then the wipe.** The bot holds only the packaged circuit list and the Reserve team afterwards — no seasons, drivers, other teams, settings or scheduled work — and serves no server. `/bot init` starts again from the beginning.
3. **Then the clean-up.** The bot deletes the channels it created (signup wizard channels, results submission and amendment channels), and **its own messages** in every channel it posts to, in every season. Nobody else's messages are touched.
4. **Then one line in the log channel**, once the clean-up ends however it ends, naming you, what was erased and how the clean-up ended. It is the one message of the bot's left standing; if it cannot be posted it goes to the host's log.

**Where test mode was on**, the reply adds that the `/driver` and `/signup` commands will show correctly once the bot is restarted, then to reload Discord (Ctrl+R on desktop) before using them: a factory reset does not change the commands the server shows.

> **The clean-up can take a long time.** Discord deletes messages under 14 days old in batches, but older ones one at a time and under rate limits. The bot sends you a direct message and edits it as it goes, naming each channel before it starts on it, so if the clean-up is interrupted the message says where it stopped. When the clean-up ends, the result arrives as a new direct message, so you are notified, and the progress message is removed. If your direct messages are closed, the progress and the result go to the host's log instead. A channel the bot cannot clean is listed at the end and skipped. A second factory reset, and `/bot init`, are refused until the clean-up has finished.

> The bot needs **Manage Channels**, **Manage Messages** and **Read Message History** for the clean-up — all among the [bot permissions](#bot-permissions-oauth2-scopes-bot-applicationscommands) it is invited with.

---

### Season Setup Workflow

A season begins with `/season setup`, in **configuration**: settle the team list, the modules and their settings, and whether the season runs in test mode. `/season config-review` checks that configuration and posts a **✅ Confirm configuration** button. Once confirmed, the season moves on — to waiting for its signup window where the signup module is enabled, or straight to placements where it is not. In placements you add divisions with `/division add` and rounds with `/round add`, then review with `/season placements-review` and press its **Approve** button.

**Every command below that builds the season is a change on the queue**, as [Slash Commands](#slash-commands) sets out: `/season setup`, `/division add`, `duplicate`, `delete`, `rename` and `amend`, and `/round add`, `add-bulk`, `add-xml`, `delete` and `amend`. Each answers at once that it is under way and updates that reply once it has run; each is recorded in the log channel and audited — a round added by an import with an entry of its own; each refusal is judged again when its turn comes, so a division or round deleted, a name or tier taken, or the season moved on while it waited refuses it then, in the words you would have met on asking; and the division or round you named is the one changed, even if it was renamed or renumbered meanwhile. A fault in its save stops the queue; if a league admin discards it, nothing was done, and the reply says so and to run the command again. Giving a division or a round the values it already holds changes nothing, records that nothing changed, and writes no audit entry.

> **A channel does one job.** Every command that sets a channel — a division's eight (`/division lineup-channel`, `/division calendar-channel`, `/weather channel`, and the `/results channel` and `/attendance channel` commands), then `/bot interaction-channel`, `/bot log-channel`, `/bot hub-channel` and `/signup channel` — refuses a channel already set as something else anywhere on this server, naming what holds it. A channel kept by a module that is switched off is not held: another setting may take it, and the module gives it up when it is switched on again, naming it to be set again; until then, its lines in the placements review may still show that channel. Two divisions cannot share a results channel, and a calendar channel cannot double as a log.
>
> This is not tidiness: several postings **replace** the message they last put up, finding it by an id stored against the channel, so two purposes in one channel is how one output deletes another's message. Setting a channel to the value it already holds is refused too, in its own words — nothing else holds it, and nothing changes.

#### `/season setup` — Start season configuration
*Access: League manager*

Creates a season dated today — the date in UTC — in **configuration**. It is a change on the queue (*"⏳ Starting the season setup. …"*), recorded in the log channel and audited; a second setup asked while the first waits is refused when its turn comes, in the same words. Its divisions and rounds are built later, once it reaches placements. Refused if a season is already live for this server, whatever its stage — a server holds **one** live season at a time, so end the running one with `/season complete` or `/season cancel`, or abandon one whose signup window has not opened with `/season abort`, before starting another. Completed seasons, and seasons cancelled once raced, do not count and are kept indefinitely.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `game_edition` | Integer | ✅ | Game edition year — `25` for F1 25. Range 1–9999 |

#### `/season config-review` — Review and confirm the configuration
*Access: League manager · Configuration only*

No parameters. Posts a report of the season in configuration — test mode, each module on or off and whether that can still change (Signup is fixed once the configuration is confirmed; any other module can be switched on only until placements are confirmed, and off later, but never back on once placements are confirmed), the league's base role and driver role, the team list with its roles, and the configuration of each enabled module in the words of `/season placements-review`: the signup settings, the attendance settings, the attached points configurations, the weather deadlines and the image outputs — and checks everything that can be checked before the season has divisions:

- where the signup module is enabled, its channel and the league's base role and driver role — the channel still on the server and holding the permissions the bot needs there, both roles still on the server, and the driver role one the bot can grant — each fault naming the command that puts it right, and the **✅ Confirm configuration** button withheld while one stands;
- every team's shorthand and full name, against the naming rules;
- where the attendance module is enabled and auto-reserve is on, that the Reserve team has a role — without one the league [runs without reserves](#running-without-reserves), so the fault names both ways out, `/attendance config autoreserve 0` and `/team modify team:Reserve`;
- where the results module is enabled, that a points configuration is attached, that each attached one exists, and that its tables are in order;
- where the images module is enabled, that the rasteriser is installed, that every template an enabled output draws is valid, the per-tier colours and the driver portrait settings.

Where the images module is enabled, its configuration has a message of its own, headed **Image output**. Too long for one message, it is divided between its entries (its outputs, its lists of templates, its asset directories), each output kept with the reasons beneath it. Where it is not enabled, the message is still posted and holds the nationality switch alone (*✅ Nationality switch: on* or *❌ Nationality switch: off*), the switch governing a league whose images module is off.

Your reply says it is under way, then *✅ Configuration review posted.* once the review is up. With nothing at fault the report ends with a **✅ Confirm configuration** button, governed like the Approve button below: the reviewer or a league admin may press it, it stands for five minutes, and it refuses if the season changed after the report was posted. A press refused for any other reason leaves the review standing, to press again once you have put it right, unless the season has changed meanwhile, which closes it; a press from someone who may not confirm, one made while another is being worked or one made while a confirmation is already in hand leaves it as it was. Every press is answered at once, privately, Discord showing "thinking…" while the checks run. **A press the bot takes in hand is then acknowledged** (*"⏳ Confirming season 3's configuration. …"*), naming its first job, and the review comes down as the change queue accepts it. A second press while a confirmation is waiting, running or stopped is refused, naming no job. The season's move, the signup settings it keeps and the confirmation's own record are saved together or not at all; a fault stops the queue, and if a league admin discards it, nothing has been confirmed and the season is still in configuration — run `/season config-review` again. Every check is made again when you press it, and again at `/season placements-review` — save the league's base role and driver role, which confirming the configuration fixes until the season ends. This review is the only one that reports them; `/season placements-review` does not repeat them. Mid-season, `/season placements-review` repeats only the image checks: the season has settled the rest.

> **Confirming fixes the configuration for the season.** From then until the season ends, the team list, the game edition, test mode and the signup module's settings cannot change, save its time slots, which can be added and removed until the season's signups first open.

#### `/division add` — Add a division
*Access: League manager · Placements only*

Divisions are built once the season is in **placements** — after its configuration is confirmed and, where the signup module is enabled, its signup window has closed. You plan divisions around the drivers who actually signed up, so the command is refused in configuration, while waiting for the window, and while it is open.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name (used to reference it in subsequent commands) |
| `role` | Role | ✅ | Discord role pinged by this division's forecasts (phases 1–3), check-in call, attendance notice of a division's or a season's cancellation and weather invalidation notice |
| `tier` | Integer | ✅ | Tier number for this division (1 = top tier; must be 1 or higher, and unique within the season) |

Tiers must additionally be **sequential from 1 with no gaps** across the whole season. That is checked at approval, not here, so a half-built season may hold a gap while you are still adding divisions.

**Naming.** A division's name heads every posting and every graphic of the division, so it cannot hold a role mention, `@everyone` or `@here`, a mention of a member, an emoji, or Discord formatting such as `**bold**`. The command refuses such a name and says what it found. The same holds wherever a division is named: `/division duplicate`, `/division rename` and `/division amend`.

Division channels are not set here. Assign them afterwards with `/division lineup-channel` and `/division calendar-channel`, and with each enabled module's own: `/weather channel`, the `/results channel` commands and the `/attendance channel` commands.

#### `/division duplicate` — Copy a division with a datetime offset
*Access: League manager · Placements only*

Clones all rounds from an existing division into a new one, shifting every scheduled_at by the given offset, and seeds it with the team list. Useful for multi-division season setups with staggered schedules. The copy takes none of the source's channels. The reply names the source as it is stored, whatever case you typed it in.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `source_name` | String | ✅ | Name of the division to copy from |
| `new_name` | String | ✅ | Name for the new division |
| `role` | Role | ✅ | Discord role for the new division |
| `tier` | Integer | ✅ | Tier number for the new division (must be 1 or higher, and unique within the season) |
| `day_offset` | Integer | — | Days to shift all round datetimes (can be negative). Default: `0` |
| `hour_offset` | Float | — | Hours to shift all round datetimes (can be negative; decimals OK). Default: `0.0` |

#### `/division delete` — Remove a division from the season
*Access: League admin · Placements only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Name of the division to delete |

Permanently removes the division and all its rounds from the season.

> A division with a driver placed in it cannot be deleted. Unassign its drivers first with
> `/driver unassign`. It is refused in those words when you ask, and again when its turn comes.

#### `/division rename` — Rename a division
*Access: League manager · Placements only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `current_name` | String | ✅ | Current name of the division |
| `new_name` | String | ✅ | New name for the division |

#### `/division amend` — Correct a division's name, tier or role
*Access: League manager · Placements only*

At least one optional field must be provided; the command is refused if all three are omitted. Correcting a division after the fact is what this is for — `/division rename` changes only the name.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Current name of the division to amend |
| `new_name` | String | — | New name for the division |
| `tier` | Integer | — | New tier number (must be unique within the season) |
| `role` | Role | — | New Discord role for the division |

#### `/round add` — Add a round to a division
*Access: League manager · Placements only*

Round numbers are **auto-assigned** by sorting all rounds in the division by `scheduled_at`; there is no manual `round_number` parameter.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division_name` | String | ✅ | Exact name of the division this round belongs to |
| `format` | String | ✅ | Race format: `NORMAL`, `SPRINT`, `MYSTERY`, or `ENDURANCE` |
| `scheduled_at` | String | ✅ | Race date and time in ISO format: `YYYY-MM-DDTHH:MM:SS` (UTC). A time given with a zone, such as `2026-06-14T20:00+02:00`, is converted to UTC |
| `track` | String | — | Track ID or circuit name — use the autocomplete dropdown (e.g. `12` or `Silverstone Circuit`). What the dropdown displays (`12 – Silverstone Circuit`) is accepted too, so a pasted or retyped entry works; circuit names are matched regardless of case. Required for every format except `MYSTERY`, where it must be omitted. |

> **Two rounds of one division cannot share a start time.** The command refuses the second, naming the round already there. Approval has always refused a season holding such a pair — this catches it at the moment you can still fix it easily.

#### `/round add-bulk` — Add many rounds at once from a pasted list
*Access: League manager · Placements only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division_name` | String | ✅ | Exact name of the division these rounds belong to |

Opens a box. Write one round per line as `datetime, format, track`, with the time **in UTC**:

```
2026-06-14T18:00, Normal, 14
2026-06-21T18:00, Sprint, Hungaroring
2026-06-28T18:00, Mystery
```

The track takes the same forms `/round add` takes — an ID, a name, or the dropdown's `14 – Hungaroring`. A `MYSTERY` round must leave it out: its circuit is decided when it is run, and a line that names one is refused with the rest of the import. The box holds 2000 characters — comfortably a full season with short track IDs, fewer if you write circuit names out.

#### `/round add-xml` — Add rounds to several divisions from XML
*Access: League manager · Placements only*

No parameters. Opens a box taking a calendar for one or more divisions:

```xml
<config>
  <division name="Pro">
    <round>
      <datetime>2026-06-14T18:00</datetime>
      <timezone>Europe/Lisbon</timezone>
      <format>Normal</format>
      <track>14</track>
    </round>
  </division>
</config>
```

Unlike the other two commands, `<datetime>` is a **local** time in the zone `<timezone>` names, and the bot converts it to UTC. Use an IANA zone name (`Europe/Lisbon`, `America/Sao_Paulo`), spelled exactly — the names are case-sensitive. Rounds need not be listed in date order. Around 23 rounds fit in one box.

> **Both import commands add to what is already there** — they never replace it. A calendar too long for one box goes in over two or three runs.
>
> **One bad entry rejects the whole import.** Nothing is added, and every fault is listed at once with the line it is on, so you fix the text and paste it again. This is deliberate: round numbers come from sorting the whole division by date, so a half-finished import would renumber the rounds around whichever ones landed.

#### `/round delete` — Remove a round from the season
*Access: League admin · Placements only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division_name` | String | ✅ | Name of the division containing this round |
| `round_number` | Integer | ✅ | Round number to delete |

Deletes the round and renumbers remaining rounds by date.

#### `/season placements-review` — Review the season's configuration
*Access: League manager · Placements, and mid-season while drivers are being placed*

No parameters. Displays the season's configuration, ending with a message asking whether you accept it and carrying the **✅ Approve** button. Each module is listed on or off, in the same words as in `/season config-review`, with whether that can still change: approving fixes every module other than Signup, so one left off stays off, and one switched off later stays off. Refused unless the season is in **placements** — a season still in configuration is reviewed with `/season config-review`.

**The review is posted on the change queue, in order**: a notice that the graphics are being drawn, the report, then for each division its banner, its configuration and its pictures, then the unsettled signups, and, last, the question with its button. Each picture stands in its own division's block, with its date or role warning directly after it, and the notice goes once the last picture is up. Your reply says it is under way, and a stopped queue holds the whole review. A post Discord refuses stops the queue like any other, with Retry and Discard on its notice.

The image outputs have a message of their own, headed **Image output**. Too long for one message, it is divided between its entries (its outputs, its lists of templates, its asset directories), each output kept with the reasons beneath it. Where the images module is not enabled the message holds the nationality switch alone, as in `/season config-review`.

**A picture drawn with notices is named in your reply.** When the review's calendars and lineups were drawn but not exactly as your templates and artwork asked, your reply ends with **⚠️ Image notices**: each picture (*Pro calendar*, *Pro lineup*), a *see them in the log* link to the log message holding its notices, and each notice beneath. Your reply opens *✅ Placements review posted.*, the notices beneath it where there are any, and a notice survives a Retry of the post.

> **Three things hold the button back that the report does not otherwise show.** The season must hold at least one division that is not cancelled. Every signup must be settled: no driver may still be Unassigned, awaiting approval or correcting their signup — place them with `/driver assign`, turn them down with `/driver reject`, or finish reviewing their signup. And every division must have every channel it posts to — its **lineup** and **calendar** channels, and each channel an enabled module needs (weather; results, standings and verdicts; check-in and attendance) — set, and still on the server. The review lists every unsettled signup by name in its public report, names each channel at fault with its division and the command that sets it, and the approval refuses on the same reading. A channel the bot cannot see or post in, or lacks a permission it needs there (Embed Links for the lineup, Attach Files for a picture), is named with the permission it lacks, the same as a channel gone: *"**Pro**'s lineup channel is missing permissions the bot needs there: Embed Links — give the bot them, or `/division lineup-channel`."* A channel the bot merely could not look up, a Discord server error say, is not counted missing: only one Discord says is gone, or refuses to show the bot, is named.

> **Approving commits every placement.** Until then a placement stands outside the championship; approving grants the division and team roles (the division's alone to a driver whose team has no role set), and with the signup module off the driver role besides, where you have set one, and posts the lineups, as described below.

> **Mid-season, the review covers the new drivers only.** When a signup window closed mid-season leaves drivers to place, the season waits in *ongoing, placements* while you place them with `/driver assign`. `/season placements-review` then shows each division's lineup as it will stand, lists the drivers to confirm after the lineups, and offers **✅ Confirm placements**, governed like the Approve button. Every division's lineup is shown alike: where lineups are drawn as pictures, each is drawn with its new drivers seated in it, and otherwise each is text.
>
> The button is held back, each reason told to you privately, while anything would stop the confirmation: a signup still unsettled; a channel a division posts to that is not set, has been deleted from the server or lacks a permission the bot needs there; a fault in the image module's configuration — the rasteriser, a template an enabled output draws, the per-tier colours or the portrait settings; or a lineup the review shows that will not draw. Pressing the button checks the signups, the channels and the image configuration again. The league's roles, the signup settings, the team list and the points configurations are not checked again mid-season: the season settled them when its configuration and its placements were first confirmed. Where every division is already done, the button is refused, and so is a confirmation that finds it so when it runs: there is nothing left to place drivers into, and `/season complete` winds the season down. Pressing it is acknowledged at once, naming the confirmation's first job, and a second press while one is waiting, running or stopped is refused at once, naming no job. The placements and the season's return to ongoing are saved together or not at all, and audited; then each new driver's roles are granted, and each affected division's lineup posted once, each a job of its own on the change queue. A driver Discord reports absent from the server is passed over; a role or lineup Discord refuses stops the queue until it is retried or discarded, and never undoes the confirmation. If the season has changed since the review, the confirmation is refused when it comes to run, in the words of the button's own refusal, and the queue goes on. Until the confirmation, the new drivers are outside the championship: no roles, no lineup, no check-in, no results or standings, while the season's rounds carry on without them.
>
> The placements stand once confirmed, even where something after them cannot be done. Your confirmation, updated when the last job is done, says how many placements were confirmed and, where every lineup owed was posted, that the updated lineups are in their channels. It lists anything that could not be done under **Not everything could be done**: a driver the bot could not give their roles, whom you give them by hand, a lineup not posted, which is posted with the next change to its division's drivers, or a division's earlier lineup message that could not be deleted, with its link, which you delete by hand, the new one standing. No job of the confirmation is one that cannot be discarded: if its save is discarded, nothing has been confirmed and the season is still placing drivers, so run `/season placements-review` again. If the confirmation cannot reach you, the channel the review was in is told instead, as at approval; the log channel records the confirmation in one line.

The report arrives as **one message per subsection**, in this order: the season and its enabled modules; signup; attendance; points configurations; weather; image outputs. A subsection with nothing in it — a module you have not enabled — is not posted at all, saving the image outputs, which state the nationality switch whatever the module's state. The per-division blocks follow, as before. Each subsection is split further if it alone is too long for one Discord message, because an over-long message is refused whole rather than truncated.

**The review shows you what your league will actually get.** Where the images module is on and the `calendar` or `lineup` aspect with it, that division's calendar and lineup arrive as the drawn pictures rather than as text — the same pictures the season will post once approved. With the aspect off, you get the text exactly as before. The warning naming teams with no Discord role assigned is a finding of the review rather than part of the lineup, so it is shown either way.

The image subsection also lists the eight **asset directories** and the path each is set to, marking any the bot cannot read. A folder that has been moved or renamed produces pictures full of placeholders, which looks the same as artwork you never supplied — seeing the path is what tells the two apart. `/images config view` names the fault in full.

> **A picture that cannot be drawn withholds the question.** You are told privately which picture failed (or, once your reply can no longer be updated, the log channel is), that section falls back to its text so the report is still complete, and no question is posted: no button, no five minutes and no notice of expiry. There is no command that approves around it — the button is the only route — so fix the template or the artwork it names — or, where it says the fault is in the bot, wait for the host to clear it, or, where Inkscape is missing, for the host to install it — and run `/season placements-review` again.
>
> **So does every other fault in the image module's configuration** — the rasteriser missing, a template an enabled output draws that will not load, a tier colour a template wants and a division lacks, or the portrait settings — and a lineup template with too few blocks or seats for a division. The review draws only the calendar and the lineup, so these are checked rather than drawn, the same way `/season config-review` checks them, and each is named in the same note. A template belonging only to an output you have switched off holds nothing back. Pressing a button that was offered before one of these arose refuses on the same faults, with nothing committed.
>
> **A team name breaking the naming rules withholds it too.** `/season config-review` refuses such names, so a season rarely gets this far with one; the team list is fixed once the configuration is confirmed, so the only way out is `/season cancel` and configuring the season again.
>
> **Auto-reserve without reserves withholds it too.** Where the attendance module is enabled and auto-reserve is on while the Reserve team has no role, the review offers no Approve: switch auto-reserve off with `/attendance config autoreserve 0`, or give the team a role with `/team modify team:Reserve`, then run `/season placements-review` again. Pressing Approve refuses the same, privately, with nothing committed.
>
> **A signup channel that is unset, deleted or unusable withholds it too.** Where the signup module is enabled, the review names the signup channel when it is unset, no longer on the server, or missing a permission the bot needs there (saying which), and offers no Approve until it is put right: with `/signup channel` where it is unset or deleted, by giving the bot the permissions where it is unusable, since `/signup channel` is refused once the configuration is confirmed unless the channel is gone from the server. Pressing Approve refuses the same, privately, with nothing committed.

#### Approving — the button in `/season placements-review`
*Access: the reviewer, or a league admin*

**No command confirms placements.** A season is approved by pressing **✅ Approve** on the report `/season placements-review` posts, and from nowhere else. Approving commits a season, and the review is the evidence it is committed on — a command that could be run without one let a manager commit a season they had not looked at.

> **A calendar with dates already behind you withholds the button.** Two things can be wrong with a season's dates, and each division's calendar in the review says which of them it has.
>
> **A round that has already run.** A round's result submission opens at the round's own moment, and one armed in the past would be opened late, at once, and not at the round's moment. This counts **whatever modules you run**: a league with neither weather nor attendance has no windows to miss, but it has this.
>
> **A round already inside one of its windows.** Every scheduled thing a season does happens a configured distance *before* the round — the check-in call five days out, the last notice a day out, the check-in deadline two hours out, and each weather phase at its own deadline. Review on the Thursday before Sunday's race and the five-day call is two days behind you.
>
> **Only the latest round of each kind is named**, on that division's own calendar. Every earlier round is implied by it: move the calendar past the round the review names and you have moved it past all of them. A round that has already run is named once, as such, and not again for the six windows it also missed.
>
> The approval checks it again when the button *is* pressed, because the review stands for five minutes and a round can cross a window while it sits there. Then it is refused privately with **nothing committed**.
>
> Fix it by moving the round with [`/round amend`](#round-amend--amend-a-round-in-the-active-season) or, for a window, by shortening the window instead, then run `/season placements-review` again. Both are your call, which is exactly why the bot will not choose for you: the alternatives are posting the call late, posting nothing, or running the round with no check-in at all — and that last one records **perfect attendance for the whole division** for a round nobody was asked about.
>
> Only the enabled modules' windows count — but the round's own moment is judged whichever modules are on. A cancelled round is ignored either way. **Test mode is not exempt**, so a test season has to be built with its rounds still to come and beyond every configured window.

Pressing it is answered at once, privately: Discord shows "thinking…" while the approval's checks run, and a refusal, the backup question under test mode, or the acknowledgement naming its first job then takes its place. The acknowledgement is updated when the approval is done. The season's sessions, placements, points and state are saved together; then the timed work is armed — every round's result collection whatever modules you run (with weather and results both off it simply closes the round at its moment, so the season can be completed), the weather phases with weather on, and with the attendance module on every round's check-in call, reminder and deadline — each driver's roles are granted (the driver role among them with the signup module off, where you have set one), and each lineup, calendar and opening classification and sheet is posted, each a job on the queue.

**The review is deleted once Approve is pressed and the queue has accepted the approval**, and not before — the whole report, pictures included, not just the button. It comes down ahead of the approval's own work, in the same breath as the queue accepts it, and never for a press the queue refuses at once, which leaves the review standing unless the season has changed meanwhile. It described a season waiting on a decision, and the decision has been made; leaving it would put a long stale scroll above everything the bot posts next. An approval that is then refused when its turn comes, or discarded by a league admin, leaves the season in placements and the review gone: run `/season placements-review` again. Your confirmation that the season was approved is private to you and stays. An expired review is cleared the same way, for the same reason.

**Once committed, the approval stands, even where something after it cannot be done.** Any job after the save that fails — the arming, a grant or a post among them — stops the queue until it is retried or, save the arming, a league admin discards it. The arming cannot be discarded: put right what stopped it and press Retry, since without it no round would ever run. A picture the approval drew with notices is named in the confirmation too, whatever else it says: **⚠️ Image notices** lists each calendar, lineup, opening standings table and opening attendance sheet (*calendar — Season 3 Pro*, *lineup — Pro*), a *see them in the log* link to the log message holding its notices, and each notice beneath, as `/division calendar-sync` does. Your confirmation lists each one discarded, under **Not everything could be done**:

- a driver the bot could not give their roles (the driver role too, with the signup module off) — grant them by hand, and [`/team lineup`](#team-lineup--show-the-confirmed-team-lineups-of-the-season-being-raced) shows who is placed where;
- the notice that the season's posts were being made, where it could not be posted;
- a lineup that was not posted — no command posts one again, and it is posted with the next change to that division's drivers;
- a calendar that was not posted — post it with [`/division calendar-sync`](#division-calendar-sync--repost-a-divisions-calendar) while the season is still being raced;
- opening standings and attendance sheets that were not posted — no command posts them again, and each round's results and attendance post them as usual;
- part of a division's opening standings left standing when the job stopped, naming the channel and the message — delete it by hand;
- that notice, where it could not be deleted, with its link — delete it by hand.

The same list is added to the approval's line in the log channel. A driver who has left the server is simply passed over.

> **If your confirmation cannot reach you** — the approval took longer than fourteen minutes, or the bot restarted while it ran — the channel the review was in is told instead, in one line that mentions you: whether the season was approved, and that the log channel has the rest. Discord gives the bot fifteen minutes to answer a button, and an approval that waited on the queue or was stopped on a failure can outlast them. Once your reply can no longer be updated, the same line follows an approval refused when its turn came on the queue, with the reason beneath it, and one a league admin discarded before it began, saying it was not approved.

**Who may press it.** The person who ran the review, or a **league admin**. Anyone else who presses is told so privately and nothing is approved. That check matters because the question is posted publicly: a league manager can review a season and then ask a league admin to approve it, which is the point of putting it where both can see it.

> **The button stands for five minutes**, counted from when the question was posted (which the queue reaches after the report), whatever is pressed meanwhile, and only for the season it was posted for. When they pass, the message is deleted and replaced by a notice mentioning whoever ran the review, saying it has expired and must be run again. The same happens if the bot restarts while a review is standing — the five minutes cannot have run while it was down, so the queue takes the question and its report down at startup rather than leaving them waiting for a press nothing would answer. A press made after the five minutes is refused and recorded, and approves nothing, even while the queue is stopped. So is one made while the bot is taking the review down: it is told the review is being taken down and that nothing was approved by that press, and to run the review again if it was not approved.
>
> A press that is refused — a date gone by, a channel missing, the drawing program gone, or anything else the approval checks — or that you cancel at the backup question, or that fails on a fault in the bot, leaves the review and its button standing, to be pressed again once you have put it right, until the five minutes are up. The exception is a press refused or cancelled once your season has changed since the report was drawn up, which closes the review, as below. A press refused before the season is looked at — from someone who may not approve, while another press is being worked, or while an approval is already in hand — leaves the review as it was. Otherwise only a press the bot takes in hand takes the review down. While a press is being worked the review does not expire under it, and a second press meanwhile — a double-click — is refused, so a season is never approved twice, and so is Approve on another review of the same season while the approval is waiting, running or stopped; that press is not asked the backup question.
>
> Before it expires, the button refuses if anything about your season has changed since the report was drawn up — a round edited, a channel moved, a driver seated, a signup approved or turned down, test mode or the team list changed, a template file altered — and it names what changed. Nothing is approved, and the review is deleted as an expired one is, but the notice that replaces it mentions whoever ran the review and says it was closed because the season has changed, not that it expired, and to run `/season placements-review` again. The same is checked again when the approval is carried out, with the dates, the channels, the drawing program and every refusal an enabled module gives the approval — the signup channel's, the points configurations' — in case it waited on the queue; one found then approves nothing, is told as any refusal is, and the queue goes on; a season that changed while the review itself waited on the queue refuses the button too.
>
> That is what the report is for: **what you read is what you approve.** It is also why the button needs no drawing of its own before it approves: the review already drew your calendars and lineups, and a season provably the same will draw the same. The pictures the approval posts — lineups, calendars and the opening classification and sheet — are drawn afresh as they are posted.

**Under test mode, it offers to save first.** With test mode on, pressing Approve pauses just before committing anything and asks whether to back the databases up — after every check has passed, and before the schedule is armed or anything is posted. Answer it, decline it, or cancel the approval outright, which leaves the review standing to press again, unless your season has changed meanwhile, which closes it. The question inherits what is left of the review's five minutes, so leaving it unanswered expires the review and approves nothing. Each answer changes the question in place, with no buttons left: "💾 Saving the databases, then approving.", "✅ Approving without saving." or "❌ Cancelled. Nothing was approved or saved from this question."; and the expiry is said in the question itself, "⏱️ This review expired while the backup question went unanswered. Nothing was approved from it. Run `/season placements-review` again if it is still needed.", not in a message beside it. See [Testing with test mode](docs/how-to/test-mode.md).

---

### Active Season Commands

#### `/season status` — Summary of the season being raced
*Access: League manager*

No parameters. Shows where every round of the season being raced — one whose placements are confirmed — stands, in a reply only you can see; with no such season it says "ℹ️ No season is being raced on this server." It changes nothing and is never recorded. Emoji sit beside the words, never in place of them.

It opens with the season's number and its stage in words, and its start date (`**Season 1 — Ongoing**`). Then, for each division in the order they were made, one line naming its **next round** — the first round by date that is not called off, whose time is still ahead and whose results have not begun, a mystery round included, as "➡️ Next round: Round 4 · Mystery · <date>", or "None remaining" — followed by every round of the division by its time: number, track (or "Mystery") and date. A cancelled division is marked "~~[CANCELLED]~~", and a round the league called off is listed as "🚫 called off" with nothing beneath it. Under test mode the next round moves on as `/test-mode advance` races the rounds.

Under every other round, raced or not, there is one line for each module that is on and has work for it, with the module's own word for where the round stands and each step in order: ✅ done, ⏳ due on a date, ⏭️ passed over, ⚠️ due on a date with **no timer**, or 🧪 due on a date and **run by `/test-mode advance`**.

- **🌦️ Forecasts** — Phase 1, 2 and 3 and the clean-up, or for a mystery round the notice and the clean-up. A forecast or a notice never posted for a round whose race has been run is passed over.
- **📋 Check-in** — 💤 not called yet, 📬 open, 🔐 closed (the deadline has run) or 🧹 cleared, with the call, the last notice (left out where it is set to 0), the deadline and the clean-up. A last notice never sent before the deadline ran is passed over.
- **🏁 Results** — 🔒 not open yet, ✍️ results to enter, 🚩 in reports, ⚖️ in appeals or 🏆 final (➖ not held where every session was entered as not held). From the opening of the submission on, each session of the round follows by name, "Qualifying" and "Race", or on a sprint round "Sprint Qualifying", "Sprint Race", "Feature Qualifying" and "Feature Race": ✅ in, ⏳ pending or ➖ not held. With the results module off the line reads "🏁 Round start" instead, with the one step, Start, which closes the round as final when its time passes.

A module that is switched off shows no line, nor does a step the league switched off. A round of a cancelled division that was raced before the cancellation keeps its lines: the clean-ups the cancellation carried out read ✅ done, those it removed without carrying out read ⏭️ passed over, and none reads as having no timer. A step with **no timer** will not happen by itself, and the reply ends by saying what to do: "Run `/test-mode advance` to run it." under test mode, and otherwise "Run `/round rearm` for that round, or ask a league admin for `/season rearm` to arm every round again." A result submission that was never armed because the results module is on and the weather module off under test mode reads as run by `/test-mode advance`, not as lost. A long reply comes in several messages, none parting a round from its steps.

#### `/season abort` — Abandon a season before its signup window opens
*Access: League admin*

No parameters. Where it is refused, it is refused at once. Otherwise it asks first, in a message only you can see, naming the season and ending **This cannot be undone.**, with **⛔ Abort the season** and **Keep it**, lapsing after two minutes with nothing changed; only you can press either. **⛔ Abort the season** turns the question into "✅ Confirmed. The outcome follows." and the abort is judged again and carried out; **Keep it** turns it into "↩️ Kept. Nothing was done from this confirmation." and the log channel records the cancel.

Abandons a season in configuration or waiting for its signup window — before the window first opens — as if it had never been. From the window's first opening the season is ended with `/season cancel` instead, and `/season abort` is refused, saying so; with no season at all it is refused too ("❌ There is no season to abort."). It is acknowledged at once ("⏳ Aborting the season being set up. …"), naming its first job, and carried out on the change queue; the reply is updated when it is done. The forecasts posted under test mode are cleared first. Then, in one save, its drivers return to Not Signed Up, real drivers who never raced are deleted, test mode is switched off with its fake drivers kept, and the season is **deleted** with every record of it, its signups included, taking no season number. After the save each driver returned has their signup channel closed or their driver role taken back, each a job of its own. A saved test-mode state is kept. Asking again while an abort is in hand is refused, naming the job. A driver with no signup channel left is passed over and named as such. If a job fails, the queue stops: put right what stopped it (a channel, a permission) and press Retry. Once a league admin discards a job the reply says what was not done: the forecasts posted under test mode to delete by hand, a signup channel or the driver role to remove by hand, or, for the save, that nothing was aborted and the command may be run again. Use it to back out of a test-mode rehearsal or a signup setting that turned out wrong. A season whose window has opened, or that is being raced, is cancelled with `/season cancel` instead.

#### `/season cancel` — Cancel a season from its signup window on
*Access: League admin · Signups, placements and ongoing*

> ⚠️ **Irreversible.** A season cancelled once raced cannot be reopened, and every command that would change one is refused from then on. A season cancelled before it is raced is deleted.

No parameters. Where it is refused, it is refused at once. Otherwise it asks first, in a message only you can see, naming the season and ending **This cannot be undone.**, with **🗑️ Cancel the season** and **Keep it**, lapsing after two minutes with nothing changed; only you can press either. **🗑️ Cancel the season** turns the question into "✅ Confirmed. The outcome follows." and the cancellation is judged again and carried out; **Keep it** turns it into "↩️ Kept. Nothing was done from this confirmation." and the log channel records the cancel.

**A season cancelled in signups or placements, before it is raced, ends as an abort ends one.** It is acknowledged at once ("⏳ Cancelling the season being set up. …"), naming its first job, and carried out on the change queue; the reply is updated when it is done. Any open signup window is closed first, and the forecasts posted under test mode are cleared. Then, in one save, its drivers return to Not Signed Up, real drivers who never raced are deleted, test mode is switched off with its fake drivers kept, and the season is **deleted** with every record of it, its signups included, taking no season number and leaving nothing in the archive. Nothing is posted to its divisions' channels. Each signup in progress is cancelled with its wizard, and its channel is deleted 24 hours on. The reply reads "✅ The season has been cancelled. Nothing of it remains, and a new season may be set up with `/season setup`." and the log line reads `/season cancel | Success`. A saved test-mode state is kept, and where test mode was on the reply ends with the notice to reload Discord. Asking again while a cancellation or an abort of the season is in hand is refused, naming the job. Once a league admin discards the save the reply says nothing was cancelled and the command may be run again. A season in configuration or waiting is refused ("available only once the season's signup window has opened"): abandon it with `/season abort`. A cancel asked in placements and run after the placements were confirmed is refused when its turn comes, and asked for again.

**A season being raced** is cancelled as follows. It is acknowledged at once ("⏳ Cancelling season 3. …"), naming its first job, and carried out on the change queue; the reply is updated when it is done. **The cancellation is recorded before it is announced.** The season's timed work is removed first. Then one save closes each open submission channel that has accepted nothing, discards the placements not yet confirmed, closes as final every round whose results are in but whose reports or appeals were still open, and cancels every division not already cancelled and with each one every round of it **whose results have not been entered**. A closed submission channel is then deleted. It is refused while a submission channel of any round has accepted results, naming the round, and is refused again if a session is accepted in the moment between your asking and the save, nothing being written, and the rounds' timed work armed again as it stood. A round that has been raced and scored keeps its results — cancelling a season never discards a result. A round whose results are in but whose reports or appeals were still open is **closed as final**, since the verdict commands are refused from then on and it would otherwise wait for ever; its drivers count as having raced it, and their profiles are kept.

Each division not already cancelled is then told — see **Who is told about a cancellation** below — and the season's roles are revoked, after the notices, which mention the division role, an open signup window is closed, and the forecasts posted under test mode are cleared. Each notice, call taken down, forecast, mystery round's notice or invalidation notice deleted, repost of the latest standings and attendance sheet, calendar, role and submission channel is a job of its own.

A second save then writes the end: every driver gets a history entry for each division they took part in, **marked as cancelled** so a season that was called off can be told apart from one that ran to its end; every driver returns to Not Signed Up, real drivers who never raced are deleted (their signups kept) and test mode is switched off, the fake drivers being kept; and the season is archived as `CANCELLED`, last. Each driver returned has their signup channel closed or their driver role taken back afterwards. A saved test-mode state is kept: a season cancelled is one abandoned.

**A season cancelled once raced is archived, not deleted.** Its divisions, rounds, results and standings stay in the database and are kept for the statistics module to come; no command reads them yet. They become immutable and stop counting as the server's live season.

Asking again while a cancellation, a completion or an abort of the season is in hand is refused, naming the job. A driver with no signup channel left is passed over and named as such. If a job fails, the queue stops: put right what stopped it (set a channel again, restore a permission) and press Retry. Once a league admin discards a job, the reply and the log line say what was left: a notice, call, repost or calendar not sent, and a forecast or call not deleted, is listed under **Not notified**, and an old standings, sheet or calendar post not deleted is listed to delete by hand, and a role, the window, a signup channel or the forecasts posted under test mode are listed with what to do by hand. The first save cannot be discarded: the timed work is not removed until the cancellation can go through, so a failure to remove it leaves it as it was, and once it is removed only Retry moves the queue on, since without the save the season's rounds would be left with none. If the last save is discarded, the divisions and rounds are cancelled but the season is not: run `/season cancel` again, or, if the season has since moved to pending completion, complete it with `/season complete`. Nobody is told twice.

Available from the season's signup window on: in signups, in placements and while it is **ongoing**. A season pending completion is completed instead,
and one still in configuration or waiting for its signup window is abandoned with `/season abort`. A season being raced is also
refused while a round's results are being amended, naming the round and its amend channel: the
history it writes would carry corrections nobody has approved yet. Finish or cancel the amendment
first.

#### `/season complete` — Mark the active season as complete
*Access: League admin*

No parameters. Triggers the season-end flow manually. The bot refuses while any division of the
season is neither finished nor cancelled, and lists the rounds still to be finalised. It also
refuses while a round's results are being amended, naming the round and its amend channel: the
final classification would carry corrections nobody has approved yet. Finish or cancel the
amendment first. It is acknowledged at once ("⏳ Completing season 3. …"), naming its first job, and carried out on the change queue; asking again while a completion, a cancellation or an abort of the season is in hand is refused, naming the job.

> **Pending completion.** Once every division is finished or cancelled, the season moves by itself to *pending completion*. From then there are four things left, and no others: **amending the results of a round already final**, **repairing a division's channels** — completing posts the final classification and the final attendance sheet to them, so one deleted has to be repointed, though a results or standings channel that is still there cannot be moved away from — **arming a finished round's next-day clean-ups again** with `/round rearm` or `/season rearm`, and **completing the season**. (The league's own setting for what the standings channels keep, `/results standings keep`, is no command upon the season and may still be changed; it puts every division's standings channel right at once.) Everything else that would act on the season is refused and says so: `/division calendar-sync`, `/team modify`, `/results standings sync`, `/results rounds sync`, `/results reserves toggle` and every `/results amend` command. No module can be disabled either. Nothing is being raced by then, so a grid, a lineup and a calendar no longer describe anything anyone will drive under. A season with a signup window open, or mid-season placements still to confirm, moves there too: there is no round left to place anyone into, so the window is closed, every placement not yet confirmed is discarded, and every driver still unplaced, unconfirmed, awaiting approval or mid-correction returns to Not Signed Up as `/driver reject` would. This wind-down runs on the change queue: the window is closed first, then the turn-down and the move to pending completion are made in one save, then each driver turned down has their signup channel closed (told why first) or their driver role taken back, a job each; a job that fails stops the queue. If a league admin discards the window's close, the window stays open, those still filling in a signup are not returned by it, and the wind-down's line in the log channel reads `Incomplete`, saying the window could not be closed and how to close it. Once every
division is done it ends the season, in this order, each step a job on the queue: each division's final classification and final attendance sheet are posted (a cancelled division has none); the division and team
roles and the driver role are revoked, one job for each driver; an open signup window is closed; forecasts posted under test mode are cleared; then, **in one save**, a history entry is written for every division each driver took part in, whether or not they still sit in it — a driver moved, released or sacked mid-season keeps an entry for every division they held a confirmed seat in; every driver who was Unassigned, placed,
signing up or in review returns to **Not Signed Up**, so they can sign up for the next season; every
real driver who never raced is then deleted, with their placements, their history and any portrait the bot
fetched for them, though their signups stay with the season; test mode is switched off, keeping the fake drivers it created, left at Not Signed Up with
their history; and the season is archived as `COMPLETED`, last. Afterwards each driver returned has their signup channel closed or their driver role taken back, and the saved test-mode state is deleted. Former drivers are kept.

**A picture drawn with notices is named in the reply.** Where a final classification or a final attendance sheet was drawn, but not exactly as your templates and artwork asked, the reply ends with **⚠️ Image notices**: each picture, named as the log channel's message names it (its season, its division and which classification or sheet), a *see them in the log* link to the log message holding its notices, and each notice beneath, as the approval's reply lists them. A picture retried as text keeps the notices of the try that failed.

**A job that fails stops the queue, and nothing is skipped silently.** A final classification or sheet that will not post, a role Discord will not take back, a window that will not close: each stops the queue until you set what was at fault right and press Retry, or a league admin discards it. The completion's reply and its log line (`Incomplete` instead of `Success`) then name what was left, and what to do by hand: no command posts a final classification again, so one discarded is a message to post yourself, and any part of it already posted is named with its channel and message. If the save is discarded, nothing of the season's record is written, the season is still pending completion, and the reply says to run `/season complete` again; its final classifications will be posted again. Asking to amend a round's results while the completion is in hand is refused, naming the job. A signup window's close that a league admin discards returns nobody: the window stays open, every driver mid-signup is still signing up, and the reply names the window for you to close with `/signup close`. A driver with no signup channel left is passed over and named as such, beneath a log line that still reads `Success`: only a discard makes it `Incomplete`.

A **round** moves through six states, and the middle ones are named for what the round is waiting
on: **not run** before its time comes, **awaiting results** once it has, **awaiting report
verdicts** once the results are posted, **awaiting appeal verdicts** once those verdicts are, then
**final**. **Cancelled** is the other ending, for a round called off or a round whose every session was entered as not held. A round is finished when it is final or cancelled —
nothing earlier counts, because until the appeals are judged the results can still change. A
**division** is finished once every one of its rounds is.

If your league does not run the results module, a round becomes final when its time passes: there
are no results to wait for, so nothing holds the season open.

> **Note:** Season completion is not automatic. A league admin must run this command once every
> round in every division has been finalised. Nothing else marks a season complete.

#### `/round amend` — Amend a round in the active season
*Access: League manager*

At least one optional field must be provided. Amending `scheduled_at` automatically re-sorts and renumbers all rounds in the division.

> **Before placements** (in configuration, waiting or signups) `/round amend` is refused: it can only be used once the season is in placements.
>
> **While the season is in placements**, `/round amend` changes a round of the season being set up, with no confirmation: such a round has no forecasts, check-in or timed work to weigh. It is a change on the queue like the other setup commands (see [Season Setup Workflow](#season-setup-workflow)). A moment another round of the division already holds is refused — two rounds of one division cannot share a start time — and the reply names the round by its number after the division is renumbered. A mystery round loses its track whatever is amended, and a track given to one is refused. What follows describes a round of the season being raced.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division_name` | String | ✅ | Name of the division containing the round |
| `round_number` | Integer | ✅ | The round number to amend |
| `track` | String | — | New track — track ID or circuit name, use the autocomplete dropdown (e.g. `4` or `Bahrain International Circuit`). What the dropdown displays (`04 – Bahrain International Circuit`) is accepted too, and names are matched regardless of case. Refused while a forecast drawn for the current circuit still stands, or once the round has started. |
| `scheduled_at` | String | — | New race datetime in ISO format `YYYY-MM-DDTHH:MM:SS` (UTC); a time given with a zone is converted to UTC. Amending re-triggers the scheduler and renumbers rounds. Refused if the moment has already passed, or if another round of the division holds it; a cancelled round holds none. |
| `format` | String | — | New format: `NORMAL`, `SPRINT`, `MYSTERY`, or `ENDURANCE`. Refused while the second forecast, drawn for the current sessions, still stands, or once the round has started. |

**An amendment is one change.** Whatever combination of the three fields you give, the round is judged and amended once. If any rule refuses any part of it, none of it happens and the round is left exactly as it was — so amending a circuit and a date together is a single decision, and a circuit that could not be changed on its own often can be when the round moves with it.

**Giving the values a round already holds changes nothing.** You are told nothing was changed, no confirmation is offered, and the log channel records that nothing changed. A round that cannot be amended at all — cancelled, or with its results entered — is refused as such, whatever you gave. So is every amendment of any round of a division, of its track or format as much as of its time, while a cancellation of that division or of any of its rounds is waiting, being carried out or stopped on the change queue, chiefly because an amended time renumbers the rounds under it, or while its season's completion, cancellation or abort is: the refusal names the job.

**The amendment is acknowledged at once**, naming its first job, and it is carried out on the change queue: the round's scheduled work is removed, the round saved and the division renumbered together, its work armed again, then the check-in call, the withdrawn forecasts, the notice and any forecast or mystery round notice due at once, and last the division's calendar, each a job of its own. The reply is updated with the round list when it is done. Whatever fell due while it stood stopped on the queue is caught up when it goes through, whatever became of its save: a forecast is drawn, a mystery round's notice posted, a check-in call posted, a check-in deadline run and the clean-up a day after the round done, as a restart catches them up, and a round still Not run whose time has passed has its result submission opened at once, as a restart opens one late — except under test mode, where `/test-mode advance` opens it. A check-in call whose deadline passed meanwhile is not posted, though: the log channel says so, and any answers left for the round are cleared, so it counts nothing against anyone. A check-in call whose channel is not set stops the queue, the notice naming the command that sets it. It is judged again when it comes to run, so one that waited behind a stopped queue and can no longer be made is refused in the same words. If a league admin discards a job, the reply names what was not done and what puts it right. The job that arms the round's work again cannot be discarded: without it the round would never run, so Discard on it is refused, and the only way on is to put right what stopped it and press Retry.

**The division's calendar is posted again, last.** Once the round is saved, the calendar is posted anew showing the change, renumbered rounds included, and the old one is deleted; a division whose calendar was never posted gets none, and an amendment refused, or whose save was discarded, posts none. A calendar Discord refuses stops the queue until it is retried, as text, or discarded, the round's work already armed. A picture that cannot be drawn is posted as text, and the log channel says what puts it right. A calendar post, or the deletion of the old calendar, that a league admin discards is named in your reply: run `/division calendar-sync` while the season is still being raced, or delete the old calendar by hand. Every picture the amendment drew with notices, the calendar, a check-in call or a forecast, is listed at the end of your reply under **⚠️ Image notices**, each with a *see them in the log* link.

**The confirmation closes where it stands.** **✏️ Amend round 3** (**✏️ Amend the round** where the round has no number yet) turns it into "✅ Confirmed. The outcome follows.", with the acknowledgement and the reply as above; **Keep it** into "↩️ Kept. Nothing was done from this confirmation."; and two minutes unanswered into "⏱️ This confirmation lapsed. Nothing was done from it. Run `/round amend` again if it is still needed." — no buttons left, and no separate message. A press on someone else's confirmation is refused as ever.

**It tells you what it will cost before it does it.** The confirmation names the forecasts drawn for the round that will be withdrawn, promising the redraw only while weather is on, or says the ones already posted will stand, and says nothing about forecasts where none is drawn, and, where the check-in call's moment has already passed under the new moment, what happens to the call: that it will be posted at once where none has gone out, or that the call already posted will be posted again at once, carrying what changed and keeping every answer. The rules are checked again when you press **✏️ Amend round 3**, so an amendment that was fine when offered but is not any more is abandoned rather than applied.

**A round made `MYSTERY` loses its circuit.** Changing a round's format to `MYSTERY` clears its track, and the confirmation says so. It is refused while the round's first forecast stands, as a change of circuit is, unless its moment moves far enough to withdraw that forecast; and naming a track with the `MYSTERY` format is refused, as `/round add` refuses one.

**A mystery round's notice is no forecast.** Changing a mystery round to another format, with a circuit given in the same amendment, is allowed whether or not its notice has been posted: the notice comes down as a job of the amendment, whatever weather's switch, no invalidation notice is posted (save where one from an earlier amendment still stands), and the round's forecasts follow at your timings, at once for any whose moment has passed. Moving a mystery round's date keeps a posted notice as it stands. A mystery round whose notice has not been posted, moved or made a mystery round inside Phase 1's lead time, gets it at once, while its race is ahead and weather is on. A notice Discord refuses to delete stops the queue until it is retried or discarded.

**What survives an amendment.** The round's check-in and its result submission are re-armed along with its forecasts; only the work a switched-off module owns is left unarmed. A check-in call that has already gone out is posted again carrying what changed, with every answer already given kept — drivers who have replied do not have to reply twice, and anyone who has joined the division since is asked afresh. The old call is taken down and the new one posted, each a job of its own: where the new call cannot be posted, the answers are kept and the log channel says how to post it by hand. A call whose take-down a league admin discarded stays standing until the new one has landed, and keeps standing, with its answers, where the new one cannot be posted. A round moved so that its call's moment has already passed (and its deadline has not) has its call posted at once where none has gone out, the confirmation saying so.

**A round moved ahead after it started takes its lineup again.** Where its results are not all in, the seats held at the new start count for it, replacing those of the first: a driver seated in between can be entered in its results, and one who lost their seat in between cannot. A driver entered in a session already accepted keeps their place under the team they held then, whatever has become of them since, and so does a driver of a session a restart has cleared since. Until the new start the first lineup stands, and a round whose results are all in before it keeps that lineup. Nothing is posted and the submission channel stays as it is. The job that saves the new lineup cannot be discarded. A bot stopped at the new start takes the lineup when it starts again. Under test mode with weather off, the lineup is taken only when the bot restarts.

> **A move too close to the race for the last notice is refused.** Where a move puts the call's moment in the past, it is refused when the new last-notice moment has also passed, or when the round's last notice has already been posted: drivers cannot be expected to answer a call so late. The reply says why. Where the new last-notice moment has passed, move the round further out, or shorten the last notice; where the last notice has already been posted, only moving the round far enough out that its call is still to come will do. A round with no last notice (set to 0 hours) is judged on its call and deadline alone, and a move that puts the call ahead again is allowed even after the last notice. Changing only the circuit or format, leaving the round's moment, is never refused for the last notice.

> **Past the check-in deadline, the check-in is settled.** A round whose deadline has gone by cannot be amended where it stands, its circuit or format included: the amendment is refused, and the answers and the reserves placed on them are left as they are. Moving such a round far enough out is allowed, and puts its check-in back in play.

> **A round cannot be moved into the past**, whatever modules you run. A round's result submission opens at the round's own moment, and one armed in the past would be opened late, at once, and not at the round's moment. Give it a moment still to come. Moving a round *forward*, far enough out that its check-in is not refused (see above), is untouched, and is how you correct a circuit or a format late.

> **A round cannot be moved inside its own check-in deadline.** With the default two-hour deadline, moving a round to less than two hours away is refused outright — the check-in would open and close in the same instant, and the round would read afterwards as perfect attendance for a division nobody asked. Move it further out, or shorten the deadline first.

#### `/round cancel` — Cancel a round in the active season
*Access: League admin · Ongoing only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division_name` | String | ✅ | Name of the division containing this round |
| `round_number` | Integer | ✅ | The round number to cancel |

Where it is refused, it is refused at once. Otherwise it asks first, in a message only you can see, naming the round and ending **This cannot be undone.**, with **🗑️ Cancel round 3** and **Keep it**, lapsing after two minutes with nothing changed; only you can press either. **🗑️ Cancel round 3** turns the question into "✅ Confirmed. The outcome follows." and the cancellation is judged again and carried out; **Keep it** turns it into "↩️ Kept. Nothing was done from this confirmation." and the log channel records the cancel. A cancel and a lapse each name the round and its division there: *"Run `/round cancel` for round 3 of Pro again if it is still needed."*

Once confirmed, it is acknowledged at once, naming its first job, and carried out on the change queue: the round's scheduled jobs are removed, three apart (the round's first forecast or a mystery round's notice, its check-in call and its own time, which are kept to carry the notices of its cancellation), its status set to `CANCELLED` and the division told, the reply updated when it is done — see **Who is told about a cancellation** below. While a `/round amend` of a round of the same division is waiting, running or stopped on the queue, the cancellation is refused, naming the job. Asking again while the round's cancellation, or its division's, is waiting, running or stopped on the queue is refused, naming the job, as is asking while its season's completion, cancellation or abort is. A round whose results are entered, or whose submission channel accepts a session, while its cancellation waits is refused when it comes to run, as it would have been when you asked, and the round's timed work, removed for the cancellation, is armed again as it stood, its results submission run at once if its moment has passed; the reply says so, and a result pasted after the cancellation's save is turned away, saying the round has been cancelled. A round whose submission channel stands open with nothing accepted is cancelled, and the channel is closed and deleted as a job of its own. The job that removes the round's scheduled jobs removes none of them if it fails, and a league admin who discards it cancels nothing: run the command again. The save that records the round cancelled cannot be discarded, since by then the scheduled jobs are gone and the round would never run: put right what stopped it and press Retry. `/division cancel` is the same for the division's rounds.

> **Who is told about a cancellation.** The bot posts no announcement of its own: telling your drivers a race is off is yours to do. What it does is stop each module carrying on as though the race were still on, each in its own channel and only where that module is turned on:
>
> - **Attendance** posts a notice in the division's check-in channel that the round is off and there is nothing to answer, mentioning nobody. It goes out at the moment the round's check-in call would have been posted, in place of the call; where the call already stands, it is taken down, with its reminder and its reserve-distribution message, and the notice is posted at once. The answers drivers gave are kept, and the log channel lists them beneath the cancellation's own entry — who accepted, was unsure, declined or never answered, and, if the reserves had been placed already, who went to which team and who was on standby. A call the bot is not allowed to delete stops the queue until it is retried; once a league admin discards it, your reply names it for you to remove by hand, and its buttons refuse every answer meanwhile. A division's or a season's cancellation is different: its notice goes out at once and mentions the division role, the one notification a cancellation carries. It also takes down every call still standing in the division, with its reminder and its reserve-distribution message, that of a round already raced or ended as not held included, without waiting for the day after; those rounds' answers are kept and are not listed in the log channel. A call left standing because a league admin discarded its take-down when its own round was cancelled is not taken down again, and stays for you to remove by hand.
> - **Weather** posts a silent note in the forecast channel that no forecast is coming, at the moment the round's first forecast (or a mystery round's notice) would have been posted. Where a forecast, a mystery round's notice or an invalidation notice already stands, each is deleted and the note posted at once. A deletion Discord refuses stops the queue until it is retried; once discarded, your reply names it, a mystery round's notice or an invalidation notice as such, for you to delete by hand. A division's or a season's cancellation posts its note at once, then deletes every forecast, mystery round's notice and invalidation notice still standing in the division, those of rounds already raced or ended as not held included, without waiting for the day after.
> - **Results** posts a silent note in the results channel that no results are coming, and a silent note in the standings channel that the standings do not change for the round, at the round's own time, where the round's start has not yet come; where it has, both go out at once. A division's or a season's cancellation posts the results note at once, and no standings note.
>
> No notice of a round mentions anyone: telling your drivers is yours to do. A note whose moment has come while its module is off, or its division cancelled, or its season completed, is never posted. One whose moment came while the bot was down is posted when the bot is back as that post would have been: the check-in notice while the check-in deadline is ahead, the forecast note while the race is ahead, and the results and standings notes at once; under test mode the check-in and results notices are left to `/test-mode advance`. A later note, one posted at its moment and not at the cancellation, that finds no channel set or that a league admin discards is named in the log channel alone, there being no reply to carry it, with the command that sets the channel where none is set. A note posted at the cancellation is named in your reply and the log channel.
>
> A silent note sits in the channel for anyone reading it but pings and pushes nobody. A league with none of the three turned on is sent nothing.
>
> **The latest standings and attendance sheet are posted again as well**, in each division told, so that a called-off round no longer reads as one yet to be run: the attendance sheet after the check-in notice, the standings after the results note, and then the calendar; a notice or note that waits for its moment, as a round called off ahead of it has, does not hold the reposts back, which go out at once. Each is posted anew and the old message deleted once it stands, drawn as a picture with every cancelled round's heading veiled where pictures are on, and as text where pictures are off. The standings are drawn for the latest round that has been raced, and only where that round's own standings were posted; the sheet for the latest round whose attendance is scored, which its penalty approval does. A division with no round raced has its opening classification posted again instead, and one with no round scored its opening sheet, each listing the drivers seated when it is posted again. Under **Only the latest**, an opening classification that a round's standings have replaced is not brought back. A division with no standings or attendance sheet standing, or whose results or attendance module is off, has nothing posted for it. A division with no attendance channel set stops the queue at the sheet, naming the command that sets one. `/division cancel` and `/season cancel` do the same for the division, or for every division still running, before the roles are taken back and the season is closed. A repost Discord refuses stops the queue until it is retried, and the retry posts text. One a league admin discards is listed with what puts it right: `/results standings sync` or `/attendance sync` while the season is being raced, re-running the round's amendment while it is pending completion, and, for a season's cancellation, that the earlier post stands. A discarded opening classification or opening sheet says that the earlier post stands whatever the season's stage, and names no command, none posting it again. A text repost during a season's cancellation says the same: no command posts the picture again, and the text stands. A repost that stopped part-way and left part of itself standing is listed with its channel and messages, to delete by hand, where a discard leaves it. An old message Discord will not delete is listed too, to delete by hand. Their image notices are listed in your reply under **⚠️ Image notices** with the calendar's.
>
> **The calendar is reposted either way**, with the cancelled round struck through in the text calendar, or covered by its cancellation overlay in the picture. The same applies to `/division cancel` and `/season cancel`, and a division already cancelled is not told twice. A channel not set is listed in your reply and the log channel, with the command that sets it. A calendar that had to fall back to text is named in the log channel alone, by its own line, which says what puts it right: fix the calendar template, then run `/division calendar-sync` while the season is still being raced, or, where the fault is in the bot or Inkscape is not installed, that the fault is in the bot and its detail is in the host's log, or that the host must install Inkscape, and then the same command. Where it is a season's cancellation that posted it as text, the line says nothing puts it right: no command posts the picture again once the season is cancelled, and the text calendar stands. A notice, a call or a calendar Discord refuses, or whose channel has been deleted, stops the queue until it is retried (set the channel again, then press Retry), and so does the results submission channel of a round cancelled with it open, where Discord will not delete it; once a league admin discards any of them, it is listed too, a submission channel with the channel for you to delete by hand. The cancellation itself stands either way. The season's cancellation is the same: its notices, calls, calendars and submission channels stop the queue just as a round's do. A calendar drawn with notices is named in the reply as `/division calendar-sync` names it: **⚠️ Image notices**, the calendar, a *see them in the log* link and each notice. A calendar repost a league admin discards is listed with what puts it right: `/division calendar-sync` while the season is still being raced; once the season is cancelled no command posts it again, and the earlier calendar stands, for you to delete by hand if it should not. A season cancel whose last save is discarded as well leaves the season not cancelled, and its reply and the log channel list what was discarded along the way, the log channel's line also listing the check-ins of the rounds called off.

> **A round whose every session was entered as `CANCELLED` ends cancelled too.** When the last session is in, on the first submission or on a resubmission, the round is recorded cancelled in one step that cannot be discarded, since a round that never ended would hold its division open and stop the season being completed; `/season complete` is no longer refused on its account. It is announced as a round called off is, in the same words: the notice in the check-in channel (mentioning nobody) and the silent notes in the forecast, results and standings channels, each only where that module is on, and the calendar reposted with the round struck through, only where one was posted, and the latest standings and attendance sheet posted again as a cancellation does. While attendance is on and the round's call was posted, the log channel lists the answers beneath the round's `ROUND_CANCELLED` entry, as `/round cancel` does. Unlike `/round cancel`, nothing is taken down then: the check-in call and the forecasts come down a day after the round's scheduled start, as any round's do, or with the division or the season where that is cancelled first. There is no command to reply to, so a notice, the record or a calendar a league admin discards is named in the log channel alone, with what puts it right. `/round cancel` refuses such a round: as having accepted a session before it has ended, as already cancelled after.

#### `/round rearm` — Arm a round's, or a division's, timed work again
*Access: League manager · Ongoing or pending completion*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division_name` | String | ✅ | Name of the division containing the round |
| `round_number` | Integer | | The round to arm again; leave it blank for every round of the division |

Puts back the timers a round has lost: after a restore from a backup, a fault, or a job a league admin discarded, its forecasts, check-in call, reserve placement, results submission and clean-ups simply never happen. It is acknowledged at once ("⏳ Arming round 3 in **Pro** again …", or "Arming the rounds of **Pro** again"), carried out on the change queue, and what each round owes is judged when it comes to run, by one rule: a round still to be run, or awaiting its results, owes all its timed work; a round already raced, awaiting verdicts or final, or called off with every session entered as not held, owes its next-day clean-ups alone, and no more; any other round owes nothing. A module that is off arms nothing. The round's standing timers are taken down first, so a round whose number has changed since they were set is not armed twice, and whatever fell due meanwhile is caught up as an amended round's is: a forecast drawn, a mystery round's notice posted, a check-in call posted, a check-in deadline run, the clean-ups run, and, outside test mode, a results submission whose moment has passed opened at once. Under test mode it posts a late check-in call too, and leaves a test season's results submissions to `/test-mode advance`. Nothing already done is done again.

A single round is answered "✅ The timed work of round 3 in **Pro** is armed again.", or "✅ The next-day clean-ups of round 3 in **Pro** are armed again." for a round that owes only those, or "✅ Round 3 in **Pro** had no timed work left to arm. Nothing was changed." The log channel records it as `<you> | /round rearm | Success`, or `Nothing changed`. A division is answered once, naming the rounds being armed and the rounds with nothing left, and the log channel is told the same and then once for each round as it is armed.

It is refused, naming the job, while the season's completion, cancellation or abort is in hand; for a season that is neither ongoing nor pending completion, or that is archived; and for a division or a round not found, each recorded in the log channel. The season may move on while a request waits: it is refused again when it comes to run, nothing being armed, and a round of a division's request whose season has ended by then is dropped, the log channel told.

A stopped re-arming offers Discard as well as Retry. A Discard leaves the round's timed work as it stands, perhaps with none, and your reply and the log channel say so: run `/round rearm` for it again once the fault is cleared.

#### `/season rearm` — Arm every round's timed work again
*Access: League admin · Ongoing or pending completion*

Takes no parameter. The same as `/round rearm` for every round of every division of the season at once, on the same terms, and answered once with the rounds being armed and those with nothing left, each round then logged as it is armed. It is a league admin's because it sweeps the whole season; a division, or one round, is a league manager's `/round rearm`. A season's end in hand, a season neither ongoing nor pending completion and an archived season refuse it, as they do `/round rearm`.

#### `/division cancel` — Cancel a division in the active season
*Access: League admin · Ongoing only*

Available only while the season is ongoing. Cancelling the last division still running leaves the season pending completion. A division that has finished is refused, when you ask and again when the cancellation comes to run, should the division finish while it waits.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Name of the division to cancel |

Where it is refused, it is refused at once. Otherwise it asks first, in a message only you can see, naming the division and ending **This cannot be undone.**, with **🗑️ Cancel the division** and **Keep it**, lapsing after two minutes with nothing changed; only you can press either. **🗑️ Cancel the division** turns the question into "✅ Confirmed. The outcome follows." and the cancellation is judged again and carried out; **Keep it** turns it into "↩️ Kept. Nothing was done from this confirmation." and the log channel records the cancel. A cancel and a lapse each name the division there: *"Run `/division cancel` for Pro again if it is still needed."*

Once confirmed, it is acknowledged at once, naming its first job, and carried out on the change queue. Unschedules every round of the division, cancels each one whose results have not been entered, one whose submission channel stands open with nothing accepted included (the channel is deleted), marks the division
`CANCELLED`, and tells the division at once, as set out under **Who is told about a cancellation** above. A round already raced and scored keeps its
results and its status. A cancelled division is excluded from tier validation, from the standings,
and from the gate on completing the season. It is refused while any round of the division has a submission channel that has accepted results, naming the round, and refused again, its timed work armed again as it stood, if a session is accepted between your asking and the save. Like `/round cancel`, it is refused while a `/round amend` of a round of the division is waiting, running or stopped on the queue, or while its season's completion, cancellation or abort is, naming the job.

#### `/division lineup-channel` — Set the lineup posting channel for a division
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where the division's lineup is posted. The bot needs View Channel, Send Messages and Embed Links there, and Attach Files where the lineup is drawn as a picture. A channel lacking any is refused |

#### `/division calendar-channel` — Set the calendar posting channel for a division
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where the division's calendar is posted. The bot needs View Channel and Send Messages there, and Attach Files where the calendar is drawn as a picture. A channel lacking any is refused |

> **Both are required at approval**, whatever modules you run. A division missing its lineup or calendar channel, or whose channel has since been deleted from the server or taken a permission the bot needs from it, is named in `/season placements-review` with the command that sets it, the Approve button is withheld, and pressing a button already offered is refused on the same reading. See [`/season placements-review`](#season-placements-review--review-the-seasons-configuration).

A division's other six channels are its modules', each set by that module's own command and described with it: [`/weather channel`](#weather-channel--set-the-weather-forecast-channel-for-a-division) for its forecasts; [`/results channel results`](#results-channel-results--set-the-results-posting-channel-for-a-division), [`/results channel standings`](#results-channel-standings--set-the-standings-posting-channel-for-a-division) and [`/results channel verdicts`](#results-channel-verdicts--set-the-verdicts-channel-for-a-division) for its results, standings and verdicts; and [`/attendance channel rsvp`](#attendance-channel-rsvp--set-the-rsvp-notice-channel-for-a-division) and [`/attendance channel attendance`](#attendance-channel-attendance--set-the-attendance-logging-channel-for-a-division) for its check-in calls and attendance sheet.

> A division's eight channels are one per kind of image output. The image module draws nothing where its source module posts nothing, so an output with no channel set produces no picture — see [Configuring the image module](docs/how-to/configuring-the-image-module.md).

> **Each of the eight channel commands says whether it set the channel or moved it.** The reply reads *set to* where the division had no channel for that purpose and *updated to* where it replaced one — worth noticing before the next post lands somewhere you did not expect. The previous channel is recorded in the audit either way.

> **Each of the eight is a setting on the change queue.** It answers at once that it is under way (*"⏳ Setting the lineup channel for **Pro** to #lineups. …"*) and updates that reply once it has run, and asking the same again while the first waits is refused. It is judged again when its turn comes, so the module switched off, the division deleted, the season ended, the channel given another job, a permission the bot needs taken away or the channel deleted while it waited refuses it then; a division renamed meanwhile still gets its channel. **It runs past a stopped job**, so a post that stopped the queue for want of its channel — a lineup, a calendar, a forecast, a results post, a check-in call or a sheet — is put right by setting the channel and pressing Retry.

#### `/division calendar-sync` — Repost a division's calendar
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |

The calendar is posted when the season is approved, and reposted by itself when a round is amended or cancelled and when the pictures' time zone, clock format or date format is changed while the calendar picture output is on, or that output is switched on or off (for every division still racing; see [`/images config`](#images-config--presentation)).

The command is acknowledged at once ("⏳ Posting the calendar of **Pro** again. …") and carried out on the change queue; the reply is updated when it is done. A calendar Discord refuses stops the queue until it is retried, as text, or discarded. A sync waiting on the queue is refused when its turn comes where the season is done, the division gone or its calendar channel unset meanwhile.

It reposts in whichever form your configuration calls for: the image where the images module and the `calendar` aspect are both on, the traditional text otherwise. It works either way, and is not gated on the images module.

**A long text calendar arrives as several messages.** One too long for a single Discord message is posted as several, in order, with nothing cut and no round's line divided. The calendar that replaces it takes down every one of them once the new one is up. Where Discord refuses one of the new messages, those already sent are taken down before it is tried again.

**A calendar drawn with notices says so in your reply.** Where the picture was drawn but not exactly as your template and artwork asked, the reply ends with **⚠️ Image notices**: the calendar, a *see them in the log* link to the log channel's message holding the notices, and each notice beneath. The log message is written before the reply, so the link works when you read it; where the log channel would not take it, the reply still lists the notices and carries no link. A calendar you retried as text keeps the notices of the try that failed.

> **Why it reposts rather than edits.** An attachment cannot be added to a message that already exists, so the bot posts the new calendar first and deletes the old one as a job after it, only once the new one is up. If generation fails, nothing is deleted and nothing is posted — you are told what is wrong and the previous calendar still stands.

> **Refused until the season's placements are confirmed.** A division's calendar is first posted at that confirmation, so while the season stands at Configuration, Waiting, Signups or Placements the command is refused, saying why and naming the stage. From confirmation on it runs, a mid-season signup window or its placements included.

> **Refused once every division is done.** A season pending completion has no round left to run, so its calendar describes nothing — and the calendar is no part of what completing the season posts.

---

### Test Mode Commands

Test mode drives the season's scheduled events on demand, without waiting for their real fire times. Useful for verifying a setup before a live season. See [Testing with test mode](docs/how-to/test-mode.md) for the workflow.

**`toggle`, `set-former-driver`, `purge` and the roster's `add`, `add-bulk`, `sign-up-bulk`, `remove` and `clear` are changes on the queue**, as [Slash Commands](#slash-commands) sets out, and so is each step `advance` asks for. Each of the eight answers at once that it is under way and updates that reply once it has run; each is recorded in the log channel and audited, the roster's included, save `purge`, which changes no configuration and is recorded by its log line alone; asking the same again while the first waits is refused; and each refusal is judged again when its turn comes. A fault in its save stops the queue until it is retried, or discarded by a league admin, when the reply says nothing was changed and to run the command again. `purge` stops the queue on a deletion Discord refuses, as [Slash Commands](#slash-commands) sets out. `/test-mode backup` stays off the queue.

#### `/test-mode toggle` — Enable or disable test mode
*Access: League admin*

No parameters. Flips test mode on/off; state persists across bot restarts. The acknowledgement names the way it goes (*"⏳ Turning test mode on. …"*), and a second press while the first waits is refused as a repeat rather than flipping it back. A save discarded leaves test mode as it was (*"Nothing was changed: test mode is still **off**. Run `/test-mode toggle` again."*).

**It changes the form of `/driver` and `/signup`.** Turning test mode on shows the [test-mode `/driver`](#driver-commands) and the [test-mode `/signup`](#test-mode-signup) in place of the member ones, and turning it off, or the season ending, shows the member ones again. If Discord refuses the change, test mode is still switched and the reply says the `/driver` and `/signup` commands could not be changed and will be put right when the bot next restarts. Where the change is made, the reply ends by telling you to reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just changed: a client loaded before the change still offers the old commands, and Discord answers them with `Unknown Integration` without the bot seeing them. A reload clears every reply only you can see, that one included. The same notice ends the reply to completing, aborting or cancelling a test season, which also changes them, and no other season's, and the reply to the owner's `!sync`, which syncs them again. A restart replies to no one, so the reply to `/test-mode backup restore`, which stages the restore until the bot is restarted, says to reload Discord once the bot is back, as [Testing with test mode](docs/how-to/test-mode.md) says.

**Test mode is chosen for a season, in its configuration.** The toggle is refused unless a season is in configuration — start one with `/season setup` first. Confirming the configuration with `/season config-review` fixes test mode for the rest of that season. A season in test mode opens its signup windows as any other does: confirming its configuration, with the signup module on, takes it to waiting, and `/signup open` opens the window. Only fake drivers sign up in it — a real member pressing Sign Up is refused.

**Test mode cannot be enabled while your league has real drivers.** A server is either running a real league or being tested, never both (the fake drivers a test season leaves behind are not a real league, and stand in nobody's way), and the command refuses — naming how many drivers stand in the way — if any driver profile is signed up, unassigned or assigned. Former drivers who have left do not count.

Enabling it creates the **Standard** and **Half Points** points configurations and attaches them to the current season, but only on a server that holds no points configuration of any name and none attached to the season. Where the server holds any, enabling creates, changes and attaches nothing — your own "Standard" keeps every value — and you attach your own with `/results config append`. Seeded, they are ordinary server configurations that `/results config` can view and edit like any other, and the audit trail records their creation, their points and their attachment as it does for `/results config`. Enabling is the only time it attaches them: detach both and the season is refused approval like any other until you attach one with `/results config append`. Disabling it **keeps every fake driver on the server**, hidden from every command, list and picture until test mode is enabled again, then asks the change queue to delete the forecasts posted while it was active, each deletion a job, and deletes the saved test-mode backup as a job of its own; the two configurations are kept, being configuration rather than scaffolding. A backup that cannot be deleted stops the queue with test mode already off; once a league admin discards it, the reply lists under **Not everything could be done** that it is deleted with the next toggle that switches test mode off.

#### `/test-mode advance` — Execute the next pending event
*Access: League admin · Requires test mode active*

No parameters. Immediately runs the next pending scheduled event, bypassing its fire time. The queue is read from the scheduler itself, so it holds only what was genuinely scheduled — with the weather module off, no weather phase and no mystery-round notice is ever advanced. Nor is a last notice set to 0 with `/attendance config rsvp-last-notice`.

Events are taken in scheduled-fire-time order, tie-broken by round then phase, and cover mystery-round notices, weather phases 1–3, result submission, the check-in call, its reminder and its deadline, and the two tidy-ups a day after each round: whichever of its forecasts, its mystery round notice or its invalidation notice still stands being deleted, and its check-in messages being taken down.

A weather step — a phase, a mystery round's notice or the deletion of whichever forecast, mystery round notice or invalidation notice still stands — is asked of the change queue, and the reply says so, naming the forecast, the mystery round notice or the invalidation notice a deletion is for; the forecast follows as soon as the queue reaches it. A round whose race has been run has its weather steps passed over: the command offers the next step instead, its reply first naming each step passed over ("⏭️ **Phase 1** for **Pro** — **Round 3** was not due: its race has been run."), every time it is run, or saying nothing else is due where only such steps are left, and [`/season status`](#season-status--summary-of-the-season-being-raced) marks them ⏭️, so rehearsing weather needs rounds dated in the future. A weather step that has already run is passed over too, though its timer remains, as a mystery round's notice and the clean-ups are, so the command offers the next step rather than saying it is not due. A round's check-in call, its last notice or its deadline, and the opening of a round's result submission, are asked of the queue the same way, and the reply says so: the call goes to the RSVP channel as the queue reaches it. With the results module off a round's start is armed all the same, and advance offers it, a round not yet run, in its turn: the reply says the round's start is on the queue and that the round closes as final as soon as the queue reaches it, and a start the queue drops is said not to have been due. A round called off keeps three events, and advance offers each in its turn while its notice is still owed: the check-in call (the check-in notice goes to the check-in channel), the first forecast or a mystery round's notice (the forecast note goes to the forecast channel) and the round's own time (the results and standings notes go to their channels). The reply names it ("📢 The **cancellation notice** for **Pro** — **Round 3** is on the change queue: it goes to the check-in channel as soon as the queue reaches it.", and likewise **cancellation note** and **cancellation notes**), and nothing of such a round is offered once its notice is given or its division cancelled. The round's own time is not offered while neither the division's results channel nor its standings channel is set; where one is set and both notes were discarded, it is offered again. Should the queue drop a step the command has just asked for, the reply says it was not due. A restart under test mode still posts no late check-in call and no late last notice; the advance posts the call and then the last notice in their turn. A check-in step the advance asks is judged by no clock: a round dated in the past has its call posted rather than given up and its last notice posted, and its deadline places the reserves on every answer held.

#### `/test-mode set-former-driver` — Override the former-driver flag
*Access: League admin · Requires test mode active*

Manually sets the former-driver flag on a driver profile. Only available when test mode is enabled. The acknowledgement names the driver and the value (*"⏳ Setting **`Alex`**'s former-driver flag to **yes**. …"*), and setting the value the flag already holds is saved and audited all the same. Once saved, the reply gives the flag's old and new value as yes or no. A save discarded leaves the flag as it was, and the reply says so.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | String | ✅ | The driver whose flag is being updated: a mention, a fake driver included, offered by name as you type. Text that names no driver, a bare ID among it, is refused, naming what was typed |
| `value` | Boolean | ✅ | The new value for the former-driver flag (`True` / `False`) |

> **The roster changes in any stage of the season, `sign-up-bulk` apart.** `/test-mode roster add`, `add-bulk`, `remove` and `clear` run whatever the season's stage, while test mode is on. A fake driver is created at Not Signed Up, with no seat: it signs up through [`/signup start`](#signup-start--start-a-fake-drivers-signup), or with others through [`sign-up-bulk`](#test-mode-roster-sign-up-bulk--create-sign-up-and-approve-a-list-at-once), and `/driver assign` (or `/driver assign-bulk` for many) seats it once approved, or, with the signup module off, straight from Not Signed Up.

#### `/test-mode roster add` — Add a fake driver
*Access: League admin · Requires test mode active*

Creates a synthetic driver profile at Not Signed Up — no seat, no signup, no nationality — so a signup, and then a division, can be run without real Discord accounts. Responds with a mention string to paste into result submissions. Its audit entry names the driver and its ID.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `driver_name` | String | ✅ | Display name for the fake driver. Held to the rules a division's name is: no role mention, `@everyone`, `@here`, mention of a member, emoji or formatting |

`roster add` and `add-bulk` take no nationality: a fake driver's flag is the nationality it holds, as any driver's, set by the approval of its signup or, with the signup module off, by [`/driver nationality`](#driver-nationality--set-or-clear-a-drivers-nationality), and none where it holds none. **The ID is never one that holds a signup.** The next ID above the highest still held is given unless a signup is kept under it, a fake driver having signed up under it and since gone, as on a database that held one before fake drivers were kept, and then the next that holds none: a new fake driver never shows an earlier one's nationality or answers. **Held to your templates.** `/driver assign` refuses a fake driver wherever it would refuse a real one: past the reserve slots your lineup template draws, the rows of your attendance sheet, or the rows of your driver standings — each only while that image output is on.

#### `/test-mode roster add-bulk` — Create a whole roster at once
*Access: League admin · Requires test mode active*

No parameters. Opens a box; paste the roster, header row and all, two columns, `ID,Driver name`, and every driver in it is created at Not Signed Up, with no seat. Each is seated afterwards with `/driver assign` or `/driver assign-bulk`, once its signup is approved, or at once with the signup module off.

**The IDs in the file are the IDs written**, unlike `roster add`, which allocates its own, with two exceptions. An ID that holds the signup of a deleted fake driver is refused. An ID that holds a fake driver is accepted where the driver is at Not Signed Up under the same name, and nothing is created for it: paste the roster again, whole, and the drivers kept from an earlier season or added already are left as they are, only the missing ones created. The generator's other scripts — results, check-ins — name drivers by those IDs, so importing the CSV keeps a generated results file lined up with the grid.

> **Nothing is created unless everything can be.** An ID below the test range, an ID that holds the signup of a deleted fake driver, two rows sharing an ID or a name, or a name held to the rules a division's name is refuses the whole import and names every fault at once. Fix the file and paste it again — nothing landed the first time. An ID a fake driver holds under another name is refused, *"Line N: the ID X is **Held Name** on this server, not **Line Name**."*, and so is a held driver that has signed up or been placed, *"Line N: **Name** has already signed up."* or *"Line N: **Name** is already placed."* (placed with the signup module off).

The reply counts the drivers created, and where the roster named some already on the server adds *"**K** were already on this server and are left as they are."*, the log line then recording `drivers already on the server: K`. A roster whose every driver is already there changes nothing, writes no audit entry and is answered *"ℹ️ Nothing changed: every driver of the roster is already on this server."*

> Discord caps the box at 4000 characters, which is roughly 130 drivers. A larger roster goes in two passes, the import adding to the fake drivers the season holds.

#### `/test-mode roster sign-up-bulk` — Create, sign up and approve a list at once
*Access: League admin · Requires test mode active, and signups open*

No parameters. Opens a box; paste the list, header row optional, three columns, `ID,Driver name,Nationality`, the nationality blank for none, which leaves one a kept driver already held. Every driver in it is created as `add-bulk` creates one, or, where the server already holds a fake driver of that ID and name at Not Signed Up, left as it stands, and signed up and approved with default answers, and left Unassigned with no seat: Steam, its name as its platform ID, every availability slot, Full-Time Driver, no preferred teams, teammate, lap times or notes. Seat them with `/driver assign-bulk`, or each with `/driver assign`, once signups close, as any approved driver. It is a quick way to build a season's grid, not a way round the signup: to see the wizard, walk a driver through [`/signup start`](#signup-start--start-a-fake-drivers-signup).

It makes no signup channel, wizard or review panel, grants no role and posts nothing. The reply is *"✅ Signed up and approved **N** fake driver(s). Close signups with `/signup close`, then seat each with `/driver assign`."*, one line goes in the log channel, and each created driver's addition, and each driver's signup start and approval, are audited, naming you. The drivers appear in `/signup unassigned list` and the placements review by their test names, and `/test-mode roster list` shows each Unassigned with its nationality, or a dash.

> **Signups must be open**, which is the season in Signups or in Ongoing with signups open, and the signup module enabled, configured and holding an availability slot. Otherwise it is refused, saying which, and writes nothing.

> **Nothing is created unless everything can be**, as with `add-bulk`: an ID below the test range, holding the signup of a deleted fake driver or held under another name, a held driver that has signed up or been placed, two rows sharing an ID or a name, a name that breaks a division's rules, an unknown nationality, a row of the wrong width and a nationality while `/images config nationality-toggle` is off refuse the whole list and name every fault at once. A save discarded after a fault creates no driver, and the reply says to run it again.

> Discord caps the box at 4000 characters. The generator writes the list as `sign_up.csv`, with `--record`.

#### `/test-mode roster remove` — Remove one fake driver
*Access: League admin · Requires test mode active*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | String | ✅ | The fake driver to remove: a mention, as `roster add` and `roster list` show it, offered by name as you type (fake drivers only, none while test mode is off). A bare ID is refused |

**Refused, changing nothing, when** the fake driver has ever signed up: any signup record of it is kept, approved or rejected, in any season and whatever the signup module's switch says, and it is never removed. That is the reply given first, whatever else holds of it. Otherwise, when its signup is in progress (finish it — approve or reject it — or cancel it first), or it is held for one of three reasons, of which the reply names the first that holds: it has raced, and a fake driver who has raced is never removed; it carries the former-driver flag, which counts as racing, and is never removed either; or it holds a confirmed seat in the live season, the only one of the three that the reply says to free by running [`/driver sack`](#driver-commands) first. With the signup module on, almost every seated fake driver has signed up, and so is never removed.

#### `/test-mode roster list` — List the fake drivers
*Access: League admin · Requires test mode active*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | — | Division name. Omit to list every fake driver |

Prints each fake driver with their mention, their state, the nationality it holds and each seat it holds in the live season, or none (a driver kept from an earlier season holds none), each seat as the team's shorthand, its full name and its division (`ALP = Alpha Racing (Pro)`) so the shorthand a results paste takes can be copied from it — the cheat sheet for result submission. A driver holding no nationality shows a dash. A roster too long for one Discord message is sent as several, each a complete table with the heading repeated.

#### `/test-mode roster clear` — Remove every fake driver from a division
*Access: League admin · Requires test mode active*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | ✅ | Division name |

Clears the fake drivers seated in the division. It is refused as a whole, naming them, where any is held as `roster remove` holds it: it has signed up, which is named first in a sentence of its own, or it has raced, carries the former-driver flag or holds a confirmed seat in the live season. After the signed-up sentence come one sentence each for the drivers who have raced, those who carry the flag and those in a confirmed seat, in that order, and only the last advises `/driver sack` first. Each driver is named once, under the first reason that holds.

> **Setting check-in answers.** The attendance module's own test tool, [`/attendance test rsvp`](#attendance-test-rsvp--bulk-set-rsvp-statuses), opens a form for setting the RSVP status of the test drivers in a division's open check-in. It is described with the attendance module's commands. It is a league admin's, as every command here is, and it is refused while test mode is off.

> Turning test mode **off** — by the toggle in configuration, or by the season ending, completed, cancelled or aborted — **keeps** every fake driver on the server, across all divisions: each is left at Not Signed Up, as a real driver is, with its history still linked to it, and a completed or cancelled season keeps its seats. A kept fake driver appears in no command, list or picture while test mode is off, and is there as before once it is on again. The seeded points configurations are **not** deleted either — they are ordinary configurations of the server, and `/results config remove` takes them away if you do not want them, once no running season holds them. Turning it **on** creates the Standard and Half Points configurations and attaches them to the current season only where the server holds no points configuration at all, and is refused outright while the server holds real drivers.

> While test mode is on, no real driver may sign up or be placed: the Sign Up button, `/driver assign` and `/driver assign-bulk` refuse them, and only a league admin's [`/signup start`](#signup-start--start-a-fake-drivers-signup) signs a fake driver up. Every `/driver` command acts on a fake driver as on a real one, named by mention (see [Driver Commands](#driver-commands)).

See [Testing with test mode](docs/how-to/test-mode.md) for how these fit together.

#### `/test-mode purge` — Delete the bot's old posts
*Access: League admin*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `channel` | Text channel | | The one channel to clear. Leave it empty for every channel the bot posts to or reads from, in any season, but the log channel |

Clears what earlier test runs left behind. It deletes the bot's **own** messages and never a member's, and it leaves every post the bot still relies on:

- every message the bot holds a record of, in any season, whether or not its module is on: the hub's panel, the lineups and calendars, the results, standings, verdicts and banners, the check-in calls and attendance posts, the forecasts, the signup button and its messages, the review panels and prompts, and the notices of a stopped queue;
- every message still carrying a button;
- whatever the bot posts after you confirm.

The command is given in the interaction channel and is refused while test mode is off. It answers "thinking…" while it reads the channels back, which can take a while, then shows you alone how many messages it would take from each channel, with **🗑️ Delete the old messages** and **Keep it**. Only you can press either. Where there is nothing to delete it says so and offers no buttons. The counts are as of the preview: the messages are chosen again when the purge runs, so one posted in between is taken and one posted after you confirm is not.

- **The log channel is left alone.** Naming it is refused.
- **Created channels need naming.** A purge naming no channel does not cover the signup wizard, results submission and amendment channels the bot created; name one to clear it.
- **A channel that cannot be cleared.** A channel you name that is gone, or where the bot lacks View Channel, Read Message History or Manage Messages, is refused, naming it. In a purge naming none, such a channel is passed over and named, and the rest are cleared.
- **It is a change on the queue**, one deletion for each message. A deletion Discord refuses stops the queue until it is retried or discarded; a message discarded is left standing and the outcome names it. A message already deleted by hand is left gone. Asking the same purge again while the first waits is refused; a purge of another channel queues behind it.
- **Recorded.** One line in the log channel, `<member> | /test-mode purge | Success`, with the count deleted in each channel, the channels passed over and the number that could not be deleted. A cancel and a lapse are each recorded once, and delete nothing. There is no audit entry.

#### `/test-mode backup` — Save the database and put it back

*Access: League admin*

Save the whole database and return to it later, so a state reached once while testing need not be built again. Four subcommands, none of which take a parameter.

| Command | What it does |
|---------|--------------|
| `/test-mode backup save` | Copies `bot.db` and `scheduler.db` to `bot.bkup.db` and `scheduler.bkup.db`, replacing whatever was there |
| `/test-mode backup lock` | Locks the saved backup so `save` refuses to overwrite it. Run it again to unlock |
| `/test-mode backup status` | Whether a backup exists, when it was taken, its size, whether it can still be read, and whether it is locked |
| `/test-mode backup restore` | Puts the saved backup back. Asks first, with **♻️ Restore** and **Keep it**; the first closes the panel reading "♻️ Staging the restore…", the second "↩️ Kept. Nothing was done from this confirmation." |

> **Test mode is required, not just recommended.** These copy and replace the whole database file — which holds the whole league — so they are refused outright unless the server is in test mode. Test mode itself will not switch on while a real driver sits in a live season, so a server that can run these has no real league to lose.

> **A restore needs a restart.** The bot holds both databases open while it runs, so nothing can be swapped underneath it. `/test-mode backup restore` checks the backup, keeps a copy of what is live as `bot.prerestore.db`, and stages the swap — which happens the next time the bot starts. Under a service that is automatic; from a terminal, stop it and run it again. A restored state brings back no change that was waiting and no open confirmation, and keeps the log lines the bot was keeping to deliver again, not those the saved state kept. **From the moment the restore is staged until the restart the bot takes nothing.** The reply says so: every slash command, button and form is refused with "⛔ A restore is waiting: the bot takes nothing until it is restarted.", each refusal recorded as one line in the log channel, and no timed work runs. What the bot is asked of itself meanwhile waits and is lost at the restart, and a message typed meanwhile, a results paste or a wizard answer, keeps its ⏳ and is not acted on, unless one is typed where an earlier one still waits its turn, which is turned away as at any other time. The owner-only `!sync` is not refused. Staging first waits for the job the bot has in hand, for a minute at most, the rest of its change waiting, and from the moment you confirm the restore every slash command, button and form is refused with "⛔ A restore is being prepared: try again in a minute.", recorded as one line in the log channel, until the restore is staged, when the refusal becomes the one above. If the job has not finished within the minute, nothing is restored, the reply says so and the bot carries on. If staging fails, nothing is restored and the bot carries on as before, unless a staged file cannot be removed, when the bot stays still and the reply tells you to restart it. A restart that finds only one of the two staged files, or one it cannot read, discards both, restores nothing, and says so in the log channel as the bot comes up. Pressing **♻️ Restore** turns the question into "♻️ Staging the restore…", the reply that says it is staged, refused or failed following as before; **Keep it** turns it into "↩️ Kept. Nothing was done from this confirmation.", and one left unanswered for two minutes into "⏱️ This confirmation lapsed. Nothing was done from it. Run `/test-mode backup restore` again if it is still needed.", each with no buttons left.

> **The saved backup does not outlive its test season.** It is deleted when you toggle test mode off, and when the season it was taken for is **completed** — a lock does not protect it, the lock being there to refuse a save rather than to keep a state past the run it belongs to. A season **cancelled or aborted** leaves the saved state alone, so that is the one to go back to. Restore before completing, or you will be starting again.

> **This is not disaster recovery.** The backups sit beside the live files on the same disk. They protect against a test run you want to undo, and against nothing that happens to the disk itself.

---

### Module Commands

Modules are the optional parts of the bot. Five modules are available: **weather**, **signup**, **results**, **attendance**, and **images**. All are disabled by default.

#### `/module enable` — Enable a bot module
*Access: League admin*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `module_name` | Choice | ✅ | Module to enable: `weather`, `signup`, `results`, `attendance`, or `images` |

The module name is the only parameter. A module that needs channels is configured by its own commands afterwards — the signup module by `/signup channel`, where it keeps no channel, alongside the league's base role and driver role, which `/bot base-role` and `/bot driver-role` set.

**Both commands are changes on the queue.** Each answers at once that it is under way (*"⏳ Turning the weather module on. …"*) and updates that reply once it has run. If the module cannot be switched on — the bot could not write its database — you get the standard failure reply ending *"The module is still off. Run `/module enable …` again once the fault is cleared."*, the module stays off, and the queue goes on. Every refusal, such as a module already enabled, is written to the log channel, and each is judged again when the change's turn comes: a switch asked while the season allowed it, and run once a change ahead of it has confirmed the placements or left the season pending completion, is refused then, in the same words.

**Switching `weather`, `results`, `attendance` or `signup` on checks the channels it kept.** Each division's channels the module kept while it was off (the one signup channel, for signup) are looked at before anything is saved, for the season now running. A channel that is **no longer on the server** is kept as it is and named; a channel **given to another setting while the module was off** is cleared from the module and named. Both are listed beneath the reply under *"⚠️ Set these again: each is no longer on the server, or was given to another setting while the module was off:"*, each with the command that sets it again. Of two switched-off modules holding one channel, the first switched back on keeps it. A kept channel the bot **cannot use as the module needs** — it lacks a permission the channel's own command asks for there (View Channel and Send Messages everywhere; Read Message History for the results, standings, verdicts, check-in and attendance channels; Embed Links for the check-in channel; Attach Files where a picture of the module's could be posted; Manage Channel and Manage Permissions on the signup channel, and Mention @everyone, @here and All Roles there where the base role does not allow anyone to mention it; see each command's table below) — **refuses the switch-on**: *"⛔ The module is still off: kept channels are missing permissions the bot needs there: …"*, naming each channel and what it lacks, and saying to give the bot them, delete the channel, or give it to another setting, then run `/module enable …` again. Where Mention @everyone, @here and All Roles is what is missing, the reply adds that you can instead let anyone mention the base role. Where Discord cannot answer, or the server is out of reach, the module stays off and the reply says to run the command again. Nothing is saved by a refused or failed switch-on.

**Switching `images` on checks the channels its outputs already on post to.** The configuration is kept while the module is off, so each output left switched on is judged as `/images config toggle` judges one being switched on: every channel it posts to must be on the server and give the bot every permission its use needs, Attach Files included. Where any does not, the switch-on is **refused**: *"⛔ The image module is still off: outputs switched on post to channels that cannot take them:"*, a line to a channel naming the outputs that post there (the bot command channel failing for the lineup and the calendar is one line naming both) and what it lacks or that it is no longer on the server, and saying to give the bot those permissions, set those channels again, or switch those outputs back to text with `/images config toggle`, then run `/module enable images` again. An output left as text has no channel judged. Where the bot cannot tell, the module stays off and the reply says to run the command again. Nothing is saved by a refused switch-on.

**Switching `signup` on then puts the bot's permissions back on its channel, before it saves.** They are set as `/signup channel` sets them, with the league's base role as it stands now, and what you set on the channel by hand beside them stays. If putting them back fails part-way, what was put back is taken back and the module stays off: run `/module enable signup` again. If the save fails after they were put back, they are taken back too. If Discord refuses a take-back, the reply and the log say so: *"Permissions the bot put on the signup channel <#channel> were left there: run `/module enable signup` again, or remove them by hand."*

Ordering and timing constraints:

| Module | Constraint |
|---|---|
| `signup` | Enabled and disabled only while no season is active, or while the season is still in **configuration**. Confirming the configuration fixes it for the season |
| `weather`, `results`, `images` | Cannot be **enabled** once a season's placements have been confirmed. Enable them with no season, or at any point before that confirmation |
| `attendance` | Requires `results` to be enabled first, and cannot be enabled once a season's placements have been confirmed |

**No module can be disabled while a season is pending completion** — once every division has finished, the only thing left is `/season complete`. `results` can still be disabled while a season is ongoing, but doing so destroys that season's results — see [`/module disable`](#module-disable--disable-a-bot-module).

#### `/module disable` — Disable a bot module
*Access: League admin*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `module_name` | Choice | ✅ | Module to disable: `weather`, `signup`, `results`, `attendance`, or `images` |

Historical data is always retained. No module's disable clears its settings, the channels it names included; and enabling a module again finds what was kept as it stood, save that `weather`, `results`, `attendance` and `signup` check their kept channels first, as [`/module enable`](#module-enable--enable-a-bot-module) says. While the module is off, its kept channels are no longer held against other settings: any command may give one of them to something else, and the module then gives it up when it is switched on:

| Module | What disabling clears or removes |
|---|---|
| `signup` | Nothing is cleared, and the channel stays hidden as it was: `@everyone` is still denied View Channel, the base role and the bot keep their permissions, and the manager role and the league admin role keep View Channel and are allowed Use Application Commands but are no longer given Send Messages there, which switching the module on again gives back. If Discord refuses to take Send Messages off them, the module is off all the same and the reply and the log name the channel, to remove Send Messages there by hand. The signup channel, its availability time slots and its three wizard settings survive and are restored on re-enabling, and the reply says so. The base role and the driver role are the league's, and are kept. While the module is off it answers for no channel, so another setting may take the signup channel, which then keeps the permissions signup left on it until you change them by hand; the switch-on then clears it and asks for `/signup channel` again. A signup channel already held for deletion is still deleted on time, with nothing posted |
| `attendance` | Nothing. The server-level notice, reminder and deadline timings, every penalty value and every division's check-in and attendance channels are kept while it is off, and switching it on again finds them as they stood, save that each is checked first (see [`/module enable`](#module-enable--enable-a-bot-module)) — whether it went off directly or with `results`. Only the first switch-on writes the packaged values. Every check-in call, reminder and deadline still to come stops at once, for the rest of the season — a call already posted does not stay: each division with one standing gets a silent note in its check-in channel (*Check-in Closed*) saying the check-in calls posted there are no longer valid and no further attendance points will be charged, and each call, its last notice and its reserve announcement are then deleted, with each call's check-in written to the log channel and the reply to the command saying so. A division whose check-in channel is no longer set has its calls deleted with no note, and the log channel says so. A deletion Discord refuses stops the queue like any failed job, and a discarded one is named for you to delete by hand. The answers already recorded and each division's attendance sheet stay where they are |
| `weather` | Nothing. Division forecast channels (checked when it is switched on again), the configured phase deadlines, and recorded phase results all survive; its own scheduled jobs — the three forecast phases and the post-race cleanup, for every round still to come — are cancelled, and the result-submission and check-in jobs belonging to the other modules are left running. Where those jobs cannot be removed, the module is off all the same and the reply says so: they do nothing while it is off. Every forecast already posted this season, a mystery round's notice and an invalidation notice included, does not stay: each division with one standing gets a silent note in its forecast channel (*Weather Forecasts Withdrawn*) saying the forecasts posted there are no longer valid and no further ones will be posted this season, and each forecast is then deleted, with the reply to the command saying so. A division whose forecast channel is no longer set has its forecasts deleted with no note, and the log channel says so. A deletion Discord refuses stops the queue like any failed job, and a discarded one is named for you to delete by hand |
| `results` | No configuration — channels (checked when it is switched on again), points configurations, season attachments and the standings setting (`/results standings keep`) all survive. But where a season is **ACTIVE** it destroys that season's results: every classification recorded, every standing computed from them, and every results and standings message already posted are deleted, and every round still awaiting results, report verdicts or appeal verdicts is closed as having run without results. Every penalty and appeal verdict already announced is removed from the verdicts channel too, with the header above it; auto-sack and auto-reserve announcements stay |
| `images` | Nothing. It stores only filesystem paths and display preferences, and re-enabling restores the configuration exactly, each aspect on or off as you left it, the nationality switch included, and the reply to `/module enable images` says so. The channels each output left on posts to are judged on re-enabling (see [`/module enable`](#module-enable--enable-a-bot-module)), and an output can be switched back to text while the module is off |

> **Disabling `results` disables `attendance` with it**, where attendance is on. Because that stops every check-in call, reminder and deadline still to come, replaces every check-in call still posted with a note that it is no longer valid, and cannot be undone until the season ends, the bot warns you first and writes nothing until you confirm: you are told what the cascade will take, and the reply that follows names both modules and says that attendance's settings and its division channels are kept. The cascade is recorded in the log channel and audited as `ATTENDANCE_MODULE_CASCADE_DISABLED`.

> **Disabling `results` while a season is ACTIVE destroys that season's championship.** You are warned and must confirm before anything is written — whether or not attendance is on — and the warning names what goes, above **🔌 Disable and delete the results** (**🔌 Disable both** where attendance is on) and **Keep it**. The warning closes where it stands, reading "✅ Confirmed. The outcome follows." or "↩️ Kept. Nothing was done from this confirmation.", whether or not attendance is on; left unanswered, it says to run `/module disable results` again if it is still needed. You are then told at once that the change is under way ("⏳ Turning Results & Standings off. This message will be updated when it is done; if it takes longer, the log channel will say so."), and that message is updated with what went. The flag, the season's rows and the closing of its waiting rounds are saved together, so a stop at any moment leaves the season completable: the rounds that were waiting on results are closed, so their divisions finish. The messages come down after, each from the channel it was posted in, even one a division's results or standings channel has since moved off, among them the opening classification posted in each division's standings channel, and the notes this module posted in a results and a standings channel that a round or a division was called off, and a stop in the middle of that is finished when the bot starts again. The purge is recorded in the log channel and audited as `RESULTS_SEASON_PURGED`, and each round closed is audited as a `round.status` change of its own. A message the bot cannot remove — most often because it has lost a permission in that channel — stops the queue like any failed job, and is tried again, and cleared by Retry or Discard, as set out under *A job that fails stops the queue* in the section on slash commands; where a league admin discards that removal, it is not counted as removed, and the reply and the log channel list each message with a link, for you to delete by hand. A league admin who discards the switch-off itself changes nothing, and the reply says Results & Standings is still on. A discard after the switch-off says the season can still be completed and that some of its results, standings and verdicts may still be posted, for you to delete by hand. The log channel carries a line when the switch-off is saved and a closing line, *Messages removed*, once the take-downs are done. Asking twice before the first has started is refused. Where attendance was switched on after you asked — so the warning you confirmed did not name it — the switch-off is refused when its turn comes: *"⛔ The attendance module was switched on since this was asked. Nothing was changed. Run `/module disable results` again."* With no season running and attendance off, disabling clears nothing and asks nothing — it is the cheap command it looks like.

Enabling is guarded where disabling mostly is not: no module can be enabled once a season's placements are confirmed (signup not even once its configuration is), while every module but signup can still be disabled until the season is pending completion. Disabling mid-season is **not** safe, whichever you turn off, and it is one-way until the season ends. `attendance` stops every check-in still to come and takes down the calls standing; `weather` takes down the forecasts standing; `results` additionally deletes the season's results outright, as described above. Disabling `results` asks you to confirm first; disabling `attendance` on its own does not.

---

### Weather Module Commands

> **Setting the weather module up for the first time?** This section is the reference — every command, in its own right. For the order to do them in, follow [Configuring the weather module](docs/how-to/configuring-the-weather-module.md).

The weather module's own configuration is its three deadline commands, and `/weather config view` reads them back. Where forecasts are posted is set per division by [`/weather channel`](#weather-channel--set-the-weather-forecast-channel-for-a-division), documented after them; the rain probability itself is packaged per circuit and cannot be changed — see [Track Distribution Parameters](#track-distribution-parameters).

The three deadline commands share the same preconditions, checked in this order:

1. The weather module must be enabled — otherwise `❌ The Weather module is not enabled.`
2. **No season's placements may be confirmed** — otherwise `❌ The weather phase deadlines cannot be changed once a season's placements are confirmed.` Deadlines are therefore set with no season, or before placements are confirmed.
3. The value must be at least 1.
4. The ordering invariant below must hold.

**Ordering.** Compared in hours, the three deadlines must be **strictly** decreasing: `phase_1_days × 24 > phase_2_days × 24 > phase_3_hours`. A rejection names both values in hours, so `phase-3-deadline: 48` against a 2-day Phase 2 is refused for landing at the same moment rather than before it.

**When they take effect.** The values in force for a season are those stored when it is approved. Changing a deadline never moves a forecast for a season already running.

**They also decide how late a season can be approved.** A season holding a round whose Phase 1, 2 or 3 deadline has already passed is named in `/season placements-review`, which then offers no Approve button — a first round three days away cannot honour a five-day Phase 1. See [Approving](#approving--the-button-in-season-placements-review).

#### `/weather config phase-1-deadline` — Days before the round to publish Phase 1
*Access: League manager · Weather module required · Setup only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `days` | Integer | ✅ | Number of days before the round. Minimum 1. Default **5** |

#### `/weather config phase-2-deadline` — Days before the round to publish Phase 2
*Access: League manager · Weather module required · Setup only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `days` | Integer | ✅ | Number of days before the round. Minimum 1. Default **2** |

#### `/weather config phase-3-deadline` — Hours before the round to publish Phase 3
*Access: League manager · Weather module required · Setup only*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `hours` | Integer | ✅ | Number of hours before the round. Minimum 1. Default **2** |

Every successful reply echoes the other two deadlines, and the change is written to the log channel under the command's own name, with all three deadlines beneath it. Giving a deadline the value it already holds changes nothing: the reply says so (`ℹ️ Nothing changed: the Phase 1 deadline is already **5 day(s)**.`), nothing is written, and the log channel records that nothing changed. A refusal comes first, so a deadline refused for any other reason is refused whatever it was given.

#### `/weather config view` — Show the three deadlines currently set
*Access: League manager · Weather module required*

No parameters. Replies to you alone with the Phase 1, Phase 2 and Phase 3 deadlines as they are stored, in the same words `/season config-review` and `/season placements-review` use. It works with no season, before a season is approved and while one is running. Once a season is approved the deadlines cannot change, so what it shows then is what that season runs on. Reading them changes nothing, so nothing is written to the log channel.

> **The posted forecasts do not name a horizon.** Each is titled by what it is — "Initial chance of rain", "Initial session forecast", "Final session forecast" — and the first two say a further forecast follows later, the second adding that it will be an accurate one. None states when it was posted or when the next arrives, so the wording is right at whatever deadlines you set. The graphics have always described themselves this way and the text now matches them.

> **A restart keeps the horizons you set.** When the bot starts again with forecasts still outstanding, it works out which ones it missed from your configured deadlines, the same ones confirming placements and `/round amend` use. It used to fall back to the packaged 5 / 2 / 2, as `/round amend` once did; neither does now. It catches up only on rounds still to be run: a cancelled round, every round of a cancelled division, and a round whose race time passed while the bot was down get no forecast. A mystery round whose notice fell due while the bot was down gets its notice when the bot starts, on the same terms.

#### `/weather channel` — Set the weather forecast channel for a division
*Access: League manager · Weather module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where weather forecast messages are posted. The bot needs View Channel and Send Messages there, and Attach Files where forecasts are drawn as pictures. A channel lacking any is refused |

Required for every division while the weather module is enabled: approval is refused until each one has a forecast channel, and a division created by `/division duplicate` does not inherit the source division's. For the rest of the module's setup, see [Configuring the weather module](docs/how-to/configuring-the-weather-module.md).

It acts on the season being built or raced, pending completion included, so a forecast channel deleted before the season completes can be repaired. It is refused while the weather module is off (`❌ The Weather module is not enabled.`), for a channel already doing another job, for the channel the division already has, and for a channel where the bot lacks a permission it needs. Like every division channel command it is a change on the queue that runs past a stopped job — see [`/division lineup-channel`](#division-lineup-channel--set-the-lineup-posting-channel-for-a-division).

---

### Driver Commands

**Every `/driver` command is a change on the queue**, as [Slash Commands](#slash-commands) sets out: it answers at once that it is under way (*"⏳ Sacking **`Alex`**. …"*), is recorded in the log channel and audited, and is judged again when its turn comes, so a driver placed, confirmed, moved or turned down meanwhile, or a season moved on, refuses it then. The change is saved first, in one save; the roles it moves follow, and then any lineup it posts, each a job of its own. **A role Discord refuses does not undo the change**: the seat is the league's record, so the change stands and the reply lists, under *"⚠️ Done, but on Discord:"*, each role that could not be given or taken and why, in plain words, for you to put right by hand; the queue goes on. A lineup Discord refuses stops the queue until it is retried or discarded. A save a league admin discards changes nothing, and the reply says so (*"Nothing was moved: **`Alex`** stays where they were. Run `/driver move` again."*).

**Under test mode, a driver is named by text.** While test mode is on, a field naming a driver (`user`, and `old_user` of `/driver reassign`) takes a mention instead of a server member, and offers the server's drivers by name as you type, a fake driver by its test name, picking one filling in its mention; `new_user` of `/driver reassign` takes a mention too, with no suggestions, and is refused where no member of the server holds it. A bare ID is refused everywhere. That is how a fake driver, which no Discord account stands behind, is named: every command here acts on it as on a real driver, mid-season included, with the same replies, log lines and lineup posts, and it may hold a seat in a second division. `/driver nationality` is how a fake driver is given a flag while the signup module is off. `/driver reassign` has no `old_account` then, `old_user` taking any account. Text that names no driver is refused, naming what was typed. Turn test mode off and the commands take a member again; a text-field command given while test mode is off is refused, saying a restart puts `/driver` right. No role is ever given to or taken from a fake driver, and rejecting one returns it to Not Signed Up.

#### `/driver reassign` — Make another Discord account a driver's current one
*Access: League manager*

A driver owns every Discord account they have raced under. One is their **current** account, and every result, standing and graphic names them by it; the others are their **past** accounts, which still identify them — a result pasted, a penalty given, a check-in pressed or a command run under a past account is taken as the driver's. This command makes `new_user` the driver's current account, and the account it replaces joins their past ones.

**Nothing is rewritten.** Every result, standing, signup and history entry keeps the account it was recorded under, and a completed season stays exactly as it was. The driver is counted once all the same, and is named by their current account wherever the bot draws or posts from then on — a completed season's standings drawn again included. Messages already posted are left as they are.

Name the driver by any of their accounts: `old_user` where it is still in the server, or `old_account` — a mention typed as `<@id>` — where it has gone.

> **Only while you are placing drivers.** Available while the season is in **placements**, or mid-season while the drivers of a closed signup window are being placed, and refused in every other state — including with no season at all. Re-keying a profile onto another account is part of settling who sits where; once the season is being raced, `/driver move` is the command for changing where a driver sits. So a person who changes account between seasons is re-keyed when the next season reaches placements — which is when you would be placing them anyway.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `new_user` | Member (text under test mode) | ✅ | The account to make current — a new one, or one of the driver's own past accounts. Must be in the server. Under test mode, a mention |
| `old_user` | Member (text under test mode) | — | Any account of the driver's, current or past. Under test mode, a mention of any account, offered by name as you type |
| `old_account` | String | — | Any account of the driver's no longer in the server, as a typed mention `<@id>`. Digits alone, a role mention or other text is refused. Absent under test mode, `old_user` taking any account |

> **Switching back is allowed.** Naming one of the driver's own past accounts as `new_user` makes it current again.

> **The roles move with it.** The signed-up, division and team roles the driver holds are given to the new current account and taken from the one it replaces, where that one is still in the server. Anything Discord refuses is listed in the reply, in plain words; the account change stands regardless. A role since deleted from the server is named as no longer on it, and the rest are still given. A new account that leaves the server before its roles are given is passed over. The acknowledgement reads *"⏳ Making <@new> the current account of the driver on <@old>. …"*.

> **So does a held signup channel.** A signup channel still open after its approval or rejection moves to the new account and is deleted when it was already due. If the new account has a held channel of its own, that one is kept and the other is deleted when the queue reaches it, Discord's audit log giving the reason *Driver's current account changed*. A channel permission Discord refuses is reported in the reply as a role is, and the account change stands.

> **Naming another driver's account merges the two.** Where `new_user` is already a driver of its own — the usual case, a driver who signed up again on a new account before you noticed — the two become one driver owning every account of both. The one holding a seat or a signup in the live season is kept, and the other's results, history, seats and former-driver flag join it, and its nationality where the kept driver holds none.

> **Refused, changing nothing, when:** `new_user` is already the driver's current account; it is a past account of another driver — an account belongs to one driver; both sides hold a seat or a signup in the live season; both took part in the same division of the same season — by a confirmed seat or by results — which would put one person in one season's standings twice (the same division name in different seasons is fine); either side is a test-mode driver; or either side has a signup in progress (collecting, in review, or in correction) — finish it, approve or reject it, or have it withdrawn first. An account with no driver of its own but leftover results here is held to the same division rule.

> **A past account cannot sign up.** The Sign Up button refuses it and names the driver's current account. You cannot fix that mid-window — this command is refused while signups are open — so have the driver sign up on the account the bot names, and re-key them once the window closes and you are placing its drivers.

> **The portrait of the replaced account is discarded.** A portrait is the picture of the Discord account itself, so the one taken for the replaced account goes, and the new current account's own is fetched before the next graphic is drawn. A portrait you placed in the driver directory yourself is never touched.

#### `/driver assign` — Assign a driver to a team and division
*Access: League manager*

Places a driver into a specific team seat within a division: an Unassigned or Assigned driver, or, with the signup module off, a Not Signed Up one or a member the bot holds no profile for, who is given one by being placed. Available while the season is in **placements**, or mid-season while the drivers of a closed signup window are being placed, for a driver who holds no confirmed placement; and in any ongoing stage for a driver who already holds a confirmed seat, who is given a further seat in a division where they hold none. Anything else is refused: *"⛔ `/driver assign` is available only while the season is in placements, or mid-season while the drivers of a closed signup window are being placed or for a driver who already holds a confirmed seat."* To change a seat the driver holds, use `/driver move`; to drop one, `/driver release`.

**A placement stands outside the championship until placements are confirmed.** No role is granted and no lineup posted when you assign a driver holding no confirmed seat; the division and team roles are granted (or the division's alone where the team has no role set), and the lineups posted on the change queue, when placements are confirmed from the review. With the signup module off the driver role is granted then too, where you have set one.

**A further seat is confirmed at once.** Given to a driver who already holds a confirmed seat, the new seat counts from the start: the division's role and the team's are granted (nothing is taken), the division's lineup is posted again on the change queue, as a move posts it, and the driver is part of the division from then on. The reply reads *"✅ Assigned **X** to **Team** in **Division**, confirmed at once."* and the log line ends *confirmed at once*. A role Discord will not give is named under *"⚠️ Done, but on Discord:"*, and the seat stands. A fake driver is granted no role, and its lineup is posted all the same.

A driver may hold at most one seat per division. Non-Reserve teams run out of seats; the Reserve team always has room, but takes nobody while it has no role: the placement is refused, naming `/team modify team:Reserve`, and the team is not suggested (see [Running without reserves](#running-without-reserves)).

Refused while test mode is active: a real driver is never seated in a division under test, nor is a member the bot holds no profile for. Fake drivers created by `/test-mode roster add` are unaffected: `/driver assign` seats one once its signup is approved, or at once with the signup module off, and one already seated in a division may be given a seat in a second, mid-season too.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member | ✅ | The driver to assign |
| `division` | String | ✅ | Division tier number or name (e.g. `1` or `Pro`) |
| `team` | String | ✅ | The team's shorthand — suggested as you type |

**A seat counts for a round's results only if it is held, confirmed, when the round starts.** A driver seated or confirmed afterwards cannot be entered in that round's results, so seat drivers before it starts.

#### `/driver assign-bulk` — Assign many drivers from a pasted list
*Access: League manager*

No parameters. Opens a box; paste one driver to a line, `<@driver>, division, team`: the driver as a mention, the division by its tier number or its name, and the team by its shorthand, as `/driver assign` takes them. The box holds 4000 characters, which is about a hundred lines. To get a mention, type `@` and pick the member in the message box (or copy their ID and wrap it as `<@ID>`), then paste the line into the form.

Every driver is placed, in the order of the list, or none is. Each line is judged as `/driver assign` judges it, in the same stages and by the same rules, and against the lines above it too: a driver listed twice for one division, or more drivers than a team has seats free, has the later lines refused, and a line that, with the lines before it in its division that are not themselves refused, would carry the division past what an image template draws is refused. A past account of a driver stands for their current one, and only the current account need be in the server. A line for Reserve is refused while the Reserve team has no role. If any line is refused nothing is placed, and the refusal goes in the log channel. The list is judged in three passes and refused at the first it fails, the reply naming every line at fault in that pass with its number and the reason: the lines that cannot be read, then the drivers, divisions and teams not found (or a driver with no profile), then what the seats, the drivers' states, test mode and the templates allow. Once the lines are read, and before any is looked up, a season whose stage places no drivers (every ongoing stage places a driver who holds a confirmed seat), or an archived one, refuses the whole list once, naming no line. Mid-season, in *ongoing* or *ongoing, signups open*, a line for a driver holding no confirmed seat is refused by its number: *"**`Name`** holds no confirmed seat, and is placed only while the season is in placements, or mid-season while the drivers of a closed signup window are being placed."* Correcting one kind of fault may bring the refusal of the next. The seats are taken in the order of the list, so a team's seats go to its drivers as they are pasted.

Like `/driver assign`, a placement for a driver holding no confirmed seat is unconfirmed: no role is granted and no lineup posted until it is confirmed from the review. A line giving a seated driver a further seat is confirmed at once: after the list is saved the driver is granted the division's role and the team's, once however many of their lines there are, and the lineup of each division such a line touches is posted once. The reply is *"✅ Assigned **N** driver(s)."*, or *"✅ Assigned **N** driver(s), **M** confirmed at once."* where any were, with a *"⚠️ Done, but on Discord:"* line for each role Discord would not give or lineup it could not post. One line goes in the log channel naming each placement, and each driver's placement is audited, naming you. Under test mode it is the test-mode group's command and the mentions name fake drivers as well; a mention naming no driver is refused as a numbered line. As with `/driver assign`, a seat counts for a round's results only if it is held, confirmed, when the round starts.

#### `/driver unassign` — Remove a driver from a division
*Access: League manager*

Removes a driver's placement from one division. If this was their only assignment the driver reverts to Unassigned, or, with the signup module off, to Not Signed Up. Available while the season is in placements, or mid-season while the drivers of a closed signup window are being placed, and only for a placement not yet confirmed — which held no role, so none is revoked and no lineup is posted.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member | ✅ | The driver to unassign |
| `division` | String | ✅ | Division tier number or name |

#### `/driver move` — Move a confirmed driver to another seat
*Access: League manager · Ongoing only*

Moves a driver whose placement is confirmed from their seat in one division to a team of the same division or another — full-time to Reserve, one team to another, or a promotion or relegation — as **one change**. The seat left is freed and the seat taken filled together; the roles of the seat left are revoked where no other seat of the driver maps to them, the roles of the new seat are granted, and the lineup of each division touched is posted once, on the change queue, after the change is made; a lineup whose text Discord refuses stops the queue until it is retried or discarded, and the reply is the same. A driver moved to another division leaves the points they scored in the division they left. A round that had already started is still judged by the seats held then: its results take the driver under the team they held at its start, not the new one, and cannot take them at all where they held no seat in that round's division.

Available while the season is ongoing (including while a mid-season signup window is open or its drivers are being placed). Refused where the placement is not yet confirmed — change that with `/driver unassign` and `/driver assign` — where the driver already holds a seat in the other division, where they already sit in that team, where the team has no seat free, and where the team is Reserve and it has no role, naming `/team modify team:Reserve`.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member | ✅ | The driver to move |
| `from_division` | String | ✅ | Division tier number or name the driver is moved from |
| `team` | String | ✅ | The shorthand of the team the driver is moved into — suggested as you type |
| `to_division` | String | — | Division tier number or name moved into; omit to stay in the same division |

#### `/driver release` — Release a confirmed driver from one division
*Access: League manager · Ongoing only*

Removes a driver whose placement is confirmed from **one** division, while they keep every other seat they hold. That division's role is revoked, and the team role only where no other seat of theirs maps to it; the division's lineup is posted again, on the change queue, once the change is made; a lineup whose text Discord refuses stops the queue until it is retried or discarded. Their points in that division stay where they were scored.

Refused for a driver's **only** confirmed seat — a seat not yet confirmed in another division does not count — sack them with `/driver sack` or move them with `/driver move` — and for a placement not yet confirmed, which `/driver unassign` removes.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member | ✅ | The driver to release |
| `division` | String | ✅ | Division tier number or name to release them from |

#### `/driver reject` — Turn down a driver
*Access: League manager · Placements, and mid-season while drivers are being placed*

Turns down a driver who was approved but has not been placed — one in the Unassigned state — or, with the signup module off, one who holds only placements not yet confirmed, every one of which is removed, freeing its seat. A driver with a confirmed placement, or none to remove, is refused: *"⛔ **`Name`** holds no unconfirmed placement to turn down."* They return to Not Signed Up and lose the driver role, which is taken after the save (with the signup module off none is taken, none having been given); their signup is kept with the season, and its approval withdrawn while the signup module is on. Available while the season is in placements, or mid-season while the drivers of a closed signup window are placed — the moments every signup has to be settled before placements are confirmed. A signup still in review is rejected from its review panel instead, and, with the signup module on, a placed driver is unassigned first.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member | ✅ | The driver to turn down |

#### `/driver sack` — Sack a driver
*Access: League admin · Ongoing only*

Revokes all placement roles and the driver role, removes the driver's placements in the season, and returns them to Not Signed Up. The lineup of each division they sat in is posted again on the change queue once the sack is made; a lineup whose text Discord refuses stops the queue until it is retried or discarded. Available only while the season is ongoing, and only for a driver whose placement is confirmed — an unconfirmed placement is removed with `/driver unassign`, and an Unassigned driver, or with the signup module off a driver holding only unconfirmed placements, is turned down with `/driver reject`.

**Nobody is deleted by a sack.** The profile stays at Not Signed Up with its attendance, results and signups, and the driver may sign up again in a later window. A driver who has never raced is *pending deletion*, and is deleted when the season ends.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member | ✅ | The driver to sack |

#### `/driver nationality` — Set or clear a driver's nationality
*Access: League manager*

Sets the nationality a driver holds, which every graphic then draws as their flag, or clears it. It is the way a league without the signup module gives its drivers a nationality: with the signup module on the nationality comes from the driver's own signup, and approving it makes it theirs.

The reply says it is under way (*"⏳ Setting **`Racer`**'s nationality to **British**"*, or *"⏳ Clearing **`Racer`**'s nationality"*) and, once it is saved, *"✅ **`Racer`**'s nationality is now **British** (was **not set**)."*. The log channel records it in one line stating the nationality with *(was …)*, and the change is audited as one entry, old to new. Asking for the value the driver already holds changes nothing, and says so: *"Nothing changed: **`Racer`**'s nationality is already **British**."* A save a league admin discards changes nothing, and the reply says so (*"Nothing was changed: **`Racer`**'s nationality is still **not set**. Run `/driver nationality` again."*).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member | ✅ | The driver whose nationality to set. Under test mode, a fake driver named by mention, or picked by name from the list offered as you type |
| `nationality` | String | ❌ | A nationality, a country (*United Kingdom* is stored as *British*) or `other`, as the signup wizard reads it, offered as you type. **Leave it out to clear the nationality** |

> **Refused, and nothing written, when:**
>
> - the signup module is on: *"⛔ The signup module is on, so a driver's nationality is the one their approved signup gives. `/driver nationality` sets one only while the signup module is off."*
> - the nationality switch is off: *"⛔ `/images config nationality-toggle` is off, so this league accepts no nationality and none can be set."* A clear is refused too.
> - the text is not a nationality the bot knows: *"⛔ `Narnian` is not a nationality the bot knows. Pick one from the list, or type `other`."*
> - the member holds no driver profile: *"⛓ No driver profile found for **`Racer`**."*
>
> The signup module and the switch are judged again when the change's turn comes, so one switched on or off meanwhile, or a profile deleted, refuses it then.

**It works in any state of the season, or with none, and changes the nationality alone.** A graphic is not redrawn or reposted when the nationality changes: the next one drawn shows it, and a completed season is never redrawn. Nothing is posted to the lineup. It works while the Image module is off, so that a league that switches it on later is drawn by it.

---

### Team Commands

**`/team add`, `remove` and `modify` are changes on the queue**, as [Slash Commands](#slash-commands) sets out: each answers at once that it is under way (*"⏳ Adding **India Motorsport**. …"*), is recorded in the log channel and audited, and is judged again when its turn comes — a team list fixed, a name taken, or a role taken by another team or deleted from the server while it waited refuses it then, writing nothing. A save a league admin discards changes nothing, and the reply says so (*"Nothing was added: "India Motorsport" is not in the server's team list. Run `/team add` again."*).

#### A team's three names

Every team carries three, and each has one job:

| | What it is for |
|---|---|
| **Full name** | What is **shown**: every results and standings post, every graphic, the lineup, the attendance sheet, verdicts, the check-in, the reviews and the replies to your commands. |
| **Shorthand** | What is **typed**: commands and the team column of a results submission. It is also the filename the team's artwork is looked for under. |
| **Role** | What the team's **drivers are granted**, and what you mention the team by. It never names a team where one is typed. |

> **A role does not name a team.** Typing a role mention where a team is asked for is refused, saying to use the team's shorthand — and so are `@everyone`, `@here`, a mention of a member and a Discord ID typed out. A command that takes a team suggests the shorthands as you type, showing the full name beside each one, in alphabetical order of the full names, and matching either.

**The names are checked when you set them:**

| | Limit |
|---|---|
| Full name | 1 to 32 characters, and unique across the list whatever the case, an accent typed as a separate combining mark counting as the same as the accented letter — two teams shown alike could not be told apart. The drawings give a team column exactly this much room, so a longer name would be shrunk past reading. It may not be `Unseated`, in any case, which is the word the standings and the attendance sheet show for a driver who holds no seat; a name that merely holds the word is allowed. |
| Shorthand | 1 to 16 characters. A shorthand is typed into rows that are split on commas, which is why no name may hold one. |

**Both names may hold only letters (accented letters included), digits, spaces, `_` and `-`, and at least one letter or digit.** Anything else is refused with `⛔ "<name>" may hold only letters, digits, spaces, _ and -, and at least one letter or digit.`, the name shown as you typed it. That leaves no room for a comma, a role mention, `@everyone`, `@here`, an emoji, Discord formatting or a mention of a member — a team's names are posted every time the team is named. A modifier letter (such as `ʼ`, `ˆ` or `ー`) is not counted as a letter and is refused too. A name wrapped in underscores (`__GP__`, `_Echo_`) is still refused as Discord formatting.

**The shorthand also has to survive being turned into an image filename.** The bot lowercases it, strips accents, and replaces every run of anything that is not a letter or a digit with a single underscore — `Golf GP` becomes `golf_gp`, `Juliett-Kilo` becomes `juliett_kilo`. That is the badge file every graphic showing that team looks for. The shorthand is rejected if that result:

- is empty (a character the filename drops entirely);
- matches another team in the same scope (`Golf GP` and `Golf-GP` collide — both would draw the same badge);
- is `reserve`, which belongs to the Reserve team of every division.

**A name may not be the other kind of name of another team.** A shorthand that is another team's full name is refused with `⛔ "<full name>" is already the full name of another team, so it cannot be a shorthand.`, and a full name that is another team's shorthand with `⛔ "<shorthand>" is already the shorthand of another team, so it cannot be a full name.` Case and a combining accent do not tell names apart here, as with full names, so `Golf-GP` beside `Golf GP` is still allowed. A team's own shorthand and full name may be the same word (`Echo` and `Echo`). The season review names a team whose names break this by its full name.

> **A shorthand may begin with a digit.** `2 Fast` is accepted and draws `2_fast.svg`.

> These checks apply whether or not the image module is enabled. A name is only cheap to fix at the moment you set it, and a league that turns the module on later would otherwise be stuck with names it cannot correct without losing that team's history.

> Only the **new** names are checked when you change a team, and `/team remove` checks nothing. A team named before these rules existed stays changeable and removable.

#### `/team add` — Add a team to the server list
*Access: League manager*

Opens a form taking the team's shorthand, its full name and its role together. The team joins the server's default team list, and every division created afterwards is seeded with it, with 2 seats. The two names are bounded as you type them.

> **The team list is fixed once a season's configuration is confirmed.** `/team add` and `/team remove` work while no season is active, or while the active season is still in configuration, and are refused from confirmation until the season ends. The signup wizard offers this list as the preferred teams, alphabetically by full name, and every division is built from it. A team's **role** is never fixed — see `/team modify`.

| Field | Required | Description |
|-------|----------|-------------|
| Shorthand | ✅ | What you type to name the team, and its artwork's filename (max 16) |
| Full name | ✅ | What every post and graphic shows (max 32) |
| Role | ✅ | Discord role granted to drivers placed into this team |

**One role per team.** A role belongs to one team only, the Reserve team included. A role another team already holds is refused, naming that team, and the team is not added.

**The role must be one the bot can grant**, since it is granted to every driver placed in the team. Each of these is refused when you choose it, saying why: `@everyone`; a role managed by Discord or a bot (a bot's own role, Server Booster, a linked role); a role at or above the bot's own highest role — move the bot's above it; and any role at all while the bot has no **Manage Roles** permission.

#### `/team remove` — Remove a team from the server list
*Access: League admin*

Removes the team from the server's default list and clears its role mapping. Refused once a season's configuration is confirmed, until that season ends.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `team` | String | ✅ | The team's shorthand — suggested as you type |

#### `/team modify` — Change a team's names or its role
*Access: League manager*

Replaces `/team rename` and `/team role`. Name the team by its shorthand, and it opens a form filled with what the team holds now: change what you like, submit, and everything else stays as it was. Submitting it untouched changes nothing.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `team` | String | ✅ | The team's shorthand — suggested as you type |

**What may change, and when:**

| Field | When |
|-------|------|
| Shorthand and full name | Only while the team list may be changed: no active season, or one still in configuration. Once a season's configuration is confirmed, the form offers neither. |
| Role | In any season state **but pending completion**, where the command is refused outright, and so is a form submitted once the season has reached it. Nothing is raced then, and completing the season revokes every team role a few steps later. |

> **A submission naming a field that may no longer change is refused whole.** The form can sit open while a season moves on, so everything is checked again when you submit: if the team list was fixed in the meantime and you changed a name, nothing at all is written — not even the role.

**The team's drivers follow its role.** Every driver seated in the team whose placement is confirmed has the old role taken away and the new one granted, in every division of the season being raced, each driver a job of the queue after the team is saved. The reply counts only the drivers moved in full; one whose role Discord refused is named under *"⚠️ Done, but on Discord:"*, for you to put right by hand, and the change stands.

**A role another team already holds is refused**, naming that team; nothing changes and no driver is moved. The role must also be one the bot can grant, on the same terms as `/team add`.

**The reply and the log line state what the change replaced.** The log line gives the full name and the shorthand, each changed one as *old → new* and one left as it was as it stands; the reply names only what changed, each changed name as *old → new*. Where the role is changed, both give it as it was and as it became: *Old (@Old) → New (@New)*. A role the server no longer has is written as its mention alone, and a team that held none as *no role*. What counts as "old" is what the change replaced when it was saved, which an earlier change still waiting in the queue may have altered since the form was opened.

**Changing the shorthand changes the artwork filename**, and the reply tells you the old name and the new one so you can rename the file in your team image directory.

**Its results stay with it.** A result records the team, not the role or the name it was submitted under, so every round raced before a change remains the team's: the team standings keep it as one entry with all its points. Posted results and standings name a team by its full name, never by a mention of its role.

**The Reserve team** is changed on the same command, and its form holds the **Role** alone, in every season state but pending completion: its names are not a league's to change. The field is filled with the role the Reserve team holds, or empty where it holds none; choose another role to change it, or empty the field to clear it, until placements are confirmed. From then, in any ongoing state, a role held can only be replaced and the field is required, while a league holding none may still set one, and so start using reserves. Clearing is also refused while any driver holds a Reserve seat in the season, a fake driver and a placement not yet confirmed included, naming each: move or remove them first. Both are judged again when the change comes up to run. Everything above holds for it as for any team: the drivers already seated in Reserve with a confirmed placement follow a change of role, the old role taken and the new one granted; a role another team already holds, or one the bot cannot grant, is refused; and a form submitted with the role as it stood changes nothing. The reply and the log line state the role they replaced, *Old (@Old) → New (@New)*, or *→ cleared* where the role is cleared: *"✅ Reserve team role: Old (@Old) → cleared."* A role the server no longer has is written as its mention alone, a Reserve team that held none as *no role*, and a role set to the one it already holds, which another change waiting in the queue can bring about, is written alone.

#### Running without reserves

**A Reserve team with no role means the league runs without reserves.** A role since deleted from the server still counts as held: replace it. Without reserves:

- no driver is placed in Reserve: `/driver assign`, a line of `/driver assign-bulk`, `/driver move` and an auto-reserve are refused, and the placing commands do not suggest the team;
- the lineup, the check-in call and the `/images test` previews carry no Reserve heading, and neither season review warns that the team has no role;
- the check-in deadline closes the check-in and posts nothing, so no team still short is named (see [Attendance Module](#attendance-module));
- `/attendance config autoreserve` cannot be set, and a season cannot be confirmed with it on.

The signup wizard still asks Full-Time or Reserve.

#### `/team list` — List all teams, with all three of their names
*Access: League manager*

Displays every team of the server's default list as *full name — `shorthand` → @role*, alphabetically by full name, ignoring case, the Reserve team last.

#### `/team lineup` — Show the confirmed team lineups of the season being raced
*Access: League manager*

Displays the placed drivers for each team seat in the active season, the teams alphabetically by full name, ignoring case, the Reserve team last. If a division name or tier number is provided only that division is shown; otherwise all divisions are listed. Requires a season being raced, its placements confirmed. The text lists every driver seated in Reserve, and leaves the Reserve team out altogether while it has no role.

Where the league draws its lineup, each division is a picture, sent in tier order, ten to a message, and a division whose picture cannot be drawn refuses the whole command, naming it. Notices a picture was drawn with go to the log channel, and your private follow-up lists them with a link to it, whether or not the lineup was posted `public` — a channel the drivers read never carries a notice. A division refused after others drew still lists the notices already logged. **A command asked for `public` that is refused** — no season being raced, a division not found, no divisions, a picture that cannot be drawn, or any fault — is refused to you alone: the "thinking…" it showed the channel is deleted first, and only then are you told why, so no problem is ever shown in the channel. Where Discord will not delete it, the channel is shown one line, *"⛔ The lineup could not be shown."*, naming no problem, and you are still told privately. Where a lineup takes several messages and Discord refuses a later one, those already sent stay, and you alone are told.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | — | Division name or tier number; omit to show all divisions |
| `public` | Boolean | — | Post the lineup visibly in the channel; defaults to ephemeral (only visible to you), where the text lineup gives drivers' names in code |

---

### Signup Module Commands

> **Setting the signup module up for the first time?** This section is the reference — every command, in its own right. For the order to do them in, follow [Configuring the signup module](docs/how-to/configuring-the-signup-module.md).

All commands below require the signup module to be enabled (`/module enable signup`), save `/signup config view`, which still answers while the module is off. Most commands also require being invoked from the configured interaction channel.

> **Every completed signup is kept, under its season.** A signup that reaches review is stored as a record of the season and the window it came through, and nothing overwrites it — a driver who signs up again, in a later window or a later season, gains a second record beside the first. A correction amends the signup it was asked of. A former driver's signups are kept whole when they leave.

#### `/signup channel` — Set the signup channel
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `channel` | Channel | ✅ | Channel for signup interactions |

Applies the channel's permission overwrites: `@everyone` cannot view, the league's base role can view but not send, and the manager role and the league admin role can view and send. The bot keeps **Mention @everyone, @here and All Roles** on the channel where it held it there before, so a grant made on the signup channel alone survives the command; it never gives itself the permission. Setting a new signup channel clears **all** overwrites from the previously configured channel, after the new channel's are set. Switching the module off keeps the channel set and hidden, and only takes Send Messages off the manager role and the league admin role; switching it on checks the channel and puts the permissions back (see [`/module enable`](#module-enable--enable-a-bot-module)). The signup channel may not be the interaction channel. Where signups are open, the **Driver Signups Are Open!** message with its Sign Up button is posted in the new channel as well, once its permissions are set, so drivers can sign up in it at once, and the channel is kept with it, so that the close later takes the button down from the channel it was posted in. **No button is posted while a close's "Signups are now closed" notice waits on the queue**, stopped included: signups are closing, so the reply says no button was posted and that Retry on the close's notice in the log channel posts the closed notice in the new channel, where a button beside it would be wrong. A move while signups are open is allowed only once the old channel has gone from the server, so there is no old message to take down. While signups are closed, the **Signups are now closed** notice is posted again in the new channel once its permissions are set, and only then taken down from the channel it stood in, so the new channel always shows the notice or the Sign Up button; a replacement for a channel deleted from the server receives it too, and where no close ever posted one, nothing is posted. If the notice cannot be posted, the reply says it was not carried and still stands in the old channel, where the next `/signup open` takes it down, or, where that channel is gone from the server, that no notice stands to take down; if it is posted but cannot be taken down from the old channel, the reply names the old notice with its link, to delete by hand, and the log channel records the failure. If the stored signup channel has been deleted from the server mid-season, this command replaces it even once the season's configuration is confirmed, and even while the queue is stopped.

**The bot needs View Channel, Send Messages, Manage Channel and Manage Permissions on the new channel**, and, where the base role does not allow anyone to mention it, Mention @everyone, @here and All Roles, so that the message opening signups can ping it. With any missing, the command is refused before anything is changed, in the words every command setting a channel uses, each permission missing named: *"❌ The bot is missing permissions it needs in #channel as the signup channel: Send Messages. Give the bot them there, or pick another channel. Nothing was changed."* Where it is the mention that is missing, the refusal also offers the other way out: *"… Give the bot them there, let anyone mention the base role, or pick another channel. Nothing was changed."* Setting who may see a channel needs both Manage Channels and Manage Roles, which Discord shows on a channel as **Manage Channel** and **Manage Permissions**, and the old signup channel it is to clear is held to those two alone. With either missing there, the command is refused before anything is changed: *"❌ The bot needs **Manage Channel** and **Manage Permissions** on #channel to set who may see it. The signup channel was not changed."* Where the league's server is not to hand, the permissions cannot be judged or set, and the command fails with nothing changed, telling you to run it again; the other commands setting a channel set it there. If Discord refuses a change the bot could not foresee, the new channel stands as the signup channel and the reply names what could not be set, to put right by hand. If the move goes through but the bot cannot clear the old channel's permissions, the new channel stands and the reply and the log line name the old channel, which stays locked until you put it right by hand.

The two roles the module uses are the league's, set by [`/bot base-role` and `/bot driver-role`](#bot-base-role-bot-driver-role--set-the-leagues-two-roles). The channel and both roles must be set before `/signup open` will run, and — while the signup module is enabled — before a season's configuration can be confirmed. Both roles must also still be on the server, and the driver role must be one the bot can grant.

#### `/signup config view` — View current signup configuration
*Access: League manager*

No parameters. Displays the current signup module configuration as text, with the league's base role and driver role beside it. It is the one signup command that still answers while the module is off, so you can read back what was kept before switching it on again. Under *Questions* it shows the nationality switch, which belongs to the image module and is set with `/images config nationality-toggle`, beside the time type and whether a time image is required.

#### `/signup time-type` — Toggle the time type setting
*Access: League manager*

No parameters. Cycles the lap time type between Time Trial and Short Qualification.

#### `/signup time-image` — Toggle time image requirement
*Access: League manager*

No parameters. Toggles whether drivers must attach a screenshot of their lap time.

#### `/signup time-slot add` — Add an availability time slot
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `day` | Choice | ✅ | Day of the week (Monday–Sunday) |
| `time` | String | ✅ | Time in `HH:MM` 24 h or 12 h format (e.g. `14:30` or `2:30pm`) |

#### `/signup time-slot remove` — Remove an availability time slot
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `slot_id` | Integer | ✅ | The number shown beside the slot in `/signup time-slot list` |

#### `/signup time-slot list` — List all configured availability time slots
*Access: League manager*

No parameters.

> **The numbers are positions, and they move.** A slot's number is its place in the chronological
> list, recomputed every time the list is shown. Add a Monday morning slot and everything after it
> counts up by one; remove one and everything after it counts down. What does **not** move is what
> your drivers told you: their availability is recorded against the slot itself, so editing the list
> never changes anyone's answer and the export always marks the times they actually chose. Remove a
> slot and put it back at the same day and time, and the drivers who chose it are on it again.

> **The time slots are fixed once a season's signups first open.** `add` and `remove` work while no
> season is active and from the season's setup until `/signup open` first opens its signups, the
> configuration's confirmation making no difference to them. From then until the season ends both
> are refused, while signups are closed too: *"❌ The time slots are fixed for Season 3 now that its
> signups have opened. `/signup time-slot add` is available again once the season has ended."* The
> season keeps the slots as they stood at that first opening. A configuration may be confirmed with
> no slot, but signups cannot open until there is one.
>
> **Every other signup setting is fixed once the season's configuration is confirmed.** The channel,
> both roles, time type and time image work while no season is active or while the season is in
> configuration, and are refused from confirmation until that season ends. The season's signups are
> made under those settings.

#### `/signup open` — Open the signup window
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `track_ids` | String | — | Space- or comma-separated track IDs for required lap times (e.g. `01 03 12`). Omit to require no specific tracks. |
| `close_time` | String | — | Auto-close instant as an ISO 8601 UTC datetime (e.g. `2026-09-01T20:00:00`). Must be in the future; a value with no timezone is read as UTC. Omit to leave the window open until closed by hand. |

**A window belongs to a season.** It can be opened only while the season is **waiting** for its signup window (its configuration confirmed) or **ongoing** with no placements left to confirm; opening it moves the season to signups, or to ongoing with signups open. Refused in every other state, and with no season at all.

**What drivers type is checked.** Each lap time is written `1:23.456` — a dot and exactly three digits after it (`58.123` and `1:02:03.456` are read too). `1:23:456` or `1:23.4` is refused and the time asked for again; the bot does not guess. A platform ID or note holding a role mention, `@everyone` or `@here` is refused and asked again. Emoji and formatting in those answers are kept. A fake driver's preferred teammate, which is typed, is held to the same. The review panel notifies only the driver whose signup it is, whatever it quotes.

**A driver picks their availability.** The question shows one menu, *Pick your time slots*, above **Cancel Signup**, listing every time slot by its day and time (*Monday 20:00 UTC*) in chronological order, without its number. The driver picks one or more, up to all of them, and the pick is taken as the menu closes. A message typed at the question is refused, asking for a pick, and the question stands. A correction of the availability asks the same way, and a fake driver's is picked from the same menu.

**A driver picks their preferred teammate.** The question shows Discord's member picker above **No Preference** and **Cancel Signup**. Only a member holding the league's base role can be picked, and never the driver themself. A pick of anyone else, or of a member who has left the server, is refused privately, saying why, with one line in the log channel, and the question stands to pick again. The role is judged when the pick's turn on the queue comes, so a member who has lost it by then is refused. An accepted pick is kept as the member's display name and username as they stood, such as *Liam (liam44)*: it pings nobody and still reads after they leave, and is shown in code wherever only managers or the driver can read it. A correction of the teammate asks the same way. A fake driver is no member of the server, so its teammate is typed. While a question answered by buttons or a menu alone stands (platform, availability, full-time or reserve, preferred teams, preferred teammate) the driver cannot type in their channel; a teammate typed all the same, as a server administrator can, is refused, asking for a pick.

**Opening is a change of the change queue.** The command is acknowledged at once, and its reply updated with the outcome.

**Signups are open only once the "signups open" message is up, and the "signups closed" notice stays until then.** The window is recorded open in the step that posts the Sign Up button, and only then is the last close's notice taken down, from the channel it was posted in (`/signup channel` carries it to the new channel when it moves the signup channel while signups are closed), so the channel always shows one or the other, switching the signup module off and on again between the two included. The message is plain text, not an embed, because Discord notifies no mention inside an embed: it ends with the base role's mention and *click below to sign up!*, above the Sign Up button, and so pings the role's holders. A message too long for Discord's 2,000 characters goes in as many messages as it needs, in order, the mention and the button on the last, and a close takes all of them down together. If the bot lacks **View Channel** or **Send Messages** on the channel, the command is refused before anything is posted — *"❌ The bot needs **View Channel** and **Send Messages** on #channel to post the Sign Up button. Signups were not opened."* So it is where the bot cannot ping the base role there, the role not allowing anyone to mention it and the bot lacking Mention @everyone, @here and All Roles: *"❌ The bot cannot ping the base role in #channel, so nobody would be told signups are open: give the bot **Mention @everyone, @here and All Roles** there, or let anyone mention the base role. Signups were not opened."* A post Discord refuses all the same stops the change queue with signups still closed and the closed notice still there; a Discard of that step leaves them closed, and the outcome says so; where Discord refuses one part of a long message, the parts already posted are taken down at once, a retry posts the whole message and first removes any part still standing, and a Discard names those, to delete by hand.

Also refused unless the signup channel, the league's base role and its driver role are all set and at least one availability time slot exists — and while either role has been deleted from the server, or the driver role is one the bot cannot grant. A base role gone would open a channel your members cannot see and ping nobody; a driver role gone or out of the bot's reach would let every approval of the window grant nothing. Every fault is named at once, with the command that puts it right. Under test mode it opens the window as at any other time; only fake drivers sign up in it (see [`/signup start`](#signup-start--start-a-fake-drivers-signup)). Opening with no `track_ids` collects no lap times, so approved drivers have no total to seed on.

#### `/signup close` — Close the signup window
*Access: League manager*

No parameters. If anyone is mid-signup you are asked to confirm first, and the confirmation lists those drivers, each with a link to their signup channel, in two groups, naming at most ten in each and counting the rest. Drivers still filling in the form are returned to Not Signed Up by the close and would have to start again. Drivers awaiting approval, awaiting a correction parameter, or correcting keep their place and may still be approved, rejected or corrected after the window has closed. Where only the second group is waiting, the confirmation says nobody will lose their signup. Once you confirm, the reply says how many drivers were returned to Not Signed Up.

The confirmation closes in place, with no buttons, and says what became of it: "✅ Confirmed. The outcome follows.", "↩️ Kept. Nothing was done from this confirmation." or, once its five minutes pass, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/signup close` again if it is still needed." Only the manager who ran the command may answer it; anyone else is told "⛔ Not your action." and the press is recorded. Pressing **Keep it**, or letting its five minutes pass, is recorded in the log channel and closes nothing; one left open when the bot stops is recorded as lapsed at the next start. **Closing checks the window again.** If signups have closed since you asked, if they were reopened (a different window), or if a close time still to come has been armed since, **🔒 Close signups** is refused and nothing is closed; in the last case the refusal names the armed time and `/signup close-time cancel`, as the command does.

**A close is a change of the change queue**, whoever or whatever closes the window: this command, its close time, a restart past the close time, a season's end, every division done, or turning the module off. Its steps — returning the drivers, telling them, removing the Sign Up button, and every other part of the message, from the channel it was posted in, posting the "signups closed" message in the present signup channel, moving the season on — are jobs, and the window is recorded closed, and the season moved on, in the step that posts the message, so no window is closed with its season left behind. A step Discord refuses stops the queue until it is retried or discarded, with signups still open if it was the message. **A close that goes wrong in part says which part:** a step a league admin discards is named in the reply and the log line — a driver who could not be returned to Not Signed Up, a driver who could not be told, the Sign Up button not removed, a channel not locked or set for deletion, and the window not closed, in which case the reply says signups were not closed and to run the command again; the details are in the host log. **A close you discard at its closed notice leaves signups open with no Sign Up button** (it was taken down first): run `/signup close` again to close them, which works at once even where the discarded close was the automatic one at its close time, or set a new close time with `/signup close-time add`. Retry, rather than Discard, posts the notice in the signup channel as it stands then, so a channel you set meanwhile gets it. A driver whose closing notice a league admin discarded is named as not told that signups had closed, their channel still locked and set for deletion; one whose channel could not be locked after the notice went out is named as still open to typing until it deletes itself a day on, which you may do by hand sooner; one whose channel could not be set for deletion is named for you to delete the channel by hand. Where the save returning the drivers fails, every driver keeps their signup as it stands and the close tells and locks nobody. A driver the close finds has already moved on is neither counted nor a failure, and is left alone. A driver who could not be returned to Not Signed Up keeps their signup as it stands — their channel and its timers — and is named; nothing is posted in their channel. `/module disable signup` reports the same way, and its line also gives the drivers it returned.

**A close cut off by a stop is finished when the bot starts.** Each driver returned is marked as owed their closing notice in the same save that returns them. If the bot stops before the close has told and locked them all, it finishes the job as it starts, on the change queue, from the first step it had not done: each driver not yet told is told once and their channel closed. A driver who has started a new signup since is left alone. A season whose end, or whose wind-down, is in hand on the change queue is left to it. A notice Discord refuses then stops the queue until it is retried or discarded, as any job does.

**A close nobody ran is recorded too.** At its close time, at a start-up that finds the time passed, when a season ends and when every division is done, the log channel gets one line saying so, naming no member, with the drivers returned and any failed step beneath. Nothing is written where the window was not open or the module is off.

A Sign Up button the close could not delete starts nothing: pressed after signups close, or with the module off, it is refused (*"⛔ Signups are closed."*).

Refused while an auto-close time is armed and still to come. The refusal names the armed time and sends you to `/signup close-time cancel` — clear the timer and the manual close goes through. Closing ahead of the time you set is deliberately two steps. A close time that has already passed does not count: the command closes signups at once.

**Refused while the season's end is in hand.** While `/season complete`, `/season cancel`, `/season abort` or the wind-down once every division is done is on the change queue — waiting, running or stopped — the command is refused at once, before any confirmation, and so is a **🔒 Close signups** pressed once it is: the refusal says the season's end is in hand and closes signups itself, names its job, and tells you to press Retry or Discard on its notice in the log channel if it has stopped. Nothing is closed.

**Closing moves the season on**, however the window closes — by this command, at its close time, or when the bot catches up on a close time that passed while it was stopped. A close the change queue makes as the season ends or winds down leaves the stage to that change's own save. While a season's end or wind-down is in hand on the queue, no close moves the season on (a wind-down counts only once every division is done, so one the bot asks as a division finishes while another still races, and then drops, holds nothing back), and the bot's own close at its close time, or at a start-up past it, is dropped: the season's end closes the window itself. One already begun that has not yet returned its drivers returns none and closes nothing. A season in signups moves to placements. Mid-season, it moves to ongoing with placements to confirm where any signup is still unsettled (a driver Unassigned, awaiting approval or mid-correction), and straight back to ongoing where none is.

#### `/signup cancel` — End a signup that is under way
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | Member (text under test mode) | ✅ | The driver whose signup to end. Under test mode, a mention, offered by name as you type |

Ends a signup a driver is filling in, has sent for review, or is correcting — a driver who stops answering would otherwise hold their place for up to 24 hours, and blocks placements while awaiting review or correcting, unless they withdraw; a signup awaiting review a manager could otherwise end only as a rejection. A form opens with one optional **reason**; submitting it ends the signup at once. Closing the form does nothing and records nothing.

The driver is then Not Signed Up and may press Sign Up again while signups are open. Their timers are dropped, and their signup channel is told the signup was cancelled by you, with the reason where you gave one, and is deleted 24 hours later, as after a rejection. A signup that had reached review is kept with its season. Where the channel is already gone the signup still ends, and nothing is posted. You may cancel your own signup.

**Refused, changing nothing, when:** the driver has no signup under way; the driver is already approved — an Unassigned driver is turned down with [`/driver reject`](#driver-reject--turn-down-a-driver), a placed one is not touched; the signup module is off; or a manager has pressed Reject or Request Changes on the driver's signup and is still to type the reason (run it again once the reason is given or has lapsed). The last is judged when you run the command and when you submit the form, not when the cancellation comes to run: a Reject pressed after you submitted lets the cancellation go ahead, and the reason typed then is refused as having moved on. A cancellation that finds the driver approved, or the module off, by the time it runs is refused and recorded; the manager is told why, and the driver's channel is told nothing.

It is a change of the change queue, its notice a job of the driver's own lane, and it is recorded in the log channel and as an audit entry naming you, the driver and the states the driver left and reached. So is each decision on a signup: Approve, Reject, Request Changes, a manager's choice of the field to correct, and the driver's own withdrawal.

#### The signup review buttons — Approve, Request Changes, Reject

*Access: League manager. A driver who is no league manager is refused, though they can read the channel.*

**Press Reject or Request Changes and type a reason within five minutes.** The press is recorded, and the next message you type in the channel is taken as the reason. If none comes within five minutes you are told that nothing was rejected, or that no changes were requested; the signup still awaits review, the lapse is recorded, and you press the button again. Where the signup moved on meanwhile — the driver withdrew, or another manager decided it — you are told that instead, and that nothing was rejected, or that no changes were requested. A restart drops the wait unrecorded. A reason typed after the signup has moved on — approved by someone else, or withdrawn — is refused (*"⛔ This signup has moved on since you pressed Reject. Nothing was rejected."*) and the driver keeps their state. So is a reason typed after a fresh panel replaced the one you pressed on (*"⛔ This review panel has been replaced by a newer one below. Nothing was changed."*).

**Only the latest review panel acts.** A fresh panel is posted after a correction is submitted or its five minutes lapse, and the earlier one's buttons come off. Where Discord would not take them off, a press of Approve, Request Changes or Reject on the earlier panel is refused and recorded (*"⛔ This review panel has been replaced by a newer one below. Nothing was changed."*): use the buttons on the panel below it. An approval pressed there before the fresh panel landed is refused when its turn comes, in the same words.

**Request Changes asks the driver for one answer again, and what a reserve is not asked stays unasked.** The choice buttons offer the answers their signup asked, so **Preferred Teams** is not among them for a reserve. A **Driver Type** correction that turns a reserve full-time goes on to ask their 1st, 2nd and 3rd preferred team, as a first signup does, and the signup comes back for review after them; until then the driver is still Pending Driver Correction, and the 24 hours start again at that question. A full-time driver corrected to reserve loses their preferred teams, and is asked for them again if corrected back. The same driver type given again asks nothing more and keeps the teams. A reserve's review panel reads *Preferred teams: Not collected*; a full-time driver who chose none reads *No Preference*.

**A correction choice must come in time.** Pressed after its five minutes, after another choice, after the signup was approved or rejected, or on the buttons of an earlier request though a newer one's stand, it is refused (*"⛔ This correction request has ended. Nothing was changed."*). A choice made in time is recorded, and so is the window lapsing, naming you and the driver. Once a choice is made, or the five minutes lapse, the choice buttons come off the message, and so does the earlier review panel's row when a fresh panel is posted after a correction or when the five minutes lapse; where Discord refuses, one line in the log channel says the buttons could not all be removed, the driver is still asked again or the fresh panel still posted, and a press of one left is refused.

**A closing notice the bot cannot post stops the queue, and the channel waits.** Withdrawal, approval, rejection, a manager's cancellation and a wizard left 24 hours each post a closing notice before the channel is held. Where Discord refuses it, the job stops its change until it is retried or discarded, and the channel is neither locked nor set for deletion meanwhile: the driver's own lane stops where a withdrawal, an approval, a rejection or a manager's cancellation asked for the notice, and the league's queue where a close of the window, an expiry or a season's end did. A notice a league admin discards leaves the channel locked and set for deletion without it, and the outcome says so. A wizard left 24 hours without an answer is cancelled and recorded as such; a restart cancels only a signup still under way.

**Approve makes the nationality the signup gave the driver's.** It replaces the one the driver held, and the log's Approved line states it beneath the driver, as *nationality: British (was French)*, or *(was not set)*, only where the approval changed it. A signup that gave none, the nationality switch having been off, leaves the nationality the driver holds, and so does a rejection. The approval's audit entry records the old and the new nationality likewise. The signup keeps its own answer, and a correction requested of it is made before the approval takes it.

**Approve stands even where the driver role cannot be given** — a role missing, the driver gone from the server, Discord refusing. You are told, and the Approved line says so.

**A driver's signup runs on a lane of its own.** Pressing Sign Up first checks that the bot may create the channel and that its category has room, and that no close of the window waits on the queue, and refuses the driver privately, naming the cause (*signups closing*, for a close); the channel is created when the change queue reaches it, deleting the one an earlier signup left standing ahead of it. A creation Discord refuses stops the league's queue until it is retried or discarded. An answer the driver types is marked ⏳ at once, and saved and answered, the next question asked or the refusal given, when its turn comes; an answer typed before the 24 hours ran out counts though it is saved after. A second answer typed while the first waits is not taken: a note in the channel says so, and the message is deleted. Every press of a wizard button is acknowledged privately as under way, and the acknowledgement updated. A job of the driver's that Discord refuses stops that driver's lane alone, until it is retried or discarded; no other signup and no league change waits on it. Those that leave the signup unsettled if lost — posting the review panel, saving a submitted signup, the lapse and the choice of a correction, the timers that end a signup left unanswered, and ending a signup — cannot be discarded, since an unsettled signup stops the season's placements being confirmed: Retry them. Every change of a driver's status, and the signup sent for review, are the league's, asked of the league's lane, and the driver sees only the ⏳ meanwhile. A driver's last answer still waiting when a close of the window runs is overtaken by the close. The five minutes a correction's choices stand run from when the choices appear. A member who leaves the server mid-signup has their signup cancelled and the channel deleted as soon as the queue reaches it, so a stopped queue leaves it standing until it clears. A driver whose signup channel is gone when their review panel is due, on submitting or when a correction's five minutes lapse, has their signup ended the same way, as a job that cannot be discarded: nothing is posted in the missing channel, the log channel names the driver and the channel, and the driver may press Sign Up again while signups are open. If the bot cannot find the league's server, or Discord cannot say whether the channel is gone, the league's queue stops on the job posting the lapse's notice, and that driver's lane alone on the job posting the review panel, until you press Retry. A review panel too long for one message is posted in parts, its buttons on the last, and a driver who withdraws while theirs waits to be posted has it dropped. A signup channel deleted by hand while the signup is under way (pending completion, awaiting approval, or awaiting or making a correction) ends the signup the same way, whether the bot sees it go or finds it gone at a restart, and the log channel says which; a channel deleted after the signup ended changes nothing.

Every refusal is recorded. The wizard's own buttons, availability menu and teammate picker are the driver's: a button answer or a pick (platform, availability, driver type, each preferred team, the teammate, the no-preference shortcuts) is recorded with its answer, a press or pick by anyone else or on a step already answered is refused and recorded, and **Cancel Signup** is recorded as a withdrawal, or refused once the signup has ended: a driver already approved or placed who presses a leftover button is refused, and keeps their state, seat and roles. An answer *typed* into the wizard is a message and records only its refusal. A wizard left 24 hours without an answer is cancelled and recorded as such. A question the driver has answered, by a button or by typing, keeps only its **Cancel Signup** button; where Discord will not take the others, the availability menu and the teammate picker among them, down, the answer stands, one line in the log channel says so, and the next question is asked. When a signup ends, by whatever route, every button and menu the bot left in the driver's channel comes off as the channel is locked: Cancel Signup on each question, the review panel and a correction's choices. Where Discord refuses some, one line in the log channel names the channel, a message found gone is recorded in a line of its own, the closing goes on, and a press of a button left is refused.

**Under test mode, a league admin answers a fake driver's wizard.** The buttons and the availability menu of a fake driver's wizard, and the answers typed in its channel, are any league admin's, each saved as the fake driver's own; anyone else is refused on the buttons and the menu, and ignored in the channel. A real driver's wizard is still its driver's alone, test mode on or off. A fake driver's approval grants it no role and adds no note about one.

#### `/signup start` — Start a fake driver's signup
*Access: League admin · Requires test mode active · the test-mode `/signup`*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user` | String | ✅ | The fake driver: a mention, offered by name as you type |

Does for a fake driver what the Sign Up button does for a member: a channel named from the driver's test name plus `-signup`, seen by the interaction and league admin roles, the welcome posted naming the driver, and the driver at Pending Signup Completion. It is audited as a signup's start, naming you, and logged. Refused for a real driver (*"only a fake driver is signed up this way"*), while test mode is off, while signups are closed, and for a fake driver whose signup is under way or approved.

A member's own Sign Up press is audited the same way: an entry for the move from Not Signed Up to Pending Signup Completion.

#### Test-mode `/signup`

With test mode on, the server shows a `/signup` of its own beside the test-mode `/driver`, and the member `/signup` is off the global list; with it off, the reverse. Its `cancel` takes a driver as a mention, with drivers offered by name, and refuses text naming no driver; its `start` is above; every other subcommand acts as the member one. Each is refused while test mode is off.

#### `/signup close-time add` — Arm an auto-close time for the open signup window
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `close_time` | String | ✅ | Auto-close instant as an ISO 8601 UTC datetime (e.g. `2026-09-01T20:00:00`). Must be in the future; a value with no timezone is read as UTC. |

Refused when a close time is already armed and still to come — use `modify` — and when signups are not open. Where the stored close time has already passed, `add` replaces it.

#### `/signup close-time cancel` — Clear the auto-close time
*Access: League manager*

No parameters. The scheduled closure is cancelled and signups stay open until you run `/signup close`. Refused when no close time is set. It also clears one that has already passed, which is the way to keep signups open past it: the bot still closes them at that time, or at a start-up that finds it passed, unless it is cancelled.

#### `/signup close-time modify` — Replace the armed auto-close time
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `close_time` | String | ✅ | The new auto-close instant, on the same terms as `add`. |

Refused when nothing is armed and still to come — use `add` — and when signups are not open; a close time that has already passed counts as nothing. A rejected replacement leaves the armed time exactly as it was. Giving the instant already armed changes nothing: you are told so, no audit row is written, and the log records that nothing changed.

> **You can set the close time when you open, or after.** `/signup open close_time:` and `/signup close-time add` arm the same value and hold to the same rule, so use whichever suits. Mistyped the day or the year? `/signup close-time modify` puts it right without touching anything else.

#### `/signup unassigned list` — List the unsettled signups, seeded by lap time
*Access: League manager*

No parameters. Displays every unsettled signup in an ephemeral reply. Drivers in the Unassigned state come first, ordered by total lap time ascending (fastest first) and numbered by seed. Drivers with no lap time on record appear last among them; ties break on **submission** order — the moment the driver sent their form in, not the moment they were approved, and not moved by a correction they made afterwards.

After them come the drivers still in review — awaiting approval, or correcting an answer — marked with that state instead of a seed. They are listed because placements cannot be confirmed while any of them stands.

A fake driver left Unassigned is listed by its test name, with the answers its signup gave.

Each driver's block carries their platform, driver type, lap total, **availability**, preferred teams (by their full names, as the driver was offered them), preferred teammate and any notes. Each driver's display name and preferred teammate are shown in code, as they are written. Availability names every slot the driver picked, in your own chronological slot order — none are elided, however many they ticked. A driver who picked none shows an em dash, and an answer naming a slot you have since removed reads `Unknown slot`. A driver who named no preferred teammate shows `N/A`.

#### `/signup unassigned export` — Export Unassigned drivers to CSV
*Access: League manager*

No parameters. Returns `unassigned_drivers.csv` in an ephemeral reply, holding the same drivers in the same order as the list — a driver still in review has a blank `Seed` — with the columns `Seed`, `Display Name`, `Discord User ID`, `Driver Type`, `Lap Total`, one column per configured availability slot (marked `X` where the driver selected it), `Preferred Team 1`–`3`, `Platform` and `Platform ID`. A fake driver left Unassigned is exported under its test name in `Display Name`, every answer it never gave left blank.

> **The preferred teammate and the notes are not exported**, though `/signup unassigned list` displays both. Read them off the list where they bear on how you place someone.

---

### Results Module Commands

> **Setting the results & standings module up for the first time?** This section is the reference — every command, in its own right. For the order to do them in, follow [Configuring the results & standings module](docs/how-to/configuring-the-results-module.md).

All commands below require the results module to be enabled (`/module enable results`) and the manager role, unless their own `*Access:*` line says otherwise. Where results, standings and verdicts are posted is set per division by [`/results channel results`](#results-channel-results--set-the-results-posting-channel-for-a-division), [`/results channel standings`](#results-channel-standings--set-the-standings-posting-channel-for-a-division) and [`/results channel verdicts`](#results-channel-verdicts--set-the-verdicts-channel-for-a-division); all three are required before a season can be approved.

#### Division Channels

The three act on the season being built or raced, pending completion included, so a channel deleted before the season completes can be repaired; a results or standings channel that is still there is the exception, and is not moved away from during an amendment or in pending completion (see below). Each is refused while the results & standings module is off (`❌ The Results & Standings module is not enabled.`), for a channel already doing another job, for the channel the division already has, and for a channel where the bot lacks a permission it needs. Like every division channel command each is a change on the queue that runs past a stopped job, so a results post stopped for want of its channel is put right by setting it and pressing Retry — see [`/division lineup-channel`](#division-lineup-channel--set-the-lineup-posting-channel-for-a-division).

##### `/results channel results` — Set the results posting channel for a division
*Access: League manager · Results & Standings module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where session results are posted. The bot needs View Channel, Send Messages and Read Message History there, and Attach Files where results are drawn as pictures. A channel lacking any is refused |

##### `/results channel standings` — Set the standings posting channel for a division
*Access: League manager · Results & Standings module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where standings tables are posted. The bot needs View Channel, Send Messages and Read Message History there, and Attach Files where standings are drawn as pictures. A channel lacking any is refused |

**Moving a results or standings channel carries what is already posted across.** The new channel is saved at once, and the reply then says the tables (or standings) already up are being moved across. They are carried as a sync would: a job of the queue of its own, which waits behind a stopped job, posts each table or standings message in the new channel first, and deletes the one it replaces from the channel it was posted in. Standings kept as text are posted afresh in the new channel rather than edited where they stand. A message already deleted by hand is left gone. No sync is needed afterwards. Only the kind of post you moved is carried: moving the results channel leaves the standings where they are, and the verdicts channel carries nothing.

- **A channel that is still there cannot be moved away from while a round of the division is being amended, nor while the season is pending completion.** The reply names the amendment and its round (or the season) and what lifts it: for an amendment, its being approved or cancelled. In pending completion it holds until the season is completed: a channel that still stands keeps its posts, since the next season's divisions set their own. Nothing is changed.
- **A channel that is gone, or that the bot can no longer post in, can always be replaced**, and carries nothing where the posts stood in it, they having gone with it or being out of reach. Where they still stand in an earlier channel, because a move into the one now gone is still waiting to carry them, they are carried from there into the replacement. The first time a channel is set carries nothing either.
- **A carry that is no longer due is dropped, and the log channel says why.** That is the case where results is switched off, the season reached pending completion, an amendment opened or the channel was moved again after the move, and the log line says what became of the posts. They stay in the old channel, for the rest of the season where it is pending completion (the syncs are refused then); after an amendment opened, [`/results rounds sync`](#results-rounds-sync--force-a-full-results-repost-for-a-division) or [`/results standings sync`](#results-standings-sync--force-a-full-standings-repost-for-a-division) posts them in the new channel once it ends; after the channel was moved again, that later move carries them from where they stand, and a channel set back to the one they stand in carries nothing. Where results was switched off, the posts were taken down and nothing was carried. A carry whose new channel has gone stops the queue until you set a channel and press Retry.
- **A post Discord refuses stops the queue** and is tried again, as in a sync. One an admin discards is named in the log channel, under an `Incomplete` entry with the sync that posts it.

##### `/results channel verdicts` — Set the verdicts channel for a division
*Access: League manager · Results & Standings module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where penalty and appeal verdicts are announced. The bot needs View Channel, Send Messages and Read Message History there, and Attach Files where verdicts or their banners are drawn as pictures. A channel lacking any is refused |

A channel where the bot lacks a permission it needs is refused, whichever of the three it is, with each permission missing named and nothing saved: `❌ The bot is missing permissions it needs in #channel as the verdicts channel for **Division**: Send Messages. Give the bot them there, or pick another channel. Nothing was changed.` Where the bot cannot tell, because the server is not to be had or Discord answers with an error, the channel is saved.

Approval is refused until each division has all three, and a division created by `/division duplicate` does not inherit them. For the rest of the module's setup, see [Configuring the results & standings module](docs/how-to/configuring-the-results-module.md).

#### Points Config Management

**The ordering rule applies however a table is built.** Within one configuration and one session type, a lower finishing position may never be worth as much as or more than the position above it. Two positive values tying is a violation; positions worth nothing at the bottom of the table are not, being the ordinary shape of a points table.

Where it is enforced differs by what you are doing:

| Command or action | What happens to a table out of order |
|---------|--------------------------------------|
| `/results config session`, `/results config bulk-session` | Applied, with a warning naming every position at fault |
| `/results config xml-import` | Rejected outright; the configuration is left untouched |
| `/season placements-review` | Reported in the points section, naming every position at fault, and the Approve button is withheld |
| Pressing **Approve** | Refused, naming every position at fault |
| `/results amend session`, `/results amend bulk-session` | Staged, with a warning naming every position at fault |
| `/results amend review` | Refused; nothing is written and the staged changes are left to repair |

An edit warns rather than refuses because building a table in passes through states that are momentarily out of order — setting second place before first, or repairing a table from the bottom up. The refusals fall where a table stops being a draft and starts scoring a championship.

##### `/results config add` — Create a named points configuration
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Unique config name (e.g. `100%`) |

All positions default to 0 points after creation. The name cannot hold a role mention, `@everyone` or `@here`, a mention of a member, an emoji, or Discord formatting.

##### `/results config remove` — Delete a named points configuration
*Access: League admin*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name to remove |

The configuration is deleted outright and nothing puts it back — rebuilding one means
retyping every position of every session type by hand.

Removing it also **detaches it from a season still in setup**, so no season is left
attached to a configuration that does not exist. Where a season in setup stands on it, the
command names that season and asks before deleting anything, with **🗑️ Remove it anyway** and
**Keep it**; that season will then need
another configuration attached before it can be approved. Where nothing is attached, it is
removed without asking; if a season in setup has taken it up by the time the removal runs,
the removal is refused and nothing is deleted — run the command again to be asked first.

The question closes where it stands, with its buttons gone: *"✅ Confirmed. The outcome
follows."*, *"↩️ Kept. Nothing was done from this confirmation."*, or, left unanswered,
*"⏱️ This confirmation lapsed. Nothing was done from it. Run `/results config remove` for Name
again if it is still needed."* A cancel and a lapse are each recorded in the log channel.

Where the running season — one already **approved** and not yet completed or cancelled —
holds the configuration, the removal is refused at once and nothing is deleted:
*"❌ **Name** cannot be removed: Season #N is under way and scores by it. It can be removed
once that season has ended."* The refusal is recorded in the log channel, and so is one that
comes up when a season in setup was approved while the question was open. Once the season
has ended, the configuration can be removed, and the season keeps its record of it.

##### `/results config session` — Set points for a finishing position
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Session type: `Feature Qualifying`, `Feature Race`, `Sprint Qualifying`, or `Sprint Race` |
| `position` | Integer | ✅ | Finishing position (1-indexed) |
| `points` | Integer | ✅ | Points awarded |

`position` must be ≥ 1 and `points` ≥ 0, as in the bulk form, and a value out of range is refused at once. The change is applied. If it leaves that session's table out of order, the confirmation says so and names the positions at fault. Setting a position to the points it already holds changes nothing: the reply says so, nothing is changed or audited, and the log channel records that nothing changed.

##### `/results config fl` — Set the fastest-lap bonus
*Access: League manager*

Only applicable to race session types (`Feature Race`, `Sprint Race`).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Race session type |
| `points` | Integer | ✅ | Bonus points for fastest lap |

Negative points are refused at once. A value the configuration already holds changes nothing, and the reply says so.

##### `/results config fl-plimit` — Set the fastest-lap position eligibility limit
*Access: League manager*

Only applicable to race session types. For example `limit:10` means only drivers finishing in positions 1–10 are eligible.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Race session type |
| `limit` | Integer | ✅ | Highest eligible position |

A limit below 1 is refused at once. A value the configuration already holds changes nothing, and the reply says so.

##### `/results config append` — Attach a config to the current season
*Access: League manager*

Only allowed when the season is in **SETUP** status.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name to attach |

The name must be one that exists on this server. A name that does not is refused and
nothing is attached — a typo is never reported as a successful attachment. A configuration already attached to the season changes nothing, and the reply says so.

##### `/results config detach` — Detach a config from the current season
*Access: League manager*

Only allowed when the season is in **SETUP** status.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name to detach |

##### `/results config list` — List the points configurations a store holds
*Access: League manager · Results module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `scope` | Choice | ✅ | Which store to read: `Season`, the copy this season scores by, or `Server`, what you edit and what the next season starts from |

Names every configuration in the chosen store, and under each the session types it actually carries points for. A configuration created but never filled in is marked as holding no entries, rather than looking identical to a complete one — it would otherwise reach a season as empty points.

`scope: Server` needs no season, so it is how a league between seasons finds out what it already holds, and how a manager looks up the spelling of a name `/results config append` has just refused.

##### `/results config view` — View a points config
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `scope` | Choice | ✅ | Which store to read: `Season`, the copy this season scores by, or `Server`, what you edit and what the next season starts from |
| `name` | String | ✅ | Config name |
| `session` | Choice | — | Optional: filter output to a specific session type |

Displays position-to-points mappings and fastest-lap settings.

**`scope` says which store to read, and the command never guesses.** `scope: Server` is what this server holds — what you edit, and what the next season starts from. `scope: Season` is the copy the current season took at approval, which is what it actually scores by. The two match until a season is approved and diverge afterwards, so a manager preparing next season's table can read the server's copy without the running season's being substituted for it. Asking for `scope: Season` when there is no season is refused, and the refusal names `scope: Server`.

##### `/results config bulk-session` — Set many positions at once via a modal
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Session type |

Opens a modal taking one `position, points` pair per line (up to 2 000 characters). Blank lines are skipped. `position` must be ≥ 1 and `points` ≥ 0; a repeated position takes its last value and the override is reported.

**A paste is all or nothing.** If any line cannot be read, nothing is applied, and every rejected line is listed back — in several messages where the list is long, no line divided — so correct them and paste the whole table again. A repeated position is not a rejected line. The paste is written in one step: if the bot hits a fault while writing it, nothing from the paste is saved and the reply says so, and the queue goes on. A paste whose every position already holds the value pasted changes nothing: the reply says so (`ℹ️ Nothing changed: …`) and the log channel records that nothing changed. The log channel lists every value set, and each position changed is recorded from what to what.

##### `/results config xml-import` — Import a full points configuration from XML
*Access: League manager · Results module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Name of an existing config to update |
| `file` | Attachment | — | `.xml` file to import; if omitted a modal is opened instead |

Bulk-upserts position points and fastest-lap bonuses for one or more session types in a single operation. Existing rows not mentioned in the XML are **left untouched** (partial imports are safe). The entire import is applied atomically — any validation failure leaves the database unchanged.

Each position and fastest-lap bonus the import changes is recorded from what to what, and the log channel's line lists every value set. A refused import — too large, empty, not UTF-8, malformed, out of order, or into a configuration that does not exist — is written to the log channel with the reason. If the bot cannot write its database, you get the standard failure reply ending *"Nothing from the import was saved. Run the import again to retry."*, and the queue goes on. An import whose every value is already held changes nothing and says so.

**Input methods:**
- **Modal** (no `file` argument) — paste XML directly into the modal text field (up to 4 000 characters).
- **File attachment** — attach an `.xml` file (up to 100 KB, UTF-8 encoded) to bypass the modal character limit.

**XML schema:**

```xml
<config>
  <session>
    <type>Feature Race</type>            <!-- required; see valid values below -->
    <position id="1">25</position>       <!-- id ≥ 1, points ≥ 0; multiple allowed -->
    <position id="2">18</position>
    <fastest-lap limit="10">2</fastest-lap> <!-- race sessions only; limit attr optional -->
  </session>
  <!-- additional <session> blocks as needed -->
</config>
```

**Valid `<type>` values:** `Feature Race`, `Feature Qualifying`, `Sprint Race`, `Sprint Qualifying` (case-insensitive).

**Validation rules:**
- Unknown session types, negative points, position `id` < 1, or fastest-lap on a qualifying session are rejected outright.
- Position points within each session block must be monotonically non-increasing (ties are not permitted between two positive values).
- Duplicate `id` attributes within one session block: last value wins, a warning is shown.
- A session block containing no `<position>` elements and no `<fastest-lap>` element is silently skipped.

---

#### Round Results Commands

**A round's submission channel is opened by a job of the change queue** when the round's start comes, with the first session asked for in it. A round whose start falls while the queue is stopped stays not run, and can be cancelled, until the queue reaches it; a restart reopens a submission left unopened the same way, and opens late the submission of a round whose start came while the bot was stopped (under test mode it is left to `/test-mode advance`). That job cannot be discarded, only retried, since without it the round would never take results; nor can the clearing of a submission cut short, at a restart, since without it the round would take no results until the bot next restarted.

**A submission channel deleted by hand before the last session is in is replaced at once.** The sessions entered so far are cleared, and the submission opens again in a new channel, from the first session, mentioning the manager role as at the start; the log channel says the channel was deleted and to give every session again. One deleted while the bot was stopped is replaced when it starts. The replacing is done on the change queue, so a stopped queue holds it, and none of its jobs can be discarded. What a deletion does once the last session is in is described under the [penalty review](#post-submission-penalty-review--apply-post-race-penalties-or-disqualifications).

**A paste is marked ⏳ at once** and answered on its turn on the round's lane: the next session is asked for, or the refusal given, when the queue reaches it. A paste typed in time counts though its turn waits, and while the round's lane is stopped the submission waits. A second paste typed while an earlier one waits is not taken: a note says the earlier one is still waiting, and the message is deleted. A paste turned away or refused is written to the log channel with the season, division and round. A submission's or resubmission's paste, accepted or refused, is logged up to its first 500 characters. The text of a paste sent to an amendment, or turned away because an earlier one waits, is not logged, though its refusal is.

**A refused paste gives every mistake it can, at once**, whether it is a first submission, a resubmission or an amendment. A row that cannot be read hides no other mistake: every row that can be read is still checked for a repeated driver, its driver and team, the team recorded in another session of the round and the two drivers a team, a driver listed twice counting once towards that. Two checks wait, since they would otherwise report mistakes that are not there: a missing position is reported only once every row can be read, and a wrong finishing or qualifying order only once every row can be read and the positions are sound. A missing position names only the first one found. A wrong order names the first row out of its group and, in a race, also the first lapped driver out of lap order. A first submission or resubmission lists its mistakes one to a line, divided between mistakes over as many messages as the list needs, and asks for the session again. Where Discord refuses one of those messages, those already posted are taken down and the whole list is posted again on the next try. An amendment's refusal is described under [`/results rounds amend`](#results-rounds-amend--re-submit-results-for-a-completed-session).

**Who may be entered is settled when the round starts.** The bot keeps the lineup each round starts with: every driver then holding a confirmed seat of its division, the Reserve team's included, with the team they held. Every paste for the round is judged by it, whether a first submission, a resubmission or an amendment, and never by the seats held when the paste is made. A driver sacked, released or moved since can still be entered, under the team they held then, or, where they were a reserve, under any team but Reserve. A driver seated, or whose placement was confirmed, only after the round started cannot be entered. A round that started late, behind a stopped queue or after the bot was down, takes the seats held when it did start; one moved ahead after it started takes its lineup again (see [`/round amend`](#round-amend--amend-a-round-in-the-active-season)). The refusals name the team by its full name: *"driver @Driver held no confirmed seat in this division when the round started."*, *"driver @Driver submitted as IND but held a seat in **Echo Racing** when the round started."* and, for a team that has no role, *"driver @Driver held a seat in **Echo Racing** when the round started, but that team has no role, so it cannot be entered."*

**The first press of the points-configuration buttons chooses.** Once a session's paste is taken, you choose its points configuration from a button for each one attached to the season; where only one is attached, the bot chooses it and says which. A later press, while the first is going through or after, is refused, seen only by whoever pressed it, naming the configuration chosen (or being chosen), and the message keeps the first choice; a choice that is refused or fails puts the buttons back, unless it was refused because its session was entered meanwhile, which closes them instead. Once a session is entered, whether by another set of buttons, by a later paste or as `CANCELLED`, every other set of buttons for it closes in place, saying "ℹ️ This choice is closed: the Feature Race of round 3 (Pro) has been entered.", and a press made before one has closed is refused, seen only by whoever pressed it, with nothing saved; when a resubmission ends, by **Cancel** or a restart, its buttons close the same way, saying the resubmission ended. In an amendment, a press after its five minutes is refused the same way, the message left as it stands.

**A cancelled session leaves a note in its place among the tables.** When every session is submitted, the round's Provisional Results are posted with a line for each cancelled session where its table would stand, and the line is recorded with that session's results so it comes down and is posted again with the round's tables. A round whose every session is cancelled ends cancelled (see **Who is told about a cancellation**): after a resubmission that enters every session as cancelled, the round's earlier standings are withdrawn and their posts deleted, its earlier results tables come down in favour of the notes, and the later rounds' standings are worked out again without it and posted again.

##### Submission format — Race session

Each line of a race submission block represents one driver, in six fields. The format is the same for a first submission, a resubmission and an amendment:
```
{pos}, {driver}, {team}, {total time / gap}, {fastest lap}, {time penalties}
```

| Field | Description |
|-------|-------------|
| `pos` | Finishing position (integer) |
| `driver` | Discord member mention (e.g. `<@123456789>`) |
| `team` | The team's **shorthand** (e.g. `IND`), read whatever the case. A role mention is refused, saying to use the shorthand |
| `total time / gap` | `H:MM:SS.mmm` for P1; `+M:SS.mmm` or `+SS.mmm` delta for others; `+N Lap(s)` for lapped drivers; `DNF`, `DNS`, or `DSQ` for non-classified entries |
| `fastest lap` | Lap time string (e.g. `1:24.000`) or `N/A`. On a `DNF`, `DNS` or `DSQ` row too: any other value, such as `1:24.0` or `abc`, refuses the paste, naming the row and the cell |
| `time penalties` | `N/A`, or an in-game time penalty in `M:SS.mmm` or `SS.mmm` format (e.g. `0:05.000`) |

**Every time is written the one way the bot reads times everywhere:** a dot and exactly three digits after it, with seconds and minutes written after a colon as two digits under sixty. `1:75.000` is refused as a typo. It is the same form a driver's signup lap times are held to.

**Race ordering rules:**
- Rows must be ordered: classified entries (lead-lap or lapped times) → `DNF` → `DNS` → `DSQ`. Any violation is rejected.
- Among lapped drivers, the lap count must not decrease as the position increases — a driver two laps down cannot be placed ahead of one a single lap down.
- No team may have more than two drivers, and the Reserve team is never a valid entry in the team column: a reserve is submitted under the team whose car they drove. A driver who held a full-time seat when the round started must be submitted under that team, and one who held no seat then cannot be entered (see [Round Results Commands](#round-results-commands)). A team with no role cannot be entered at all.

**Example:**
```
1, @Driver,  IND,       1:23:45.678, 1:24.000, N/A
2, @Other,   IND,       +5.321,      1:24.000, N/A
3, @Driver3, IND,       +12.450,     1:25.100, N/A
```

---

##### Submission format — Qualifying session

Each line of a qualifying submission block represents one driver, in six fields. The format is the same for a first submission, a resubmission and an amendment:
```
{pos}, {driver}, {team}, {tyre}, {best lap}, {gap}
```

| Field | Description |
|-------|-------------|
| `pos` | Qualifying position (integer) |
| `driver` | Discord member mention (e.g. `<@123456789>`) |
| `team` | The team's **shorthand** (e.g. `IND`), read whatever the case. A role mention is refused, saying to use the shorthand |
| `tyre` | Tyre compound used on the fastest lap — `Soft`, `Medium`, `Hard`, `Intermediate` or `Wet`. Leave it blank, or put `N/A`, where none was recorded. See the callout below for the shorthands accepted |
| `best lap` | Lap time string (e.g. `1:20.456`); or `DNF`, `DNS`, `DSQ` for non-classified entries |
| `gap` | `N/A` for P1; delta time (e.g. `+0.456`) for all other classified entries |

> **The tyre column takes one of five compounds, and nothing else.** `Soft`, `Medium`, `Hard`, `Intermediate` and `Wet` are what a session can be run on, so a row naming anything else — `Ultrasoft`, `C3`, a typo — is sent back naming the five, rather than quietly recorded and drawn as a grey placeholder later.
>
> **Write them however you like.** Case, spacing and punctuation are ignored, and each compound answers to its plural and its single letter: `Soft`/`Softs`/`S`, `Medium`/`Mediums`/`M`, `Hard`/`Hards`/`H`, `Intermediate`/`Intermediates`/`Inter`/`Inters`/`I`, `Wet`/`Wets`/`ExWets`/`W`. Whichever you type, the canonical name is what gets recorded and what the results table and the graphic show.
>
> **Leaving it out is fine.** An empty column, or `N/A`, records no compound — a qualifying submission does not oblige one — and the graphic draws that as its own state rather than reporting a gap.

**Ordering rules:**
- Rows must be ordered: classified entries (valid lap time) → `DNF` → `DNS` → `DSQ`. Any violation is rejected.
- No team may have more than two drivers, and the Reserve team is never a valid entry in the team column: a reserve is submitted under the team whose car they drove. A driver who held a full-time seat when the round started must be submitted under that team, and one who held no seat then cannot be entered (see [Round Results Commands](#round-results-commands)). A team with no role cannot be entered at all.

**Example:**
```
1, @Driver,  IND,       Soft,   1:20.456, N/A
2, @Other,   IND,       Medium, 1:20.789, +0.333
3, @Driver3, IND,       Soft,   DNF,      N/A
4, @Driver4, IND,       Hard,   DNS,      N/A
```

---

##### Post-submission penalty review — Apply post-race penalties or disqualifications

After all sessions of a round are submitted, the submission channel enters **penalty review state** instead of closing immediately. The bot posts a penalty review prompt with the following buttons:

- **➕ Add Penalty** — opens a form at once, taking the session, the driver, a penalty value (e.g. `+5s`, `-3s`, `DSQ`, `NFA`), a description and a justification. The session is chosen from a list of the round's sessions under the names the review uses (*Qualifying* and *Race*, or on a sprint round *Sprint Qualifying*, *Sprint Race*, *Feature Qualifying* and *Feature Race*). The driver is chosen from a list of the drivers in the round's results, from any session, by name and in name order; a test driver shows by its test name. A driver who is not in the chosen session's results is refused, naming the session. Where the round has more than 25 drivers, which a list cannot hold, the driver is typed instead: their Discord account name, a test driver's test name or a mention of any account they have held, and a bare user ID, a name that matches nobody, or more than one driver, is refused. A form closed without being submitted leaves nothing behind. Both text fields are required and both are published in the verdict. Either one may mention a driver, but one that mentions a role, `@everyone` or `@here` is refused: a verdict notifies the drivers it names and never a whole group. So is one holding an emoji, your server's own or a standard one, or Discord markup (bold, italics, a heading or quote line, a masked link, or a channel, time or command mention), none of which a verdict drawn as a picture can show. A plain list or a bare link is fine. Positive and negative time penalties are supported for race sessions; only DSQ and NFA are accepted for qualifying sessions. Values are **whole seconds only**, and a penalty of zero seconds is refused. Negative penalties are rejected if their magnitude exceeds the time penalties the driver already carries in that session, or if they would produce a negative total race time.
  - **`NFA` — no further action — clears a driver.** Enter it, in any case, where the incident was investigated and no penalty follows. It changes nothing in the results, and its verdict names the driver and the incident and reads **No further action** where a sanction would stand. It is the way to announce a cleared driver: a zero-second penalty would be published as a sanction, which is why one is refused.
- **No Penalties / Confirm** — moves to the approval step with no penalty applied. When penalties are staged, it first asks for confirmation that they are to be discarded. The question closes where it stands: *"✅ Confirmed. The outcome follows."* on **🗑️ Clear and proceed with no penalties**, *"↩️ Kept. Nothing was done from this confirmation."* on **Keep it**, and, left unanswered, that nothing was done from it, with **No Penalties / Confirm** to press again if it is still needed; a cancel and a lapse are each recorded in the log channel. Staged attendance pardons are kept.
- **✅ Approve** — applies the staged penalties immediately (see below). It is greyed out while no penalty is staged, pardons or not: to finish with no penalty applied, use **No Penalties / Confirm**.
- **🔄 Resubmit Initial Results** — discards the staged penalties and attendance pardons, takes the prompt and any approval message down, and asks for every session again in the same channel, from the first. The results already submitted **stand, published and counted, until the last session is in**, and are then replaced all at once, each amended table taking the place of the one it amends and the earlier posted table coming down once the new one stands. The resubmission's announcement carries a **Cancel** button: pressing it stops the resubmission, keeps the earlier results, and brings the penalty prompt back — without the staged penalties and pardons, which stay discarded. The press is written to the log channel as one entry, `<you> | the “Resubmit Initial Results” button | Started`, naming the round and listing every penalty and pardon it discarded. Cancel works at every step, including while a points configuration is being chosen, and is recorded as a cancel with the earlier results standing. Once the penalty prompt is back, and not before, the bot posts *"↩️ **Resubmission cancelled.** The earlier results stand."* in the channel and records the cancel in the log channel.
- **🏳️ Attendance Pardon** — stages an attendance pardon; see [Attendance Module](#attendance-module). Present regardless of whether that module is enabled. It opens a form at once, taking the driver, chosen from the drivers the round's check-in holds a record for (typed by account name, test name or mention where there are more than 25), the charge to lift, chosen from *No-RSVP*, *Absence* and *No-show*, and a justification, which is logged and never shown. A round the check-in holds no record for refuses the press, saying so, and opens no form. The review, the approval question and every reply name the pardon by its charge, and a refusal by the check-in answer in words (*accepted*, *tentative*, *declined*, *no answer*).
- **Remove #N** — a per-entry button appears for each staged penalty, allowing individual removals.
- **Remove Pardon #N** — the same for each staged attendance pardon. Once the post-race penalties are approved the round's pardons stand and the button is refused; a granted pardon is changed with [`/results rounds amend`](#results-rounds-amend--re-submit-results-for-a-completed-session).

Only members holding the manager role or the league admin role may use these buttons.

> **The prompt warns of the sanctions approving applies.** With the attendance module on and an auto-reserve or auto-sack set, the prompt and the approval question carry, after the pardons, **Attendance limits reached on approval (N):** and a line for each driver approving carries to or over a limit, with their points, the limit and what befalls them: *"- @driver (Name) — 7 points, limit 6: approving moves them to Reserve."* or *"… approving sacks them from every seat in every division."* The pardons staged count, so a driver a pardon keeps under the limit is no longer named: pardon first, then approve. A driver already in the Reserve team is not named for an auto-reserve, though an auto-sack names them as any other; a signed-off driver is not named. At a division's **last round** nobody is sanctioned, and the line says so: *"- @driver (Name) — 7 points, limit 6; no sanction applies, this being the division's last round."* The warning is advisory: the approval judges again as it runs. Nothing is added where attendance is off, no limit is set or nobody reaches one.

> **A prompt too long for one message arrives as several.** Discord allows 2,000 characters a message. A prompt, an approval question or an appeals prompt longer than that is posted as many messages as it needs, in order, and nothing is cut: the buttons stand on the last. Where something staged or removed makes it longer or shorter, the messages standing are edited and only the difference is posted or deleted, an extra message arriving at the bottom of the channel. The parts are redrawn, replaced, taken down and, after a restart, refused and replaced together, as the one message was.

**✅ Approve** commits on the first press, with no confirmation step, as a change on the queue. You are told at once, in a reply only you can see, that the approval is under way, with its job number, and the reply is updated once it is done: *"✅ Round 3's reports are approved (Division 1): 2 penalties applied. Its appeals review is posted below."* Where only pardons were staged it names the pardons granted, and where nothing was staged it says so. The approval saves everything it writes together: the staged penalties, the recalculated points, the round's attendance where that module is enabled, the standings of this round and every later one, and the round's new state. If any of it fails, points that cannot be recalculated included, nothing at all is changed and the review stays open. The bot then posts one verdict per decision beneath a single heading in the division's verdicts channel, then the attendance sheet and the sanctions where that module is enabled, with the lineups they change, then the results and standings under the **Post-Race Penalty Results** label, each **before** the message it replaces is deleted, and last the **appeals review** prompt (see below). The tables are drawn after the sanctions so that they show the seats as the sanctions leave them: a driver the approval sacked or moved to Reserve is not drawn in a seat the driver no longer holds. The round is not yet final. The penalty prompt and any approval message are taken down once the reposts are up, and a second press while the approval is in hand, whether it is waiting, being applied or stopped on a failure, is refused, as is every other control of the review.

> **A picture drawn with notices is named in the reply.** Approving either review stage ends its reply with **⚠️ Image notices**, listing each picture it drew that came back with notices (the session results, the standings, the verdicts and their banners, the attendance sheet, a lineup a sanction redrew), each with a *see them in the log* link and its notices beneath.
>
> **A repost that could not land stops the queue, and is named if it is discarded.** Approving either review stage puts the recalculated results and standings in place of those already posted, and posts each replacement **before** it deletes the message it replaces, so the worst that can happen is that you keep the older version, never that you lose both. A post Discord refuses, a channel removed or a permission taken away, stops the queue like any failed job: the log channel names what was being posted and where, and the bot tries again, as text where it was a picture, until you put the cause right and press **Retry**. It names no sync command meanwhile, since a sync would post a second copy. If a league admin presses **Discard** instead, the old message is left standing and the post is named in your own reply and in the log channel as an `Incomplete` entry ending with the `/results rounds sync` and `/results standings sync` commands to run once the cause is repaired — or, where every division is already done and both of those are closed, with the `/results rounds amend` to run again instead. A standings table or an approval message that Discord refuses to edit or to delete stops the queue in the same way, and is never passed over: no second table is posted beside the old one. A message that is already gone is not a refusal, and its replacement is posted afresh. A deletion that is discarded is named with a link to each old message it left, for you to delete by hand. The approval's own log entry reads `Incomplete` rather than `Success`. A channel the division was never given is not reported.
>
> **`/results rounds amend` is protected the same way.** What its last stage could not post is named in the reply to the approval and in its own `RESULT_AMENDED | Incomplete` entry, with the same sync commands at the end. Approving its appeals stage, which rebuilds the division, ends the reply with **⚠️ Image notices** as the review approvals' does, and so does approving a points amendment.

> **A long written verdict arrives as several messages**, in order, with nothing cut. Whatever later takes the verdict down takes down every one of them. Where Discord refuses one of them, those already posted are taken down before the verdict is tried again.
>
> **A verdict that could not be announced stops the queue.** The announcement in the verdicts channel is the only thing that tells a driver why their classification changed, so one that Discord refuses is tried again, as text where it was a picture, until it goes out or is dealt with, and so is the heading over a round's verdicts, the verdicts waiting behind it, or over its attendance sanction cards where no verdict was announced, the cards waiting behind it. A division with no verdicts channel set stops it too, at the heading: it is one of the three a division must have before its placements can be confirmed, so it is reported rather than skipped. Where a league admin discards a verdict, the other verdicts go ahead, and the approval's own entry and your reply name it as `Incomplete`, with the driver it was owed to. No command re-announces a verdict, so post that decision yourself. A heading discarded leaves the verdicts or sanction cards standing beneath none. The penalties and corrections stand either way. (An **amendment** is the one thing that does re-announce a round's verdicts — see [`/results rounds amend`](#results-rounds-amend--re-submit-results-for-a-completed-session) — but it announces all of them, as part of rebuilding the round, and is not a way to deliver one that was missed.)

> **So is attendance the approval could not record.** Approving a penalty review records who attended and awards the attendance points, and both feed the auto-reserve and auto-sack thresholds. They are saved in the same save as the penalties, so a fault in either fails the whole approval: nothing is changed, the review stays open and the queue stops at that job. Once a league admin discards it, your reply says that nothing was changed and to press **✅ Approve** again, and the review is posted again at once, with a fresh prompt in place of the dead one. A sheet or an announcement that failed to post is a different matter, and leaves the record right.

The separate **approval message**, carrying **✏️ Make Changes** to return to the penalty prompt with the staged list intact and **✅ Approve** to proceed, belongs to the **No Penalties / Confirm** path — it is what the bot posts when the post-race penalties are being approved with none applied, either because none was staged or because a staged list has just been cleared. The appeals review has one of its own, below. It lists the attendance pardons still staged, which its **✅ Approve** grants, without their justifications. It confirms the review as it stood when posted, so it is withdrawn as soon as anything is staged or removed, or **✏️ Make Changes** is pressed, and pressing **No Penalties / Confirm** again replaces it: the new message is posted first and the old one deleted after, so that a post Discord refuses leaves the old one standing. If the approval message cannot be posted because the channel cannot be reached, **No Penalties / Confirm** tells you so and records that it could not be posted.

**Every press of the review is recorded.** Staging a penalty or a pardon, each **Remove**, clearing the list, posting and withdrawing the approval message and approving each write a line to the log channel naming who pressed it, the round and what was staged, removed or cleared; a refused press writes a refusal. A pardon's line keeps its justification, which appears nowhere else.

**A button from a stage the round has left does nothing.** One pressed on a penalty prompt or approval message after the post-race penalties were approved, while a resubmission is collecting, or on a prompt a newer one has replaced is refused, with a reply saying which, and changes nothing. A client showing a message the bot has since taken down can still press it; this is what that press gets. After a restart, every button of the old penalty prompt, approval message, appeals prompt or appeals approval message is refused the same way, to the member alone, with "⛔ This is no longer in use. Nothing was changed.", and recorded, until the new prompt replaces it; the approval message is deleted with the old prompt.

##### Post-submission appeals review — Correct or overturn a penalty

Approving the penalty stage posts a second prompt to the same channel, carrying **➕ Add Correction**, **No Changes / Confirm**, **✅ Approve** and a **Remove #N** per staged correction. A correction takes the same values as a penalty and is applied in the same way; it is the surface for overturning a sanction on appeal. An appeal turned down can be closed with `NFA`, which posts a verdict saying no further action follows. On an amendment, whose approval of this stage applies its sanctions, the prompt carries the same **Attendance limits reached on approval** warning after the staged corrections, counting the corrected classification.

Approving here is a change on the queue, and **✅ Approve** on the prompt commits at once. **No Changes / Confirm** does not: it posts an approval message of its own, below. You are told at once, in a reply only you can see, that it is under way, with its job number, and the reply would be updated once it is done: *"✅ Round 3's appeals are approved (Division 1): 1 correction applied. The round is final."* The approval deletes the submission channel your reply stood in, and the reply with it, so the outcome is posted in the interaction channel instead, as one line that pings nobody and names the round, the division and who approved — *"✅ Round 3 (Pro) is final: its appeals were approved by @Alex, 1 correction applied."* (*"with no corrections staged"* where none were) — followed by anything not done, as a discarded job, and the notices of the images, and nothing is logged as an error for the lost reply, whether the approval ends or stops. The corrections, the recalculated points, the standings from this round on, the round's **FINAL** state and the closing of its submission channel's record are saved together, before anything is posted. The bot then posts the results and standings under the **Final Results** label, each before the message it replaces is deleted, announces each correction's verdict beneath one heading, and deletes the submission channel. A stop after the save leaves a final round with no review to restore, and finishes when the bot starts again. Where the approval, or a post or verdict in it, fails, it stops the queue and is dealt with as above.

**No Changes / Confirm** with nothing staged posts an approval message in the submission channel — *"✅ **No corrections staged.** Approve to finalise the round with no correction applied."* — carrying **✏️ Make Changes** and **✅ Approve**. The round stays in review, nothing is reposted and the channel is kept until **✅ Approve** is pressed on it, which commits exactly as **✅ Approve** on the prompt does and replies as above. **✏️ Make Changes** takes the message down and returns to the appeals review, with *"↩️ Returned to the appeals review. The staged corrections are intact."*. Staging a correction withdraws the message, pressing **No Changes / Confirm** again replaces it, and **✅ Approve** on a replaced one is refused. Where the submission channel cannot be reached the press is refused, and recorded as a message that could not be posted. With corrections staged, **No Changes / Confirm** asks for confirmation first, and the question closes where it stands as the penalty review's does: *"✅ Confirmed. The outcome follows."* on **🗑️ Clear and proceed with no corrections**, *"↩️ Kept. Nothing was done from this confirmation."* on **Keep it** (recorded in the log channel), and, left unanswered, that nothing was done from it, with **No Changes / Confirm** to press again if it is still needed. **➕ Add Correction** opens the same form as **➕ Add Penalty** at once. **🗑️ Clear and proceed with no corrections** clears the list as a step of its own and then posts the approval message above, as the penalty review does; where the submission channel cannot be reached the press is refused before anything is cleared, and the corrections stay staged. Approving is then the approval message's **✅ Approve**.

A second **✅ Approve** (on the prompt or on the approval message) pressed while the first is in hand, whether waiting, being applied or stopped on a failure, is refused, with *"⏳ This round's appeals are being approved."*, and each correction is applied once, even where the appeals review is posted again after a restart. Once the approval is under way or done, **No Changes / Confirm**, **➕ Add Correction**, **Remove #N** and the approval message's **✏️ Make Changes** are refused too and change nothing. Every press of the stage is written to the log channel, as in the penalty review: **No Changes / Confirm** once its approval message is posted, **Make Changes** and the approval included.

If the appeals prompt cannot be posted after the penalty stage is approved, the round's lane stops at the post and the bot tries again like any job. Where a league admin discards it, your reply to the approval, while it can still be updated, says the reports are approved but the appeals review could not be posted (after that, the log channel alone says so), the approval's log entry reads `Incomplete`, and the bot asks for the appeals review again at once, so it is posted as a change of its own rather than left until a restart. The same goes for the review itself where its save, its opening or its prompt is discarded: it is posted again at once, with a fresh prompt.

**The jobs that bring a review's prompt back cannot be discarded.** The last job of the review's opening and of its prompt, the opening of the appeals review, the last job of each approval and the marking of a resubmission are the ones that leave the round in its review with a prompt, or put it on to the next stage. Discard on one is refused, saying the round could be left in its penalty review (or its appeals review) with no prompt, never final, until the bot restarts; put right what stopped it and press **Retry**. Nor can the jobs that replace a deleted submission channel be discarded: the refusal says the round would have no submission channel, and could never be finished, until the bot restarts.

**Notes:**
- Any message posted in the submission channel while it is in penalty review state is deleted with an explanatory reply, each a job of the round's lane, so while that lane is stopped the message stands — except while a resubmission is collecting results.
- **A submission channel deleted by hand during either review is replaced at once.** The new one has the same name, category and access, holds that review's prompt and pings nobody, and the log channel says the channel was deleted. The round's results and standings are kept, and are not posted a second time where they were already posted; anything staged is lost. A resubmission under way ends, the earlier results standing, with a note in the new channel and a lapse in the log channel naming who started it. A channel deleted once the last session is in, before the review opens, loses no session. An approval already in hand finishes: after the penalty approval the appeals review stands in the new channel, and after the appeals approval the round is final and no channel is created. Nor is one created for a round whose every session was entered as `CANCELLED`, which ends cancelled. One deleted while the bot was stopped is replaced when it starts. A review that opens and finds its channel gone has it replaced too; one that cannot post in a channel still there stops the queue.
- Staging a penalty, a pardon or a correction, removing or clearing one, and the redraw of the review that shows it, are jobs of the round's lane. A staging made while the lane is stopped is kept and shown when it clears (a restart still loses staged items), a redraw Discord refuses stops the lane, and **Approve** is refused while a staging is still to be shown. An attendance sheet or a lineup whose channel is not set stops the queue, the notice naming the command that sets it.
- Penalties can be positive (`+5s`, `5s`, `5`) or negative (`-3s`, `-3`) for race sessions.
- A DSQ on the fastest-lap holder forfeits the bonus; no other driver receives it. The posted table and picture still name a fastest lap: the next fastest lap, with the DSQ driver passed over, so a driver may be shown in the fastest-lap colour with no bonus in the points column.
- A round whose results are still to be pasted blocks `/test-mode advance`, and the refusal asks for them. Once they are in, `advance` moves on to the next step whether or not the round's reviews are approved, as the next round of a real season comes round whatever the last one is waiting for.
- `/round cancel` is refused once the round's results have been entered — from then on the drivers have reports and appeals to lodge, and cancelling would take that from them. A round whose submission channel stands open may be cancelled, by `/round cancel`, `/division cancel` or `/season cancel`, only while nothing has been accepted in it: no session's results and no session typed `CANCELLED`. Once anything has, all three are refused, naming the round. Cancelled with nothing accepted, its channel is closed and deleted, and anything typed into it is refused. `/division cancel` and `/season cancel` leave a round whose results have been entered as it is.
- After a round's last session is pasted, the channel says that the provisional results and standings are being posted and the penalty review follows, with its job number, and where the queue is stopped, which job it is stopped at: the review opens as a change on the queue, the results first, as *Provisional Results*, then the prompt. A round whose review, or approval of it, is on the queue is left to the queue on a restart, which finishes it. Otherwise, on bot restart, a channel already in penalty or appeals review is restored and its prompt put back, in place of the old one and of any approval message the old one left, through the queue, and one left over from before with its round already final is closed, not reviewed again. A channel still **mid-submission** is not restored: the round's submitted sessions are discarded and collection restarts from the first session, with a notice in the log channel.
- A restart during a **resubmission** loses the sessions pasted so far but not the round's results: the earlier results stand, the penalty prompt comes back, and the channel says what happened. Press **🔄 Resubmit Initial Results** again to start over. Any points-configuration buttons left standing close, saying the resubmission ended. The log channel records a lapse naming who started the resubmission.
- A resubmission that fails before any session is pasted (the round is gone, or the division's data cannot be read) is recorded as that button's failure, naming who pressed it, and the earlier results stand.
- A resubmission that fails before the new results are saved also leaves the earlier results in place and brings the penalty prompt back, saying so in the channel.
- A round in which every session is submitted as `CANCELLED` skips both review stages entirely — each session's note is posted in the results channel and recorded, the channel closes, no standings are computed for it and the round ends cancelled (see [Who is told about a cancellation](#round-cancel--cancel-a-round-in-the-active-season)).
- While another round of the division is being amended, the submission channel refuses a session's results, `CANCELLED` and both approvals, naming the round and the amend channel. The channel stays open: try again once the amendment has finished — it ends when approved, or is undone once half an hour has passed since its corrections were pasted. See [`/results rounds amend`](#results-rounds-amend--re-submit-results-for-a-completed-session).

##### Fastest-lap tie-breaking — FL override header

The fastest-lap bonus is awarded to the driver with the lowest Fastest Lap time in the submitted block. When two or more drivers share the exact same time, add an optional **FL override header** as the first or the last line of the race submission:

```
FL: @Driver
1, @Driver, IND,       1:23:45.678, 1:24.000, N/A
2, @Other,  IND,       +5.321,       1:24.000, N/A
...
```

Rules:
- The header format is `FL: <@user_id>` (standard Discord member mention). It may be the first line or the last, so results pasted straight from the game can have it added at the end.
- A race submission with an `FL:` line at both ends is refused: "Only one `FL:` line may be given — the first line or the last, not both." In an amendment, that ends the amendment, as any refused paste does.
- The named driver must appear in the submitted results with a recorded fastest lap. A driver who is not there is refused: "FL override <@user_id> is not in the submitted results. Please correct and resubmit." One whose Fastest Lap is `N/A` is refused: "FL override <@user_id> has no recorded fastest lap. Please correct and resubmit." A resubmission is refused the same way. In an amendment either refusal ends the amendment, and, where it is the paste's only mistake, the reply names the driver in bold, by display name: "Amendment rejected — FL override **`Name`** is not in the submitted results." or "Amendment rejected — FL override **`Name`** has no recorded fastest lap."
- Where the paste has other mistakes too, the override's is listed last among them, the driver named by mention, in an amendment as in a submission: "FL override <@user_id> is not in the submitted results" or "FL override <@user_id> has no recorded fastest lap". That the driver is not in the results is said only once every row can be read. A driver listed twice has no recorded fastest lap only where neither row has one. A race paste holding only one `FL:` line is refused for having no result lines alone.
- The override replaces automatic time-comparison entirely for that submission.
- Omitting the header restores normal behaviour: the lowest lap time wins; a tie falls to the driver whose line comes first.
- The posted table and picture name the driver who set the fastest lap whether or not it scored the bonus: one who finished outside the points, one in a sprint that awards none, and one who retired are all shown. A driver who was disqualified or did not start, and has a lap time, is passed over for the next fastest lap, and so is an `FL:` header naming one. Only the points column shows whether the bonus was earned; this does not pass the bonus on, and the standings pictures still mark a fastest lap only where the bonus was awarded.
- The header is for race sessions only. A qualifying paste carrying an `FL:` line, at either end or both, is refused as failing validation, with the reason "An `FL:` line is only for race sessions; remove it from the qualifying paste.", and the session is asked for again; any real errors in the rows are listed after it. A resubmission is refused the same way. In an amendment, that ends the amendment, as any refused paste does.

##### `/results rounds amend` — Re-submit results for a completed session
*Access: League admin · Results module required*

Opens a temporary, private **amend channel** (named `amend-S{N}-{slug}-R{N}`) in the same category as the interaction channel, and **replays the round in three stages** — the way it was raced in the first place. One amendment covers as many of the round's sessions as need correcting. Everything it says, in the channel and in the log channel, names a session as the round does — *Race*, or *Feature Race* on a sprint round — and a paste refused over a driver's team in another session names that session the same way.

1. **The classification.** Paste the corrected results in the channel — for several sessions, one after another as the bot asks for each, in running order. Nothing is written until the last paste is in, and a paste the bot refuses ends the whole amendment, the pastes already accepted included: have every session's classification ready before you start. Each paste, and any choice of points configuration you are asked for, must come within **five minutes** of the prompt appearing (a paste typed in time counts though its turn waits); past that the amendment ends the same way, and the bot tells you privately that it expired and can be run again. A refusal, of a paste or of a classification that leaves out a driver carrying a penalty or an appeal, deletes the channel and the reason said in it, so once the channel is deleted the refusal is told in the interaction channel, pinging nobody — *"❌ Round 3 (Pro)'s amendment by @Alex was refused, and nothing was changed. Re-run `/results rounds amend` to try again. Reason: …"*. Every mistake found is given, however many. A single one stays on that line; several are listed beneath *"session Race failed validation:"*, one to a line, each starting "- ", in the log channel as in the interaction channel, and a long list is divided between mistakes over as many messages as it needs. Each paste is judged by the lineup the round started with, as a first submission is, so a driver sacked, released or moved since can still be entered, and one seated only after the start cannot. The format is exactly the same as a first submission; the two extra sanction columns the amendment used to take have been withdrawn, and a paste that still carries them is refused with a note saying so. The optional `FL: @Driver` fastest-lap override header (see above) is supported here as well.
2. **The reports.** The bot lists the penalties the chosen sessions already carry, all together. Keep them, change them, remove them, or add new ones — and the same for the round's attendance pardons, each of which has its own **Remove Pardon** button here. Approving without touching anything leaves every decision exactly as it stood. Once approved, neither the reports nor the pardons can be changed: the step's prompt comes down, and a button on it still showing is refused. The first pass's **🔄 Resubmit Initial Results** button is not offered: to redo the classification, cancel and run the command again.
3. **The appeals.** The same again for their appeals. Approving this last stage is what commits the amendment: **✅ Approve** on its prompt commits at once, and **No Changes / Confirm** posts an approval message first, *"✅ **No corrections staged.** Approve commits the amendment with no correction applied."*, with the attendance-limit warning where somebody reaches a limit, whose **✅ Approve** commits it. It deletes the amendment channel, and your reply with it, so the outcome is posted in the interaction channel as one line naming the round, the division and who approved, pinging nobody — *"✅ Round 3 (Pro) is amended: its appeals stage was approved by @Alex, and the division's channels are rebuilt in round order."*, or a ⚠️ line saying what could not be posted — followed by the notices of the images.

A **❌ Cancel Amendment** button is posted in the channel to abort at any time. Once the corrected classification has been recorded, cancelling puts the round back exactly as it was and says so in the log channel — *"↩️ `/results rounds amend` of round 3 (Pro Division) cancelled by …"*, naming whoever pressed it, with what became of the round beneath, and, as the button deletes the channel your reply stood in, in the interaction channel too, as one line pinging nobody — *"↩️ Round 3 (Pro)'s amendment is cancelled by @Alex. The round was put back as it was. Re-run `/results rounds amend` to try again."*, or *"↩️ Round 3 (Pro)'s amendment is cancelled by @Alex. Nothing was written. Re-run `/results rounds amend` to try again."* where the classification had not been recorded; from the moment you approve the appeals it is too late, and the button says so. If `session` is omitted you are asked to choose — one session or several — before the channel is created; cancelling that choice is recorded as a cancel, and leaving it to lapse as a lapse, answered as one: nothing was amended from the choice, and the command may be run again. The choice closes where it stands, with its buttons gone: *"📋 Amending Feature Qualifying, Feature Race. The outcome follows."* on Continue, *"ℹ️ Amendment cancelled."* on Cancel, and, left unanswered, that the choice lapsed, that nothing was amended from it and to run the command again if it is still needed.

**One amendment open in a division at a time.** While any round of a division has an amendment open, running the command for that division again — any round, any session — is refused, naming the round and the channel the open one is in. Finish or cancel that first. The last step reposts the whole division, so an amendment finished beside another would publish the other's unapproved classification.

**A round is not amended while its division has a job on the queue.** While any change naming a round of the division is waiting, being carried out or stopped on a failure — a penalty review opening, either approval, an amendment's stage, a cancellation of a round of the division or of the division, or a `/round amend` of a round of the division — or, in every division of the season, an approval of a points amendment or the season's completion, cancellation or abort, the command is refused, naming the job it waits on. Let it finish, or press Retry or Discard on its notice, then amend again; the refusal is recorded in the log channel. Otherwise a job queued before the amendment began would publish the amendment's unapproved corrections. Any other job for another division, or a bot-wide one, does not block it.

**Nothing else in the division is committed meanwhile.** While an amendment is open, the submission channels of the division's other rounds stay open but refuse anything that would commit: a session's results or `CANCELLED`, and the approval of the reports or the appeals. `/results standings sync`, `/results rounds sync` and `/attendance sync` are refused for the division too, and across the season so are approving a points change with `/results amend review`, `/season complete` and `/season cancel`. The refusal names the round being amended and its channel; try again once it has finished. It ends when approved, or is undone once half an hour has passed since its corrections were pasted — the bot checks every few minutes, so allow a little over. Each of these posts or records something from the results, which would carry the amendment's corrections before anybody had approved them.

> **Nothing is published until the last step.** The corrected classification is recorded when you paste it, but the round your drivers see is unchanged until you approve the appeals — it is never published half-amended. The sessions you did not choose are left alone; their penalties and appeals are not reopened. To review a session's decisions, include that session in the amendment.

> **An amendment not carried through is undone.** Step one commits, so the bot does not leave a half-amended round standing: if the report and appeal steps go unapproved for half an hour, the round is put back exactly as it was and the log channel records that it *"lapsed unconfirmed (started by …)"*, naming who opened it, and that it can be run again. The half hour runs from when the corrected results are recorded and covers both steps — approving the reports does not restart it — so have your decisions worked out before you start. The same happens if the bot restarts mid-amendment with no approval in hand — the lapse is recorded naming who started it. A restart during an approval that is on the queue finishes it instead. **A stage that is stuck on the queue is not undone:** a failed approval stops the queue and is tried again like any job, writing nothing of its stage meanwhile, and while it is stopped, or while the next stage's prompt waits behind a stopped job, the amendment neither lapses nor can be cancelled — **❌ Cancel Amendment** says the stage is being approved — and a **Retry** approves the stage even after the half hour. Once a league admin discards it, the amendment is left at its step: undone by the next check once its half hour has passed, and otherwise open for you to press **✅ Approve** again before then. A reports approval that lands after the half hour keeps the deadline, never extended: the reply says the half hour has passed and the amendment will be undone in the next few minutes, and to run `/results rounds amend` again, and does not say the appeals stage is posted. Where a restart finds nothing to put back, the log channel instead says *"… started by …, was ended by a restart"*, and does not call it a lapse: either the corrections were never entered, or the amendment had been approved and its channels were being rebuilt when the bot stopped, and the bot cannot tell which. It says what to run in each case: `/results rounds amend` again if it had not been approved; if it had, its channels may be part-rebuilt, so `/results rounds sync` and `/results standings sync` while the season is being raced, or the amendment again once every division of the season is done, when both syncs are closed.

> **An amendment that stops on a fault is a stopped job.** A fault in any step of an amendment, the classification step included, stops that job as any job's does: the stop notice in the log channel names the kind of fault, with **Retry** and **Discard**. A fault in a paste's turn or in a stage's prompt stops the amendment alone, and one in the classification stops the league's queue. Only the command's own opening has an acknowledgement to update, and it says the request is stopped; the later steps are reported by the stop notice alone. Nothing is undone by the bot's own fault: the stage is retried like any job. After a **Discard**, the reply to the approval names what was not done: a discarded reports save leaves its prompt to approve again, and a discarded appeals-stage prompt says so, the amendment then lapsing at its deadline or being cancelled, and the command being run again. The log channel names the kind of fault and never its detail, which is in the host's log. Every refusal of the command, its Cancel button and its stages is written to the log channel too.

> **What you approve is what the round carries.** Each stage rewrites the round's decisions rather than adding to them — keep a penalty and it stays as it was, remove one and it is gone, and amending the same round twice leaves it as the second amendment settled it rather than doubling the first.

> **Sanctions keep their justification.** A penalty follows its driver onto the corrected classification with the reason, the author and the time it was given intact — which is why they are reviewed rather than pasted. If the corrected classification leaves out a driver who carries a penalty or an appeal, the amendment is refused and names them: include the driver, or have the verdict withdrawn first.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division_name` | String | ✅ | Name of the division |
| `round_number` | Integer | ✅ | Round number to amend |
| `session` | Text, suggested | — | The one session to amend, suggested from the round's own sessions under the round's own names (*Qualifying* and *Race* on a normal round, the sprint's four on a sprint round); a value that names none of the round's sessions, as the round names them, is refused. If omitted the bot asks which to amend, and you may choose several. **Cancel** there reads *"ℹ️ Amendment cancelled."*; left unanswered, it reads *"⌛ The choice of sessions lapsed. Nothing was amended from it. Run `/results rounds amend` again if it is still needed."* The log channel holds *"Nothing was amended from this choice."* beneath either, with the same advice |

> **Attendance is recalculated with it.** With the attendance module on, approving the amendment charges that round's attendance points again and carries the corrected totals through every later round whose penalties have been approved, then reposts the sheet and re-checks the auto-reserve and auto-sack thresholds, before any results or standings are reposted, so that the tables show the seats as the sanctions leave them. Each round's total is the driver's total **as at that round**, so the sheet posted is that of the division's **latest** approved round — where the totals now stand — and not that of the round you amended. The thresholds are checked at the latest approved round too, until the division's last round is approved: from then on they are checked at the round before it, and at the last round itself against nobody. Pardons already granted are kept unless you remove them in the report step. The round charges the drivers it charged, by the seat each held for it, whatever seat they hold now (see [Attendance Module](#attendance-module)). The amended round's attendance is **rebuilt from the corrected classification in both directions**: a driver added is marked present, and a driver taken out is marked absent and charged. Any auto-reserve or auto-sack the corrected totals warrant is applied **now**, against the latest round — never back-dated to the round where the limit would first have been crossed, and never undone where one already applied. An amendment is **judged at the round it corrects**: one to the division's last round sanctions nobody, as approving that round in time would not, and one to an earlier round sanctions everyone over the limit at the latest round before the last, a driver whose sanction was discarded earlier included. The report step carries no warning, as it sanctions nobody; the last step's prompt names each driver the approval sanctions. The sheet and each driver's sanction are jobs on the queue like any other: a sanction that does not apply stops it until it is retried or discarded, as in [When a sanction does not apply](#when-a-sanction-does-not-apply), and is not an exception to the amendment going through.

> **The whole division is reposted, in order.** A repost is a new message at the bottom of a channel, so replacing only the amended round would leave a five-round division reading 2, 3, 4, 5, 1. The verdicts of the amended round and of every later round go up again in round order, those of earlier rounds staying as they are, then the attendance sheet and any sanction it owes, and then every round's results and standings in round order, so that the tables show the seats as the sanctions leave them. In each channel the new messages are posted **before** the old ones come down, so both are briefly visible and a failure part-way leaves you the board you already had rather than half of two. Posting is paced to stay inside Discord's rate limits, so a large division takes up to a minute.

> **Verdicts are re-announced, and the superseded ones removed.** The bot records which message each verdict was posted in — and which header heads each round's run of them — so an amendment can replace them. All of a round's verdicts are announced again, in order, not only the ones that changed. A round's old announcements come down only once every one of its replacements is up: where one was discarded rather than posted, the originals are left standing rather than leaving a decision in no channel at all, and `RESULT_AMENDED | Incomplete` names them with a link to each so you can remove them once the verdict is posted. A round whose last verdict the amendment removed loses its old cards and their header. The one header that always stays is one heading an attendance sanction card: the amendment does not touch those cards, so their header stays with them.

> **What it could not repost stops the queue, and is named if discarded.** Any of it the bot could not post — a channel deleted, or a permission taken away — stops the queue and is tried again, with the stop notice naming what and where. Where a league admin discards it, it is named in the reply to the approval and in the log channel under `RESULT_AMENDED | Incomplete` instead of `Success`, ending with the `/results rounds sync` and `/results standings sync` commands to run once the cause is repaired — or, where every division is already done and both of those are closed, with the `/results rounds amend` to run again instead. The amendment itself is applied either way.

---

#### Mid-Season Points Amendment

> **Mid-season means mid-season.** Every command below acts on the season you are racing, and
> every one is refused once that season is **pending completion** — with all divisions done the
> points are settled, and the final classification is drawn next. They are refused on a
> completed or cancelled season too: that is an archive and nothing changes it.
>
> One consequence worth knowing before you start: amendment mode left switched **on** when the
> last division finishes cannot be switched off again, because `/results amend toggle` is
> refused too. Nothing stops you completing the season — the staged changes are simply never
> applied. Revert or approve before the last round, or leave it and let the season end.

##### `/results amend toggle` — Enable or disable amendment mode
*Access: League manager*

No parameters. Toggles amendment mode for the active season. When amendment mode is active, changes made via `/results amend session`, `/results amend fl`, and `/results amend fl-plimit` are staged in a modification store and do not affect live standings until approved with `/results amend review`. While a points approval of the season is waiting, running or stopped on the queue, `toggle`, `revert`, `session`, `fl`, `fl-plimit` and `bulk-session` are refused, naming its job.

Disabling amendment mode while there are uncommitted changes is blocked — use `/results amend revert` to discard them first. Switching it on is refused while the season is still in setup: a season in setup takes its points from the configurations attached to it, which `/results config` changes. It switches to the opposite of the state it read when you ran it, so a second run made before the first was carried out asks for the same state: it is refused as a repeat while the first waits, and answers that nothing changed once it has run.

##### `/results amend revert` — Discard modification store changes
*Access: League manager*

No parameters. Resets the modification store to match the current season points and clears the modified flag.

##### `/results amend session` — Stage a points change in the modification store
*Access: League manager*

Requires amendment mode to be active.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Session type |
| `position` | Integer | ✅ | Finishing position |
| `points` | Integer | ✅ | New points value |

The change is staged. If it leaves that session's staged table out of order, the confirmation says so and names the positions at fault — and `/results amend review` will refuse to approve it until they are repaired. Staging the points the working copy already holds changes nothing: the reply says so, and the modified flag stays as it was, so amendment mode can still be switched off. The position must be ≥ 1 and the points ≥ 0, and the configuration must be one of the season's own (the error names them); both are refused at once.

##### `/results amend fl` — Stage a fastest-lap bonus change
*Access: League manager*

Requires amendment mode to be active. Race session types only.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Race session type |
| `points` | Integer | ✅ | New FL bonus value |

The configuration must be one of the season's, and negative points are refused. A value already staged changes nothing, says so, and leaves the modified flag as it was.

##### `/results amend fl-plimit` — Stage a fastest-lap position limit change
*Access: League manager*

Requires amendment mode to be active. Race session types only.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Race session type |
| `limit` | Integer | ✅ | New position limit |

The configuration must be one of the season's, and a limit below 1 is refused. A value already staged changes nothing, says so, and leaves the modified flag as it was.

##### `/results amend bulk-session` — Stage many position changes at once via a modal
*Access: League manager*

Requires amendment mode to be active.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Config name |
| `session` | Choice | ✅ | Session type |

Same modal and same input rules as [`/results config bulk-session`](#results-config-bulk-session--set-many-positions-at-once-via-a-modal), all or nothing on the same terms, writing to the modification store instead of the server config. The configuration must be one of the season's, and a paste of values already staged changes nothing, says so and leaves the modified flag as it was.

##### `/results amend review` — Review and approve modification store changes
*Access: League admin*

No parameters. Displays a diff of the staged changes against the current season points: every value that would change, each position's points and each session's fastest-lap bonus and position limit, from what it is now to what it would become, the sessions named as you know them ("Feature Race"). With the attendance module on, the panel then carries, for each division with an approved round, a warning headed with the division's name, **Attendance limits reached on approval in Pro (N):**, of each driver the recalculation takes to or over a limit, judged at the division's latest round; a panel too long for one message is sent as several, the buttons on the last, beneath the question *"Approve these changes? **Keep it** leaves them staged, with amendment mode still on."* **📝 Approve the changes** overwrites season points, recalculate all standings for every division from the first round and switch amendment mode back off, all in one save, then repost every round's results and standings in each division's own channels as jobs on the queue. **Keep it** leaves the modification store and amendment mode as they are; it is written to the log channel. The panel closes where it stands, with its buttons gone, however it ends: *"✅ Confirmed. The outcome follows."* on approving and *"↩️ Kept. Nothing was done from this confirmation."* on **Keep it**. It is left for **five minutes**: after that its buttons come down, you are told that nothing was done from it, and the log channel records that it *"lapsed unconfirmed (started by …)"*. The staged changes and amendment mode remain; run `/results amend review` again. Approving is acknowledged at once with the number of its first job, and the reply is updated when it is done; each old results table and standings message is deleted once its replacement stands, and one whose deletion a league admin discards is linked in your reply for you to delete by hand. The reply ends with **⚠️ Image notices**, listing each results and standings picture the reposts drew with notices, each with a *see them in the log* link. Once you press **📝 Approve the changes**, that panel's buttons no longer answer. Running `review` again replaces a panel still open. Staging a change (`session`, `bulk-session`, `fl`, `fl-plimit`), `revert` or switching amendment mode off closes an open panel where it stands, with no buttons, reading *"ℹ️ The staged changes or amendment mode changed after this review was drawn, so it has closed. Nothing has been approved. Run `/results amend review` again."*; one that changes nothing leaves it open. An approval installs only what its panel listed: where the staged changes are no longer those, it is refused with *"❌ The staged changes are no longer those this review listed. Nothing was approved. Run `/results amend review` again."* and changes nothing. While an approval is waiting, running or stopped, `review` is refused and posts no panel, naming the job it waits on (none where only the approval's close is left): *"⏳ This points amendment is already being approved (job #N). If it has stopped, press Retry or Discard on its notice in the log channel."* An approval from another review panel meanwhile is refused in the same words; one after it is done is refused as amendment mode is off.

> **An amendment that would leave the points out of order is refused.** The diff names the positions at fault, and pressing **📝 Approve the changes** writes nothing — the season keeps the points it has, and the staged changes are left in place to repair. This is the same rule approval holds at the start of a season.

> **Only rounds that have been raced are reposted**, and each one is reposted under the label it currently stands at — a round at Final Results stays "Final Results". Rounds still to come are left alone.

> **An amendment it could not publish is refused before anything changes.** Before overwriting a single value the bot checks that every division's results and standings channels, a cancelled division's included, are still there and that it can post to them — and, with the attendance module on, its attendance channel too, plus its verdicts channel if an autosack or autoreserve threshold is set. If any of them has been deleted or the bot's permission has been taken away, the panel names the division and the channel, pressing **📝 Approve the changes** refuses, and **nothing is changed**: the season keeps its points, the staged changes stay staged, and amendment mode stays on. Repair the channel and review again. The points, the rescoring, the standings and the attendance are saved together or not at all; the reposts follow as jobs on the queue. A repost Discord refuses stops the queue until it is retried; one a league admin discards leaves the old message standing and is named in your reply and in the approval's `Incomplete` log line, with the `/results rounds sync` and `/results standings sync` commands to run once the cause is repaired. If a league admin discards the save itself, nothing is changed and the reply says to run `/results amend review` again.

> **The attendance sanctions follow as jobs too.** With the attendance module on, approving re-checks the sanction thresholds, and every division's sheet and sanctions are posted before any division's results and standings, so that the tables show the seats as the sanctions leave them. A sanction that then fails to apply does not undo the approval: it stops the queue until it is retried, and once a league admin discards it the reply lists it, with the `/attendance sync` command that finishes it. See [When a sanction does not apply](#when-a-sanction-does-not-apply).

> **Not while a round's results are being amended.** While any division has a `/results rounds amend` open, the panel names the round and its amend channel, and pressing **📝 Approve the changes** refuses and changes nothing: approving reposts every division, and would publish that amendment's corrections before they are approved. Review again once it has finished.

---

#### Reserve Driver Visibility
##### `/results standings sync` — Force a full standings repost for a division
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|--------------|
| `division` | String | ✅ | Division name |

Deletes every existing standings Discord message for the division and reposts fresh standings for each round that has results, in round order. Useful after manual data corrections or if standings messages were accidentally deleted. It is a change of the queue: you are told at once that it is under way and the reply is updated with the outcome. The standings are recomputed when its job runs, and a post or a deletion Discord refuses stops the queue. A table drawn with notices is listed beneath the reply, under **⚠️ Image notices**, with a *see them in the log* link and its notices, each championship's picture under its own name.

> **With only the latest kept, it posts only the latest.** Where `/results standings keep` is set to **Only the latest**, the sync posts the standings of the division's latest raced round alone and leaves nothing else in the channel but the final classification, once there is one; the opening classification and every earlier round's standings are deleted with the rest.

> **Only while the season is being raced.** Refused once every division is done, and on a completed or cancelled season. If an amendment's repost failed in pending completion, the log tells you to run `/results rounds amend` again instead — that replaces the round's results *and* every later round's standings, so it recovers the same ground.

> **Not while the division has an amendment open.** The amendment's corrections are recorded but not yet approved, and a sync would publish them. The refusal names the round and its amend channel; run the sync again once the amendment has finished.

---

##### `/results standings keep` — Keep every round's standings, or only the latest
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|--------------|
| `rounds` | Choice | ✅ | **Every round** or **Only the latest** |

Sets what the league's standings channels keep. It is one setting for the whole league, not a division's or a season's. A league that never chose keeps **every round**: each round's standings stay posted, with the opening classification above them, as ever. With **only the latest**, a round's standings replace the previous round's once posted, and Round 1's replace the opening classification, so each standings channel holds one table, the way the attendance channel holds one sheet. The final classification is still posted beside the last round's and nothing removes it, and every round's results stay posted. The latest round is the last one raced, in round order; a round reviewed late counts in its standings. If the latest round's results are withdrawn, the round before it goes back up, and if no round is left the channel stays empty until the next is raced. The new standings go up first and the ones they replace are deleted after, each from the channel it was posted in, and a deletion Discord refuses stops the queue, the old message standing.

It is a change of the queue: you are told at once that it is under way (*"⏳ Setting the standings channels to keep **only the latest** standings. …"*) and the reply is updated with the outcome (*"✅ The standings channels now keep **only the latest** standings. Each division's standings channel is being changed to match."*). A value the league already holds answers *"ℹ️ Nothing changed: the standings channels already keep **only the latest** standings."* and is logged, with no audit entry. Changes are audited as `STANDINGS_KEPT_SET`, and logged as `/results standings keep`.

**The channels change at once.** Each division of the season (in setup, being raced or pending completion), a called-off division included, gets a job of its own on the league's lane, and a season with none running gets none: a completed season is never changed.

- **To only the latest:** the division's latest raced round's standings are posted afresh, then every earlier round's standings and the opening classification are deleted. The final classification stays.
- **To every round:** every raced round's standings are posted again, Round 1 to the latest, each old message deleted after its new one. The opening classification does not come back.
- **A division with nothing raced yet** is left as it stands, the opening classification kept, and so is a division with no standings channel.
- **A division with an amendment open** is left to the amendment's repost, which applies the setting when approved; the log says so, and that `/results standings sync` does it once the amendment ends. Posting now would publish the amendment's unapproved standings.
- **A job whose turn finds results switched off, the setting switched again, or the division gone** is dropped, and the log says why.
- **A standings channel that is gone, or one the bot cannot post in,** stops the queue: set the channel, then press Retry. A post Discord refuses is tried again, and one a league admin discards is named in the log under an entry marked `Incomplete`, a deletion with a link to each old message it left for you to delete by hand.
- **If the jobs could not be asked,** the setting stays saved and the reply says the channels were not changed: run `/results standings sync`, or, where the season is pending completion, re-run a round's `/results rounds amend`.

> **Any time results is on,** pending completion included, unlike the commands around it. It is refused only while results is off, and it is kept when results is switched off and on again.

---

##### `/results rounds sync` — Force a full results repost for a division
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|--------------|
| `division` | String | ✅ | Division name |

Reposts fresh results for each session of each round, in round order, and deletes every existing session results Discord message it replaces. Useful after manual data corrections or if results messages were accidentally deleted.

It is acknowledged at once ("⏳ Syncing the results of every round of **Pro**. …") and carried out on the change queue, each table posted before the one it replaces is deleted; the reply is updated when it is done, saying it synced or naming any table a league admin discarded. A table drawn with notices is listed beneath it, under **⚠️ Image notices**, with a *see them in the log* link and its notices, each session's picture under its own name. A table Discord refuses stops the queue and is tried again as text, keeping the notices of the try that failed. A sync waiting on the queue is refused when its turn comes if an amendment of the division has opened, or the season is done, meanwhile.

> **Only while the season is being raced, and not while the division has an amendment open,** on the same terms as `/results standings sync` above.

---
##### `/results reserves toggle` — Toggle reserve driver visibility in standings
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | ✅ | Division name |

Toggles whether reserve drivers appear in the publicly posted standings for the specified division. Reserves are **shown by default**. Hiding them affects presentation only: a hidden reserve still accrues points, and those points still count towards the team whose car they drove. It switches to the opposite of the state it read when you ran it, so a second run made before the first was carried out asks for the same state: it is refused as a repeat while the first waits, and answers that nothing changed once it has run.

> **Only while the season is being raced.** Once every division is done the display is settled — decide before the last round. Refused on a completed or cancelled season too.

---

### Attendance Module

> **Setting the attendance module up for the first time?** This section is the reference — every command, in its own right. For the order to do them in, follow [Configuring the attendance module](docs/how-to/configuring-the-attendance-module.md).

All commands below require the attendance module to be enabled (`/module enable attendance`). Where check-in calls and attendance sheets are posted is set per division by [`/attendance channel rsvp`](#attendance-channel-rsvp--set-the-rsvp-notice-channel-for-a-division) and [`/attendance channel attendance`](#attendance-channel-attendance--set-the-attendance-logging-channel-for-a-division).

> **A check-in call is a job of the change queue**, whether the timer, a restart, an amendment or the post-check-in command posts it. One Discord refuses, or whose check-in channel is unset or gone, stops the queue, and the stop notice says what is left for the round. It is also **reported in the log channel**, naming the season, the division and the round. This matters more than it sounds: when a call cannot be posted, the round's attendance rows are never opened, so nobody is asked to check in and nothing is ever counted against anyone — the round ends up recorded as perfect attendance for the whole division. The report tells you to post it again once the cause is cleared, and names the [`/attendance post-check-in`](#attendance-post-check-in--post-a-rounds-check-in-call-by-hand) that does it, with the division and round already filled in. It appears whether or not the images module is enabled, because the fault is in the call and not in any picture. A connection to Discord that fails is reported the same way as Discord refusing the call. Where the post timed out, the report says the call may have landed all the same: look in the check-in channel, and if it is there, delete it before you post the call again.
>
> **A call an amendment posts again is a job on the change queue instead.** Discord refusing it, or its check-in channel being unset or gone, stops the queue until it is retried or discarded, and the stop notice says what is left for the round: the earlier call still standing with its answers, which count; no call standing, with the answers kept; no call that can be seen; or no attendance rows open at all. A send that timed out says the bot posts the call again on its next try, and that any second copy is to be deleted by hand. The call its own timer posts, a restart or `/attendance post-check-in` keep the report above.
>
> **The report says what is really left for the round.** Where `/round amend` took a call down and the new one fails, the answers given to the old one are kept, and count if a call is posted before the check-in deadline. Where a league admin discarded that take-down, the old call still stands, and stays standing with its answers, which count, though it does not show what changed. Once the deadline passes with no call standing, those answers are cleared and the round counts nothing against anyone, whether or not the bot restarts, and the log channel says so. No call is posted for a round whose check-in is over.

> **A call whose picture could not be drawn is still posted.** With the images module on, a call whose graphic cannot be drawn goes out as text, and one drawn without part of it (the check-in deadline, when it could not be read) goes out with the rest. Either way the log channel says so, naming the division and the round, so a call that looks plainer than the others is explained.
>
> **A call that fell due while the bot was off, or the queue stopped, goes out late.** If the bot is not running when a round's check-in call is due, it posts the call as soon as it starts again, provided the round's deadline has not yet passed — your drivers answer in whatever time is left, and the deadline stays where it was. If the deadline has passed too, no call is posted, because nobody could answer it and every driver would be counted as not having replied. The log channel says so instead, and that round counts nothing against anyone: any answers left for it from a call taken down since are cleared.
>
> **A driver's answer is judged at the press.** An answer pressed before the deadline counts though its save and the call's redraw come after it, and your press is acknowledged at once, a late one included: it is then told a moment later, when its save runs, that the answer is locked, in the same words as before. A press is never refused for the queue having run late, since it is judged against the moment it was pressed; but while the queue is stopped or catching up, a late press waits with the rest and is refused when the queue runs. Every answer, and every press refused at the lock or repeating the answer held, is kept with its time: see [`/attendance answers`](#attendance-answers--how-each-driver-answered-a-rounds-check-in). The save and the redraw are jobs of the queue, the call redrawn once for the answers that wait together, and a redraw Discord refuses stops the queue. When the deadline distributes reserves it works from the answers as they stood at the deadline and from the seats as they stood when it fell due, so a deadline that runs late, after a restart or a stopped queue, places the reserves, and names the teams still short, against the seats at the deadline, and a seat changed after it alters neither. A seat held on a placement not yet confirmed counts as empty there: the driver is never placed as a reserve or put on standby, and the seat is open to a confirmed reserve who accepted.
>
> **Without reserves the deadline only closes the check-in.** In a league [running without reserves](#running-without-reserves) when the deadline falls, the call carries no Reserve heading, and the deadline records the seats, locks the answers and takes the buttons off the call. It places nobody and posts nothing, so no team still short is named; full-time drivers are charged attendance points as ever. A role set or cleared after the deadline fell changes nothing of this, however late the deadline runs.

> **The last notice** is posted only where the round's call stands, in the division's check-in channel as it is set then, and also as a job of the queue: one that falls due while the bot is off or the queue is stopped is posted late, when the bot starts again or the queue runs, while the deadline is still ahead, and dropped after. Where the round's call fell due then too, the notice waits behind it and is posted once the call stands. It names the drivers who have not answered team by team, the teams alphabetically by full name, ignoring case, and by seat within a team. Under test mode a restart posts neither late; `/test-mode advance` posts them in their turn. The reserve announcement is a job too, in the division's check-in channel as it is set then; one a league admin discards is named and not posted again, the placements standing. It names each reserve placed with their team, or as on standby, each by the seats as they stood at the deadline, then each team still short: a team with more drivers who declined or did not answer, and empty seats, than reserves placed in it. A driver who answered tentative is not counted as a gap. Where no reserve accepted, it says none was placed and names the teams still short; where no team is short either, it says every seat is filled. A last notice or reserve announcement too long for one Discord message is posted as several, in order, no driver's name or line cut, and they all come down with the round's call. Where Discord refuses one of them, those already sent are taken down before it is tried again.

> **A driver who joins a division while a call is standing can still answer it.** A call lists the division as it stood when it was posted, but it is redrawn from the current roster every time anybody presses a button — so a driver you assign, move or confirm into the division before the deadline appears on it and their answer counts, exactly as everyone else's does. They have no attendance record for that round until they answer, and the deadline still applies, to full-time drivers and reserves alike: once it has gone by, the buttons are off the call and nobody can answer it.
>
> **A round charges each driver by the seat they held for it.** The seat is recorded when the call opens the driver's record, or, for a driver placed after the call, when they answer it, and taken again as the seats stand at the check-in's deadline; from then on it stands. A driver in a full-time seat is charged by the penalties below; a driver in the Reserve team only where they were distributed into a seat for the round and accepted, and otherwise not at all. A driver full-time at the deadline who is moved or sacked before the round is scored is still charged as a full-timer. A driver called to the round who holds no seat in the division by the deadline (sacked, released or moved to another division) keeps their record and their answers, which `/attendance answers` still lists, and is not charged for the round. A recalculation of a round (an amendment, `/attendance sync`, a changed penalty, a points amendment) charges the same drivers the same way, **whatever seat they hold now**: a driver moved to Reserve, sacked or moved to another division since has the round corrected with everyone else, the pardons it carries included, and a driver promoted since is not charged for a round they sat out as a reserve. A sanction already applied stays, and so does the mark beside it on the sheet.
>
> **Only a driver with a confirmed placement can answer.** Anybody else pressing a button is told they are not a member of the division and nothing is recorded — a driver still waiting on `/season placements-review`, a driver of another division, or someone with no driver profile at all, such as a league manager who does not race. Who can see a check-in channel in the first place is yours to set with Discord's own channel permissions; the bot does not manage them, so restrict the channel to the division's role if you would rather nobody else could press anything.

> **A round's check-in messages come down a day after the round.** 24 hours after a round's scheduled start, its call, its reminder and its reserve-distribution message are deleted from the check-in channel — the same moment as whichever of its forecasts still stands, each from the channel it was posted in, even if the division's check-in channel has been changed since. Posting another round's call deletes nothing, so two rounds of one division close together — a Saturday and Sunday double-header on the 5-day default — have both calls standing in the channel for a while, each answerable until its own deadline. If the bot is switched off when that day runs out, it takes them down as soon as it starts again. A deletion Discord refuses stops the queue, and one a league admin discards is named, for you to delete by hand. The answers are kept in the attendance record whatever becomes of the messages, and the attendance sheet carries what they cost. The last job of that clean-up, which marks the round's check-in over, cannot be discarded, since without it the next restart would delete every answer of the round; nor can the placing of the reserves at the deadline, without which they would never be placed, or, without reserves, the closing of the check-in, without which it would never be closed. Discard on either is refused, saying so: put right what stopped it and press Retry. A round that ended cancelled because every session was entered as not held has its messages taken down at the same moment; a round called off has its call taken down when it is cancelled. A division or a season cancelled takes down whatever call still stands in it at once, except one left there by a take-down a league admin discarded when its own round was cancelled, which stays for you to delete by hand.

> **The three lead times below also decide how late a season can be approved.** A season holding a round whose notice, last notice or deadline has already passed is named in `/season placements-review`, which then offers no Approve button — a first round three days away cannot honour a five-day notice. See [Approving](#approving--the-button-in-season-placements-review).

#### `/attendance channel rsvp` — Set the RSVP notice channel for a division
*Access: League manager · Attendance module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where check-in calls are posted. The bot needs View Channel, Send Messages, Embed Links and Read Message History there, and Attach Files where the call is drawn with a picture. A channel lacking any is refused |

#### `/attendance channel attendance` — Set the attendance logging channel for a division
*Access: League manager · Attendance module required*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `name` | String | ✅ | Division name |
| `channel` | Channel | ✅ | Channel where the attendance sheet is posted. The bot needs View Channel, Send Messages and Read Message History there, and Attach Files where the sheet is drawn as a picture. A channel lacking any is refused |

Both are required for every division while the attendance module is enabled: approval is refused until each division has both. Each acts on the season being built or raced, pending completion included, so a channel deleted before the season completes can be repaired. Each is refused while the module is off (`❌ The Attendance module is not enabled.`), for a channel already doing another job, for the channel the division already has, and for a channel where the bot lacks a permission it needs. Like every division channel command each is a change on the queue that runs past a stopped job, so a check-in call or sheet stopped for want of its channel is put right by setting it and pressing Retry — see [`/division lineup-channel`](#division-lineup-channel--set-the-lineup-posting-channel-for-a-division).

> **Each setting below is a change on the queue,** acknowledged at once and updated with the reply it has always given; the rules below are judged again when its turn comes. **Each is recorded with the value it replaced.** A change made with an `/attendance config` command is written to the log channel and to the audit record, each giving the new value and the old. Setting the value a setting already holds changes nothing: the bot says so, writes nothing, and the log channel records that nothing changed.

#### `/attendance config rsvp-notice` — Set the RSVP notice lead time
*Access: League manager · Until the season's placements are confirmed*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `days` | Integer | ✅ | Days before the race to send the first RSVP notice (≥ 1) |

#### `/attendance config rsvp-last-notice` — Set the last RSVP reminder
*Access: League manager · Until the season's placements are confirmed*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `hours` | Integer | ✅ | Hours before the race for the last reminder (`0` to disable) |

#### `/attendance config rsvp-deadline` — Set the RSVP deadline
*Access: League manager · Until the season's placements are confirmed*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `hours` | Integer | ✅ | Hours before the race when RSVPs close |

#### `/attendance config no-rsvp-penalty` — Set the no-RSVP penalty
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `points` | Integer | ✅ | Points applied when a driver fails to submit any RSVP response (≥ 0) |

#### `/attendance config absent-penalty` — Set the absent penalty
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `points` | Integer | ✅ | Points applied when a NO_RSVP, TENTATIVE, or DECLINED driver does not appear in results (≥ 0). Stacks with the no-RSVP penalty for NO_RSVP drivers. |

#### `/attendance config no-show-penalty` — Set the no-show penalty
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `points` | Integer | ✅ | Points applied when a driver RSVPs **ACCEPTED** but does not appear in session results (≥ 0) |

**Changing a penalty mid-season recalculates the whole season.** While a season is running, a new value for any of the three penalties reaches every round whose penalties have been approved, in every division, exactly as `/attendance sync` from each division's first such round would: the figures are recalculated in the same save as the value, each division's sheet is posted again, and any driver the new value takes over a limit is sanctioned once, at the division's latest round, unless that division's last round has been approved (see [`/attendance sync`](#attendance-sync--recalculate-a-divisions-attendance-and-apply-any-sanction-still-owed)). A sanction already applied is never undone by lowering a penalty. **The command asks first** where it would recalculate: a private panel opens *"Changing the no-show penalty to 4 recalculates the season and would sanction:"*, naming each driver the new value would sanction, with their points, the limit and the sanction, a move to Reserve naming the division (*"- @driver (name) — 7 points, limit 6: the change moves them to Reserve in Pro."*), or ending *"and would sanction nobody."* A panel too long for one message is sent as several, the buttons on the last. **⚖️ Change the penalty** carries the change out, closing the panel reading "✅ Confirmed. The outcome follows."; **Keep it**, which closes it reading "↩️ Kept. Nothing was done from this confirmation.", and a panel left to lapse, which says that nothing was done from it and to run the command again if it is still needed, change nothing, and each is recorded in the log channel. The panel is advisory: the change judges again as it runs. The change is refused, with nothing changed, wherever the sync would be: while a round's results are being amended in a division it recalculates, or where a channel it posts to cannot be reached or lacks a permission it needs, Attach Files for a picture included. The reply says the attendance was recalculated and names the divisions; a sanction that cannot be applied is reported as the sync reports it, ending with the `/attendance sync` command to run once the cause is put right. With no season running, or no round approved yet, only the value is saved, with no panel. A sheet drawn with notices is listed beneath the reply, under **⚠️ Image notices**, as `/attendance sync` lists it.

#### `/attendance config autoreserve` — Set the auto-reserve threshold
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `points` | Integer | ✅ | Cumulative attendance-penalty threshold that triggers auto-reserve. Use `0` to disable. |

When a driver's cumulative attendance-penalty total reaches this value they are automatically moved from their current full-time seat to the reserve team of their division — one move, as `/driver move` makes it: their team role is swapped for the Reserve team's and the lineup is posted once. The move is made when a change is approved, and the approval says so beforehand (see the penalty review's warning). A value other than `0` is refused while the Reserve team has no role: *"❌ Cannot set auto-reserve while the Reserve team has no role. Give it one first (`/team modify team:Reserve`)."* **At a division's last round nobody is moved**: a driver with no race left there has nothing to be moved from, and the attendance sheet, where it is drawn as a picture, still marks the limit as reached.

> **Limitation:** Cannot be set to a non-zero value while auto-sack is active. Disable auto-sack first (`/attendance config autosack 0`). The two features are mutually exclusive.

---

#### `/attendance config autosack` — Set the auto-sack threshold
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `points` | Integer | ✅ | Cumulative attendance-penalty threshold that triggers auto-sack. Use `0` to disable. |

When a driver's cumulative attendance-penalty total in a division reaches this value they are automatically removed from **every seat in every division** and lose their driver role — whichever division's points carried them over, except at a division's last round, where nobody is sacked, even a driver who races on in another division. A driver in the Reserve team of a division is sacked through it as any other is, and so is one already moved to Reserve whose total stands at or over a limit set or raised after their move, though they earned no further point. Every driver is judged on the total the sheet shows, their latest up to the round judged, whether or not they raced that round: a reserve who sat out the round, or whom a correction to an earlier round took to the limit, is sacked as if they had raced it. The sacked reserve's card in the verdicts channel reads *"@driver (Name) has reached the N attendance point limit in order to be removed from all driving seats. Therefore, they have been removed from all driving seats effective immediately."*, and names no full-time seat; a full-time driver's card keeps its text. The latest attendance sheet of each of those divisions is posted again. A driver whose placement is not yet confirmed is not judged, warned or sacked, whatever their total. A league wanting a driver dropped to reserve only in the division where they missed rounds should use `/attendance config autoreserve` instead; the reply to setting a threshold says so.

**A driver the bot sacked and you seat again has their total set.** When the placement that seats them again is confirmed in the division the sack came through (by `/season placements-review`'s confirmation, `/driver assign` confirmed at once, a confirmed line of `/driver assign-bulk`, or `/driver move` into the division, a Reserve seat included), their total there becomes the lower of the total the sheet showed and the auto-sack limit then set, less one: on 7 with a limit of 6, they come back on 5. The points of every round raced before the placement, approved before it or after, count within that figure and never take them past it; only rounds raced after it add to it, and recalculating an earlier round keeps the total within it. The placement's line in the log channel states the figure set beneath it, and the audit trail records it. A driver removed with `/driver sack`, or seated again in another division only, keeps their total, and where the limit is off or attendance is off at that moment nothing is set.

> **Limitation:** Cannot be set to a non-zero value while auto-reserve is active. Disable auto-reserve first (`/attendance config autoreserve 0`). The two features are mutually exclusive.

---

#### `/attendance config show` — View the current attendance configuration
*Access: League manager*

No parameters. Displays the full attendance configuration for this server as an ephemeral message, including:

- **Timing** — RSVP notice days, last-reminder hours, and RSVP deadline hours
- **Penalties** — No-RSVP penalty, absent penalty (NO_RSVP/TENTATIVE/DECLINED + absent), and no-show penalty (ACCEPTED + absent)
- **Auto-actions** — Auto-reserve threshold and auto-sack threshold (both shown as `disabled` when set to `0`)

---

#### A long sheet arrives as several messages

A text sheet too long for one Discord message is posted as several, in order, with nothing cut and no driver's line divided. The next sheet takes down every one of them once it is up. Where Discord refuses one of the new messages, those already sent are taken down before it is tried again.

---

#### A sanction stays on the sheet

A driver the bot moves to the Reserve team or removes from every seat keeps a row on the division's attendance sheet, marked beside their name — `Moved to Reserve` or `Sacked`, in the sanction column of the drawn sheet. **The mark is on every later sheet of the division, the final sheet of the season included**, and not only the one posted with the sanction, until the driver is seated again in that division: a full-time seat there clears `Moved to Reserve`, and any seat there, Reserve included, clears `Sacked`. A driver moved to Reserve and then sacked, through this division or another, reads `Sacked` while they hold no seat in the division, and `Moved to Reserve` again once seated in its Reserve team, until they hold a full-time seat. A seat in another division clears nothing, and a placement not yet confirmed counts as no seat. A driver sanctioned, seated again and then taken out of the seat by hand shows the old mark again; the bot records the sanction applied and no more. A driver the bot sacked and who is seated again shows, from the next sheet, the total set at their return (see `/attendance config autosack`).

---

#### When a sanction does not apply

Every driver over a threshold is attempted, and nothing already applied is undone. After a penalty review, an amendment or a points amendment, each driver's sanction is carried out on the queue: its save, then, except for a test driver, who holds no roles, the change of the driver's roles, each a job of its own, an autoreserve being checked first, by a job of its own, that the driver can be moved; its announcement is a job of its own too. A sanction that does not apply — the division has no Reserve team, or the bot could not change a driver's roles — **stops the queue**, the drivers after it waiting, until it goes through on a retry or a league admin discards it. A refused role change stops it with the sanction already saved and its announcement waiting: a retry changes the roles and posts the announcement, without sanctioning the driver again. The roles are changed even if attendance has been turned off meanwhile. The log channel names the driver, the sanction and the reason, and no `/attendance sync` command while the bot is still trying it, since a sync would apply what the retry applies. A retry applies only what is owed: a driver already sacked is not sacked again, nor one already moved to the Reserve team moved there again. Once a league admin discards a sanction, the others go ahead, and the approval's own `Incomplete` log line (`PENALTY_REVIEW_APPROVED`, `RESULT_AMENDED` or `/results amend review`) names each driver and sanction not applied, the reason being in the stop notice, and the manager who approved the penalty review, the amendment or the points change is told the same in their reply, instead of a plain success; both end with the `/attendance sync` command to run once the cause is repaired, naming the round the change concerned and never the division's last round, which a sync applies nothing at; where the season is pending completion, and a sync is refused, they say to amend the round again instead. An autoreserve whose check was discarded is left unapplied and named the same way. A sanction whose role change was discarded is named as applied but with its roles still to change by hand, the roles to take from the driver and to give them listed in the line and in your reply; the announcement still posts, and the sync will not offer it again. A sanction that took effect but whose announcement was discarded is named as applied but not announced, and a lineup that could not be redrawn is named, to be posted with the next change to that division's drivers. The sanctions come after the attendance sheet, so a sheet stopped on a failure holds them back until it is cleared: they are delayed, never skipped. A discarded job that works out who is owed a sanction is named the same way. Run by `/attendance sync`, one driver's sanction failing still never stops the next, nor the recalculation, nor the queue: the sync finishes, its reply lists what is still not applied, and the log channel gets one `/attendance sync | Incomplete` entry naming each driver, sanction and reason, ending with the `/attendance sync` command to run again. A role change Discord refuses leaves the sanction applied.

> **If the round's attendance could not be recorded, the sanctions do not run at all.** The thresholds are read from the totals that recording writes, so a driver could otherwise be sacked on a number the bot already knows is wrong. After a penalty review the record is saved with the penalties, so one that fails fails the approval whole: nothing is changed, the queue stops at that job, and the sanctions are never reached. `/attendance sync` still recalculates a round's record where something else went wrong in its scoring. A sheet or announcement that failed to post does not make the record wrong, so it does not skip the sanctions, though while it is stopped on the queue it delays them.

---

#### `/attendance sync` — Recalculate a division's attendance and apply any sanction still owed
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | ✅ | Division name |
| `round` | Integer | ✅ | Round number to recalculate from. Every round after it whose penalties are approved follows. |

It is a change on the queue: you are told at once that it is under way, and that message is updated with the reply. The attendance of the round you name and of every later round whose penalties have been approved is recalculated from their results, and any auto-reserve or auto-sack still owed is applied, in one save that lands whole or not at all. The sanctions are judged at the round you name: **naming the division's last round applies none**, and naming an earlier round applies what is owed at the latest approved round before the last, a discarded sanction included, however many rounds have been approved since. A driver who first reaches a limit at the last round is never sanctioned. Earlier rounds are left alone. Each round recalculated charges the drivers it charged, by the seat each held for it, whatever seat they hold now: a driver moved to Reserve, sacked or moved away since is recalculated with the rest. The posts then follow as jobs of the same change: the banner heading the sanctions and the verdict announcing each in the verdicts channel as usual, each lineup a sanction touches, and the attendance sheet of the latest of those rounds with that of each other division a sack reached. One Discord refuses stops the queue and is tried again, and after a restart or a stop the posts are finished without the recalculation being made twice. A sanction that fails never stops the others. The reply lists what was applied and anything still not applied, and the run is written to the log channel as one `/attendance sync` entry, `Success` or `Incomplete`.

An attendance sheet whose picture could not be drawn is still posted, as text, or drawn without the part that failed (the flags of the round headings), and the log channel says so, naming the division and what fell back. The reply ends, after the sanctions applied and not applied, with **⚠️ Image notices**, listing each banner, verdict card, lineup and sheet it drew with notices, each with a *see them in the log* link. A sheet whose rounds or seats cannot be read is not posted at all: the sheet already in the channel stays as it is and the queue stops, so a good sheet is never replaced by an empty one. Press Retry once the cause is put right.

It is safe to run more than once: a driver already sacked is not sacked again, nor one already moved to the Reserve team moved there again, nor announced again, so a second run applies only what the first did not.

> **Limitation:** Available only while the season is ongoing, and only for a round whose penalties have been approved. It is refused, with nothing changed, if a channel it would post to cannot be reached, and while a round of the division has a `/results rounds amend` open — it would recalculate from corrections nobody has approved yet.

#### `/attendance post-check-in` — Post a round's check-in call by hand
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | ✅ | Division name |
| `round` | Integer | ✅ | Round number whose check-in call is missing |

Posts the check-in call for the round you name, exactly as the scheduled call would have posted it, and opens the round's attendance records with it. It is acknowledged as under way; the acknowledgement is updated with whether a call is now standing once the queue has run it — not merely that the command was accepted — and the run is written to the log channel either way. The call's picture, where it was drawn with notices, is listed beneath that reply, under **⚠️ Image notices**, with a *see them in the log* link and its notices.

**This is a last resort.** A round whose check-in call never went out opens no attendance records, so it is afterwards recorded as perfect attendance for the whole division. This is how you repair that. If you find yourself reaching for it routinely, something is failing that has not been fixed — the log channel entry for the failed call says what.

> **Limitation:** Available only while the season is ongoing. It is refused, with nothing changed, if the round is cancelled or its check-in is already over (closed at its deadline, given up, or taken down a day after the round), if a check-in call for it is **already standing**, if the call is **not yet due**, or if the check-in **deadline has passed**.
>
> **If the scheduled call posts while you are running this**, nothing is posted on top of it and the reply says so. A round is never left carrying two calls — the second would leave the first still answerable but tracked by nothing, so those answers would be lost and its buttons never closed at the deadline.
>
> The last three are deliberate. Before the call is due the scheduled one is still coming, and posting early would override the notice period you set with `/attendance config rsvp-notice`. After the deadline a call arrives with its buttons already locked, so nobody could answer it — and if you have set the deadline to `0` to disable it, the race itself is the cut-off, so you cannot post a call for a round already under way or run. And a call already standing is never replaced — [amend the round](#round-amend--amend-a-round-in-the-active-season) instead, which posts the call again and carries every answer already given across.

#### `/attendance answers` — How each driver answered a round's check-in
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | ✅ | Division name |
| `round` | Integer | ✅ | Round number whose check-in answers to show |

For settling a dispute ("I did accept!"). Lists, for each driver who pressed a button of the round's check-in call, in the order of their first press: the driver, the answer standing, and **every press in the order it was made**, each with its date and time. A driver who answered tentative and then declined shows both. A press the bot refused is listed too and marked as refused, with the reason: *the deadline had passed*, *already accepted and the deadline had passed* (a reserve who accepted is locked at the deadline), *the round had started* (each with the moment it was judged against), or *already their answer* (a press repeating the answer held). Drivers who hold a record for the round but never pressed a button come last, under **Never answered**. Answers set with [`/attendance test rsvp`](#attendance-test-rsvp--bulk-set-rsvp-statuses) are listed too, each at the time the form was read.

The reply is seen by you alone, in as many messages as the list needs, and nothing is written to the log channel. It answers at once, whether or not the queue is busy.

> **Limitation:** Available only while the season is running, from its placements being confirmed until it ends, pending completion included; a completed season's answers are not looked up. It is refused, with nothing changed, while the attendance module is off, where there is no running season, and where the division or the round is not found. A round whose call was never posted, or was given up, has no answers: the reply says no check-in was recorded for it. A cancelled round's answers are kept and listed.
>
> **Not every press is kept.** A press refused because the driver is not a member of the division, the round is cancelled, the call is closed or the module is off adds nothing, and neither does a press by a driver with no attendance record for the round (placed in the division after the call went out, and not yet answered), who is given none.

#### `/attendance test rsvp` — Bulk-set RSVP statuses
*Access: League admin · Requires test mode active · Attendance module*

Opens a modal for setting the RSVP status of any driver called to the division's currently open check-in, test drivers and real ones alike, so a check-in can be driven to a known state without waiting on button presses. The check-in call is redrawn once after the entries are applied, as a job of the queue. It is a tool of [test mode](#test-mode-commands), like the commands there: refused first while test mode is off, then while the attendance module is off. Both are checked again when the form is submitted, with the check-in call it was opened on: if test mode or the module was switched off while the form was open, or the call it was opened on is no longer the division's open one (taken down, posted afresh, or past its deadline with the next call open), nothing is set and you are told why.

The form takes one entry per line, `<@driver>, status`, a mention and then *accept*, *tentative* or *decline* (`<@900000001>, accept`). A line that is not a mention (a bare ID among them), names a driver with no profile or no attendance record for the round, or gives a status it cannot read is reported as such and passed over, and the other lines are still applied. The reply lists each applied line as it was typed. The acknowledgement reads *"⏳ Setting 2 test RSVP answer(s) on the check-in call of **Pro**. …"*.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `division` | String | ✅ | Division name; the division must be in the ongoing season and have an open RSVP. Where two calls stand, as in a double-header, it takes the one still open |

---

### Image Module

The image module posts bot output as generated PNGs instead of text, by filling pre-prepared SVG templates. Enable it with `/module enable images`.

> **Setting it up for the first time?** This section is the reference — every command, in its own right. For the order to do them in, from a fresh clone to an approved season, follow [Configuring the image module](docs/how-to/configuring-the-image-module.md).

**Prerequisite:** the machine running the bot must carry **Inkscape**, which converts the filled SVG to PNG. No Python dependency installs it — it is a separate program. Its absence is fatal to the whole module and is reported at `/season placements-review`, at `/images config view` and by every `/images test` command. If Inkscape is installed somewhere unusual, set the `INKSCAPE` environment variable to the executable's full path.

`lxml` and `fontTools` are ordinary Python dependencies and are already in `requirements.txt`.

**What the files are called.** Every picture is named for what it shows rather than for the template that drew it, so a folder of them saved off Discord still makes sense: `season1_division1_round10_standings_drivers.png`, `season1_division1_round10_feature_qualifying_results.png`, `season1_division1_lineup.png`. The division is named by its tier where the graphic knows it and by its name otherwise (`season1_elite_calendar.png`); the season or round is left out where there is none, and the lineup and calendar carry no round because they stand for the whole season. `/images test` names its output the same way.

**A batch of pictures announces itself.** Drawing takes a few seconds per picture, and some jobs draw a run of them — `/season placements-review` draws a lineup and a calendar per division, and closing a penalty review redraws every session's results, both championships, one verdict per penalty and the attendance sheet, and approving a season draws every lineup, calendar, opening classification and sheet. A short message saying the pictures are being drawn is posted before the batch starts and deleted once it has finished. Where the change is carried out on the queue, as approving a season is, posting the message and deleting it are jobs like any other: one Discord refuses stops the queue until it is retried or discarded, and the reply names one discarded. It goes to the channel you gave the command in — the bot interaction channel for a command you type, the round's results channel for the button presses that drive the results flow — and never to the channels the pictures themselves land in. Nothing is lost when it disappears: a fault is reported to you and to the log channel in its own right.

**A driver is drawn under their display name, cleaned.** A picture cannot mention anybody, so each driver is drawn under the display name of their Discord account on the server. Any emoji, Discord formatting, role mention, `@everyone` or `@here` in it is left out, because a picture cannot show them the way a message does: `Marco 🏎️ Racer` is drawn `Marco Racer`, and `_Marco_` is drawn `Marco`. A display name that is nothing but those falls back to the name they signed up under, then their username, then their user ID. Names you type yourself, a division's or a team's, are refused instead when they hold any of these, since you can pick another.

#### `/images config toggle` — Choose image or text, per kind of output
*Access: League manager*

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `aspect` | Choice | ✅ | **Calendar**, **Lineup**, **Session results**, **Standings**, **Attendance sheet**, **Check-in call**, **Weather forecasts**, **Verdicts**, or **Verdict banner** |

Flips that aspect between a generated image and the text the bot has always posted. All nine start disabled the first time the module is switched on; switching it on again keeps each as you left it. It is a **toggle**: run it on an aspect that is off and it comes on, run it again and it goes back to text.

**Switching one on checks its drawings first.** If any drawing that aspect needs is missing or unusable, the command is **refused** — it names each fault, and the aspect stays off. That is deliberate: an aspect switched on over a broken drawing posts text where your league expects a picture, and it withholds your season's approval besides. Switching an aspect **off** is never refused, whatever state its drawings are in: text needs no drawing, so you can always retreat to it.

**Switching one on checks its channels too.** Every channel the output posts to that is set must be on the server and give the bot every permission its use needs there, Attach Files included, counting the output as a picture: the division's lineup channel for the lineup, its calendar channel for the calendar, the bot command channel for both of those, and each other output's channels as its module's commands set out. Where one is gone or lacks a permission the command is **refused** — *"⛔ **Lineup** image output was **not** switched on — channels it posts to cannot take it:"* — with a line for each channel naming it, what it serves and what it lacks (*"no longer on the server"* where it is gone), and saying to give the bot those permissions or set those channels again, then run `/images config toggle` again. The output is still posted as text, and a channel an output left as text posts to is never judged. The channels of a module that is off, of a cancelled division and of a finished season are passed over. Where the bot cannot tell, nothing changes and the reply says to run the command again.

**Switching an output off can be done while the module is off.** Switching one on cannot: the command is refused until `/module enable images` has run. Switching off judges no drawing and no channel. `nationality-toggle` can be used while the module is off too, in either direction, subject to its season lock.

**A broken drawing only blocks a season if the output that draws it is on.** `/season placements-review` and approval apply the same rule — a fault under a switched-off output is shown as a ⚠️ warning and stops nothing, because nothing would ever post it. Fix it before you switch that output on; the review names it either way so it does not catch you out later.

The choice names above are exactly the names `/images config view` and `/season placements-review` print for the nine aspects, so a `❌` row in either report can hand you the command with the choice already named.

> **All nine aspects post live.** Enabling one changes what the bot posts from its next posting onwards.
>
> **A picture Discord refuses is handled by what it is.** A refused lineup, session results or standings picture — the opening and final classifications included — is replaced by its text in the same try, and nothing stops. A refused calendar, attendance sheet or forecast picture stops the change queue, and its next try posts the text. Either way the new message is posted before the old one is deleted. For a calendar, a lineup, an attendance sheet, a results table, a forecast or a standings picture, that deletion is a job of its own on the change queue, one for each message replaced.
>
> **`standings` posts two messages where the text posts one** — the driver standings first, the
> constructor standings after, each posted as a picture with no message text. Either
> championship can fail on its own, in which case that one alone is posted as text, headed as the text
> form is, and the other keeps its picture.
>
> **A season is bracketed by two more postings.** When you approve a season, each division's
> standings channel gets an **opening classification** — every driver and every team on zero, with
> the season's calendar of rounds drawn empty beside them — and its attendance channel gets an
> opening sheet. When the season completes, both channels get a **final** one. Neither carries any
> message text: the sheet itself says which occasion it is. They post whether or not the images
> module is on — with it off, or where a template will not draw, you get the textual tables headed
> `Opening Classification` or `Final Classification` instead. With
> [`/results standings keep`](#results-standings-keep--keep-every-rounds-standings-or-only-the-latest)
> set to **Only the latest**, Round 1's standings replace the opening classification; the final
> classification is never replaced. A cancellation in a division with no round raced posts the
> opening classification again, and in one with no round scored the opening sheet, with the
> cancelled rounds marked, and deletes the earlier one.
>
> **Every tie the championship cannot settle is settled the same way.** Two entries level on
> points, on the countback and on participation are placed alphabetically by team — the reserves
> after every named team, and a driver holding no seat after them — then alphabetically by
> driver within the team, and finally by ascending Discord ID where two of them carry the same
> name. It is why a driver joining or leaving a division can never reorder two drivers who were
> already published. The opening grid is that order and nothing else, nothing having been scored
> yet for a classification to order it by.
>
> The opening attendance sheet takes
> the place of the division's live sheet, so the first round's sheet replaces it in the ordinary
> way; the final sheet is posted **beside** the last round's and both stay — it is the season's last
> word and nothing should be able to replace it. Neither standings posting is touched by
> `/results standings sync`, which walks the rounds, except that with only the latest kept the
> sync, like every posting of a round's standings, takes the opening classification down.
>
> If a division's sheet cannot be drawn or posted, the log channel says so. At approval and at
> completion, one that cannot be posted stops the queue until it is retried, and once discarded is
> named in your reply; a completion over a discarded one reads `Incomplete`.
>
> With `calendar` on (and the images module enabled), a division's calendar is posted as a generated image at season approval, by `/division calendar-sync` and when a round is amended or cancelled, and `/season placements-review` shows you that image in place of its text calendar. With it off, the calendar is posted as text exactly as it always has been. If a calendar cannot be drawn — a template missing a field, a track with no image and no fallback — that division falls back to the text and you are told why in the log channel, with what puts it right (`/division calendar-sync` is the exception: it is refused with the reason, posts nothing, and leaves the calendar already posted where it is): fix the calendar template, then run `/division calendar-sync` while the season is still being raced, or, where the fault is in the bot or Inkscape is not installed, what is set out below for them. The other divisions are still posted as images. A calendar drawn with notices is named in the reply of the command that drew it — season approval, `/division calendar-sync`, `/round amend` and the cancellations that repost it — under **⚠️ Image notices**, with a *see them in the log* link.
>
> With `lineup` on, a division's lineup channel carries a drawn graphic instead of the text embed, redrawn on every occasion the text was redrawn before: season approval, a driver being assigned, unassigned or sacked, and the attendance module's auto-reserve and auto-sack. `/team lineup` answers with the graphic too — its notices going to the log channel once per division, opening with you and the command, and told to you, privately, under **⚠️ Image notices** with a *see them in the log* link, whether or not you asked for the lineup `public`: the picture's post carries nothing but the picture, and a drawing that fails gets the standard failure reply — and `/season placements-review` shows it *in place of* its text, so what you judge before approving is what your league will receive. The reserve distribution the attendance module does at each RSVP deadline does **not** redraw it — the graphic shows who is in which team for the season, not who is on the grid for one round.
>
> The new lineup, picture or text, is posted before the old message is deleted, and that deletion is a job of its own on the change queue, so a lineup that cannot be drawn leaves the one already posted where it is; that division falls back to text, and the log channel's line (*Lineup posted as text*) names the division and the problem, and says what puts it right: fix the lineup template; the picture is posted with the next change to the division's drivers, or, where the fault is in the bot or Inkscape is not installed, what is set out below for them. A lineup picture Discord refuses gets the same line, its problem being Discord's reason, and nothing to fix: the picture is posted with the next change to the division's drivers. A lineup's render notices are headed *Image render notices — lineup — Pro:*, once per division, the line opening with the member and the change it was written for. With the toggle off, the lineup behaves in every respect as it did before this feature.
>
> With `results` on, each session of a round is posted to the division's results channel as a drawn classification instead of the textual table. **The post carries no message text** — the picture draws the lifecycle label itself, and the heading and label are posted only where the table falls back to text. The graphic adds what text cannot carry: each team's badge, each driver's flag, and the fastest lap marked in colour rather than by a footnote, on whoever set it whether or not it scored the bonus. It carries no mention; the driver's name and the team's name stand in their place.
>
> It is redrawn on every occasion the table was reposted before: the first provisional posting, the penalty phase closing, the appeal phase closing, a resync by command, an approved amendment, and a points-configuration change that recalculates the round. Because an attachment cannot be added to a message already sent, each redraw posts a new message and deletes the old one — and only ever in that order, so a session that cannot be drawn leaves the results already posted where they are.
>
> **The two sanction columns fill as the round progresses.** At *Provisional Results* both are empty on every row; at *Post-Race Penalty Results* the penalty column is resolved; at *Final Results* both are. A template declaring `postrace_penalty_group` or `appeal_penalty_group` has that column's heading removed while the phase is still open, so the graphic never shows a heading over an empty column. Declaring neither keeps the heading, which is a fine choice too.
>
> A failure is confined to the one graphic: if one session cannot be drawn, the round's other sessions, the other divisions, and the standings posted alongside are all unaffected. The session that failed falls back to its textual table and the log channel says why, naming the round and division, the fault and what puts it right; a standings table and a verdict that cannot be drawn say the same. Where the fault is in the bot rather than in your template or artwork, the line names only the kind of fault, says its detail is in the host's log, and says what posts the picture once it is cleared; where Inkscape is not installed, it says the host must install it. A cancelled session keeps its textual notice whatever the toggle says, and the round's results *submission* channel stays textual throughout.
>
> With `attendance` on, a division's attendance sheet is posted to its attendance channel as a drawn table instead of the text list, redrawn and replaced on the same two occasions the text was: a round's post-race penalties being approved, and a round's attendance being recalculated after `/results rounds amend`. The graphic adds what text cannot carry — each driver's flag, their team's badge, and a column per round showing what that round cost them. **An empty cell means zero**: a round that counted nothing against a driver, whether it conferred none, was pardoned in full, or has not been run yet. The post carries no message text; where the sheet falls back to text, the heading returns.
>
> ⚠️ **A results, standings or attendance picture carries no text, so Discord's search cannot find it.** This is the trade switching those aspects **on** makes: searching your results, standings or attendance channel for "Round 8" will not turn up that round's pictures, and the only handle a search has is the attachment's filename. A table that cannot be drawn is posted as text, headed as the text form is, and that one can be searched. Leave the aspect off and the table is written instead.
>
> **A driver closing on the limit is marked.** If you have set `/attendance config autoreserve` or `/attendance config autosack`, the sheet draws a wash behind the total of anyone near it: **amber** for a driver **within two points** of the limit, **red** for a driver who has **reached** it. The two are drawn at the same weight and told apart by colour, so a warning reads as a warning and not as a fainter version of the sanction. A total of zero is never marked, however low you set the limit. The two marks are artwork like any other — `attendance_limit_near.svg` and `attendance_limit_reached.svg` in `resources/league/markers` — so you can redraw them, and a fully transparent file suppresses one. Set no limit and nothing is marked. A driver the bot has moved to Reserve or sacked is told apart from one merely closing on the limit by the words in the sanction column, `Moved to Reserve` or `Sacked`, which stay on every later sheet (see *A sanction stays on the sheet*).
>
> **A driver holding no seat reads `Unseated`.** A driver who has points but no confirmed seat in the division — one sacked, say, or one whose placement is not yet confirmed — is drawn on the sheet with the team name `Unseated` and the fallback badge of your team folder, and nothing is reported for it. Only a seat in the division of the sheet counts. The drivers' standings draw such a driver the same way. The sheet's rows and its team names are read from the same seats, so if the bot cannot read the division's seats at all, the sheet is not posted: the one already in the channel stays as it is and the queue stops for a retry.
>
> **The sheet shows one limit, because you can only have one.** Auto-reserve and auto-sack refuse each other, so the sheet carries a single plate that names whichever you set — `RESERVE AT 5`, `SACKED AT 8` — and the marks are measured against that same number. With neither set the plate leaves the picture entirely rather than standing there empty.
>
> The replacement is always posted *before* the old one is deleted, so a sheet that cannot be drawn leaves the one already posted where it is; that division falls back to text and the log channel says why. **A sheet that cannot be drawn never delays a sanction** — auto-reserve and auto-sack are enforced and announced exactly as they would be with the images module switched off.
>
> With `rsvp` on, a check-in call carries a graphic naming the round, its sessions, its date and the moment check-in closes. The **grand prix** takes the headline and the **circuit** the line beneath it — Emilia Romagna Grand Prix over Autodromo Internazionale Enzo e Dino Ferrari — and the country is shown as its flag rather than written out beside it. A mystery round reads "Mystery Grand Prix" over "Mystery", and takes the mystery flag and map. **Everything else about the call is unchanged** — the same role mention, the same embed, the same roster, the same three buttons. The picture is drawn when the call is posted and is not redrawn when someone answers: it deliberately carries no driver, no team and no RSVP status, so it stays true no matter how many people answer. If it cannot be drawn when the call is posted, the call is posted without it and nothing else changes. The one thing that redraws it is a change of `/images config time-zone`, `time-format` or `date-format`, which draws the picture of every call standing again on its own message, buttons and answers untouched, while `rsvp` is on, the calls of a completed or cancelled season being left as they are; if it cannot be drawn, the old picture stays and the log says so.
>
> **Both attendance templates are checked before a season depends on them.** With `attendance` on, a driver assignment that would push a division past the rows your sheet template declares is **refused**, and the driver is not assigned — enlarge the template first. `/season placements-review` warns you where your sheet template draws fewer round columns than your longest division holds, or your check-in template names fewer sessions than a sprint round runs; both are warnings and neither blocks approval, because which division and which round are actually drawn is decided later.
>
> With `weather` on, all three forecast phases are posted to a division's forecast channel as pictures instead of text, on a message carrying the division role mention and nothing besides. The heading the text carried is gone; the graphic says which phase it stands for in words. The **grand prix** takes the headline and the **circuit** the line beneath it, as on the check-in call, and the country is shown as its flag rather than written out beside it. It adds an icon for the type of weather drawn for each session and one for every concrete weather within it, in place of the emoji the text used, and it carries the likelihood of rain on all three phases though only the phase 1 message ever printed it.
>
> **The chain of postings is unchanged.** Phase 2's posting deletes phase 1's message and phase 3's deletes phase 2's, exactly as before — and the replacement is always posted *before* the old one is deleted, so a forecast that cannot be drawn leaves the standing one where it is. The old forecast's deletion is a job on the change queue: one Discord refuses stops the queue until it is retried, the earlier forecast standing meanwhile; a forecast Discord refuses stops the queue and is tried again as text. That phase falls back to text and the log channel says why. The manner of a message is no part of the chain: a phase that fell back to text is superseded by a phase posted as a picture, and the reverse, without either noticing.
>
> A **mystery round** posts its notice as a picture too, carrying the heading fields alone — no track, no session, no forecast — and no role mention, as its textual notice carries none. Nothing at all is posted at the phase 2 and phase 3 horizons for such a round. The notice posted when an amendment invalidates a round's forecasts stays text whatever the toggle says.
>
> **A forecast that cannot be drawn never delays a draw.** Every random draw, every stored phase result and every calculation-log entry happens exactly as it would with the images module switched off; the picture is made afterwards, from what was stored.
>
> **Six weather templates, and each is checked before a season depends on it.** Phases 2 and 3 are drawn from two files apiece — one for sprint rounds, one for every other format — chosen by the round's format and by nothing else. Each must declare at least as much as the formats it serves can demand: four sessions for a sprint file and two for a plain one, and for phase 3, three weather slots per session on the sprint file and four on the plain one. Declaring **fewer is refused the moment you name the file**, naming what it declares and what it needs; declaring more is fine, and the surplus is simply removed when a round does not fill it. `/season placements-review` names any weather template that falls short — which phase, and whether it is the sprint file, the plain file or the mystery notice — and approval is refused while one stands.
>
> **A forecast must name the grand prix; naming the circuit is your option.** A weather drawing that carries `track_name` but no `race_name` is refused when you name the file and again at `/season placements-review`. The grand prix is what identifies a round — a circuit hosting two of them in one season identifies neither — so that is the field the bot insists on. Add `race_name` and the file is accepted; keep `track_name` as well if you want both names, as the shipped files do.
>
> **`verdicts` replaces the announcement, keeping only the mention.** When the toggle is on, every verdict your stewards issue — a post-race penalty, an appeal correction, and the sacking or reserve move the bot enforces itself for attendance — is posted to the division's verdicts channel as a picture. The message beside it carries the driver's mention and nothing else: the heading, the sanction, the description and the justification are all on the canvas, and the driver's name stands there in place of a mention. The graphic adds the driver's flag and the team's badge, which the text announcement never carried.
>
> One template serves all three kinds; they differ only in the text on the stage, session and `verdict_kind` fields. A verdict of an **attendance sanction** concerns the round as a whole, so its session field reads "Round", and it names no team, so the team fields come off the picture — wrap them in a `_group` if your template draws a label above them, so the label leaves with them. `verdict_kind` is an optional field for a footer naming the kind of card: "Attendance Sanction" on a sanction, "Stewards' Verdict" on a penalty or a correction, drawn in that casing. A template without it draws all the same. A round of the mystery format reads "Mystery Grand Prix".
>
> **A verdict is never edited.** Its picture is drawn once, when it is posted, and an appeal that overturns a penalty is announced as a verdict of its own standing beside the first, which remains a true record of what was decided when it was decided. Only two things take a verdict down: amending its round, which announces it afresh, and disabling the results module mid-season, which removes it.
>
> **A verdict that cannot be drawn never delays a sanction.** The review is finalised and the sanction enforced exactly as they would be with the images module switched off; the picture is made afterwards. A failed render posts that one verdict as text and leaves every other verdict of the same review, and of every other division, untouched. An attendance **pardon** is no verdict: it stays a log-channel record whatever the toggle says.
>
> **`verdict_banner` chooses whether the header above a batch of verdicts is drawn or written.** Every batch gets a header either way. With the toggle on, a review that applies penalties posts one banner to the division's verdicts channel before the first verdict, naming the season, the division and the round those decisions were taken on — and the grand prix and its flag where your track list holds a record for the round's circuit; a mystery round's banner reads `Mystery Grand Prix` under the mystery flag. A review that applies appeal corrections posts one of its own. With the toggle off, the same header is posted as plain text — `**Season 5 Premier Round 8**` — so you can always tell where one batch ends and the next begins.
>
> **A header only ever appears where something follows it.** A review you approve with nothing staged, and a round where nobody is penalised and nobody crosses an attendance threshold, post no header at all, drawn or written — you never get one standing over an empty channel.
>
> **It is a separate toggle from `verdicts`, on purpose.** You can have banners without verdict pictures, verdict pictures without banners, both, or neither — and a banner drawing that will not load can never stop a verdict being posted.
>
> **The banner names no session and no driver.** One review can sanction a qualifying entry and a race entry in the same breath, so a header naming one session would misname half the verdicts under it. The driver, the team and the sanction are all on the verdict picture itself.
>
> **A header that cannot be drawn never delays a verdict.** Where the toggle is on and the render fails, the bot posts the written heading instead, so the batch is still identified. Where even that cannot be sent after a penalty or appeals review or an amendment or a points amendment, the queue stops at the header, the verdicts or sanction cards waiting behind it, as it does for a verdict that could not be announced: repair the cause and press **Retry**, or have a league admin discard it, and what it would have headed goes out beneath none. A header raised by `/attendance sync` is on the queue as well, and stops it the same way.
>
> **Attendance sanctions are verdicts, and they get a header too.** The sackings and reserve moves the bot enforces itself are announced in the same channel, so they are headed like anything else. Where they were triggered by approving a penalty review, they fall under *that* approval's header rather than raising a second — you read one header over one run. Where they fire on a clean round with no penalties, they raise one of their own. After a points amendment, through `/attendance sync` or after a change to a mid-season attendance penalty, they go beneath the latest header recorded for the round they fall due at, where that is the last header standing in the verdicts channel, and raise one of their own where it is not, so that a card never sits beneath another round's header. The bot judges this from the headers it recorded: one deleted by hand still counts, and a message posted by hand is not seen. After an amendment, they go beneath the header the rebuild raises for the round they fall due at, the old header coming down; where the rebuild raises none for that round, the card raises a header of its own, so that it never reads as belonging to an earlier round, and the round may then show two headers, the old one standing over its earlier card.
>
> ⚠️ **A drawn banner carries no text, so Discord's search cannot find it.** This is the trade switching the toggle **on** makes: because the message body is empty, searching your verdicts channel for "Round 8" will not turn up that round's verdicts, and the only handle a search has is the attachment's filename, which the bot names `season5_division1_round8_verdict_banner.png`. Leave the toggle off and the header is written instead, which your league can search — you lose the picture, not the header.

#### `/images template <kind>` — Name the SVG file backing each image
*Access: League manager*

Sixteen subcommands, each taking a `filename` inside the configured template directory:

| Subcommand | Default filename |
|------------|------------------|
| `calendar` | `calendar_template.svg` |
| `lineup` | `lineup_template.svg` |
| `results-qualifying` | `results_qualifying_template.svg` |
| `results-race` | `results_race_template.svg` |
| `standings-drivers` | `standings_drivers_template.svg` |
| `standings-constructors` | `standings_constructors_template.svg` |
| `attendance` | `attendance_template.svg` |
| `rsvp` | `rsvp_template.svg` |
| `weather-p1` | `weather_p1_template.svg` |
| `weather-p2` | `weather_p2_template.svg` |
| `weather-p3` | `weather_p3_template.svg` |
| `weather-p2-sprint` | `weather_p2_sprint_template.svg` |
| `weather-p3-sprint` | `weather_p3_sprint_template.svg` |
| `weather-mystery` | `weather_mystery_template.svg` |
| `verdicts` | `verdicts_template.svg` |
| `verdict-banner` | `verdict_banner_template.svg` |

Qualifying and race results are drawn from separate templates, as are the driver and constructor standings, and the attendance sheet and check-in call — each pair shares too few columns to share a file. A sprint and a feature session of the same kind *do* share a template, distinguished by the session-name field alone. Weather phases 2 and 3 have separate sprint variants because a sprint round holds four sessions where every other format holds two.

These sit under `/images template` rather than `/images config` because Discord allows at most 25 subcommands per group.

Giving a template the filename it already holds changes nothing: the reply says so, nothing is written, and the log channel records that nothing changed. Every refusal comes first, so a filename that cannot be used is refused whatever it was.

> **The two standings templates and the attendance sheet name an occasion, not a round.** Where
> those three files used to carry a `round_number` field with the word `ROUND` drawn beside it as
> artwork, they now carry a single `classification_label` field holding the whole phrase — `After
> Round 10`, or `Opening Classification`, or `Final Classification`. A season publishes its
> classification on three occasions and they differ only in this phrase; drawn as artwork, the word
> could only ever say the middle one. It is **mandatory** on all three, and `round_number` is no
> longer a field of any of them.
>
> **If you drew your own copies of these three, rename the field before your next season.** Give the
> text element `id="classification_label"`, delete the `ROUND` lettering beside it, and give it room
> for a phrase rather than a two-digit number — `Opening Classification` is a good deal wider than
> `10`. `/images config template-directory` checks every file your switched-on outputs need at once and refuses the whole
> change if one of them still declares the old field, so you will be told rather than finding out at
> season approval. Every other template — results, check-in, weather, verdicts — keeps `round_number`
> exactly as it was; those are always about one round.

**The file is checked before it is stored.** The command refuses, and your existing filename stays in force, if the name does not end in `.svg`, if no such file is in the configured directory, if it will not parse as SVG, or if it is missing a field the image needs. You are told which of those it was — a malformed file is described in plain terms ("a comment contains a double hyphen at line 12"), never as a parser error. Nothing is written unless every check passes, so a refused command cannot leave the bot pointed at a file it can't use.

> **A picture of your own that your template links to must actually be there.** Anything the bot
> does not address — layers, background shapes, your league's crest sitting in a corner — is
> otherwise left alone, but a linked image is the one exception: if the file it points at is not
> on the machine, the drawing is **refused** and you are told which element and which file. The
> reason is that the converter says nothing at all about a link it cannot follow — it silently
> stamps a broken-image mark where your picture should be and reports success, so without this
> check the first you would know of it is your league looking at it. Point such an image at a path
> inside the bot's own folder; a path with no leading slash is read from there.

> **A blank declares the room it has, and nothing is ever cut to fit it.** Two properties on the text
> element say it: `inline-size` is how wide the blank may be, and `max-lines` how many lines it may
> take. Leave `max-lines` out and the blank takes one line. A value too long is broken at word
> boundaries up to that budget, then set in a smaller size until it fits — it is never trimmed and
> never ends in an ellipsis, because a circuit shortened to "Autodromo Enzo e Dino Ferra…" names no
> circuit and tells you nothing about which of your data or your drawing was at fault. Where a field
> has to drop below half the size your file asks for, the log channel names it.
>
> Lines are centred on the `y` you drew the blank at, so one that fits on a single line sits exactly
> where you put it — you can give an existing blank a width without moving anything else. Two things
> to watch when allowing a second line: the blank also needs a `line-height` (the bot refuses the file
> rather than guessing one), and **you must leave the vertical room yourself**, because the bot
> measures a blank against its own width and knows nothing of what you drew above or below it.
>
> A blank with no `inline-size` at all is unbounded: the bot has nothing to fit it to, and a long
> value will run across whatever stands beside it. Prose blanks — a steward's description and
> justification — work differently and are described in
> [resources/defaults/templates/README.md](resources/defaults/templates/README.md).

> **The font your graphics are drawn in is your drawing file's business, not a bot setting.** There is no
> command for it: you set a `font-family`, and you may set it on the text itself, on a group, or on the
> drawing as a whole, whichever suits you. A blank that names no font of its own takes the one from the
> nearest thing above it that does — exactly as your drawing program treats it — and a blank that names its
> own overrides that. The shipped templates state theirs once, on the drawing as a whole, so changing one
> line changes every text in the file.
>
> **Name several, in the order you would prefer them**, as the shipped files do:
> `font-family="Inter, 'Segoe UI', 'DejaVu Sans', Arial, sans-serif"` means Inter if the machine carries it,
> otherwise Segoe UI, otherwise DejaVu Sans, and so on. That list is the whole of the fallback — there is
> nothing else to set up — and the bot measures your text against the same face the converter draws it in,
> so the two cannot disagree about how much room a name needs. Ending the list with a generic name like
> `sans-serif` leaves the last word to the machine, which answers differently on Windows and on Linux; a
> league that wants every machine to draw its graphics identically names a font it has installed on all of
> them. When a font you named is missing, the drawing still happens and the log channel tells you which face
> stood in for it.

> **The lineup template works out of the box, like every other.** It addresses its teams by **number** — `team_1_name`, `team_1_driver_1_name`, `team_2_name` — so one file serves any league. Block 1 draws whichever team stands first in the division, block 2 the second, and so on; the team's own name and badge are the whole of what distinguishes one block from another. The shipped `lineup_template.svg` declares eleven blocks of two seats and a reserve block of ten, and names no team of anyone's league.
>
> **The reserve block is optional.** Ten slots is the shipped file's guess at how many stand-ins a league carries at once, not a limit: draw as many as you like, numbered from 1 with no gaps. Draw **none at all** — omit `reserve_group` and every `reserve_driver_<y>_` field — and the lineup simply never shows reserves, however many the division is carrying. That is a way of saying you do not want them on the sheet, so the bot says nothing about it. Declare one slot or more, though, and a division with more reserves than you drew slots for is refused, naming the drivers that would have been dropped.
>
> A block may be wrapped in an optional `team_<x>_group`. Where you declare it, a block the division fields no team at leaves whole; where you do not, the bot removes that block's fields one at a time. The shipped file declares one per block, and puts the row's background inside it so a removed block leaves no empty stripe.
>
> **You may draw as many blocks as you like, numbered from 1 with no gaps.** A division fielding fewer teams than you drew blocks removes the surplus and says nothing. A division fielding **more** is refused, naming the teams that would have been dropped. The same holds for seats within a block: draw enough slots for the largest team that will ever stand at that position, and a team with fewer drivers simply leaves the spare slots empty.
>
> Because a team's ordinal is its position in the division, **teams are ordered alphabetically by full name, ignoring case**. A team you add or rename may therefore stand in another block in the next season's lineup; the team list is fixed while a season has divisions, so nothing you have already drawn moves.

> **Divisions may differ however you like.** Different teams, different numbers of them, different seat counts — one lineup file serves them all, and `/season placements-review` no longer asks a season to be uniform. It says something only when a division holds more teams, or a team more drivers, than your template has room for.

> **The verdict banner is the smallest drawing the bot asks for.** It has to declare exactly two fields — `division_name` and `round_number` — and may declare `season_number`, `division_tier`, `race_name`, `country_name` and `track_flag` besides. It names no session, no driver, no team and no sanction: those are all on the verdict picture the banner stands above.
>
> The last three go together. `race_name`, `country_name` and `track_flag` are all read from the track record your round's circuit matches, so a round whose circuit is not in your track list loses all three at once — quietly, with nothing reported, because a round with no track record is an ordinary thing rather than a broken drawing. A mystery round is the exception: it reads `Mystery Grand Prix`, `Mystery` and the mystery flag. **Wrap each in a `_group` so it takes its label and its plate with it.** The shipped file does, and puts the round in the headline with the grand prix beneath it, so a round with no track record still has a heading; a file built the other way round goes nearly blank in that case.
>
> The shipped `verdict_banner_template.svg` is 1200 × 304 — a header, not a page. There is nothing under the rule but a strap.

> **The two results templates are not interchangeable.** They share every field but the columns of their rows: qualifying carries `row_<x>_best_lap`, `row_<x>_gap` and an optional `row_<x>_tyre`; race carries `row_<x>_time`, `row_<x>_fastest_lap` and `row_<x>_ingame_penalty`. Naming a race file in the qualifying slot is refused, and the bot says which field gave it away rather than listing everything the file is missing. Identifiers of your own — layer names, background shapes, anything the bot does not address — are ignored entirely, so you can build the file however suits you. The one thing that is looked at is a linked image, whose file has to exist; see the callout under `/images template` above.
>
> Draw as many rows as your grid needs, numbered from 1 with no gaps; the bot counts them from the file. A session with fewer entries than you drew rows removes the unused `row_<x>_group` and its whole contents, so leave nothing outside that group that you would mind seeing on a short grid. A session with **more** entries than you drew rows is refused and names the drivers who would have been dropped — the bot will not quietly cut a classification short.
>
> A driver with no tyre recorded draws the tyre directory's `fallback.svg` — an empty dashed ring with no letter in it — and says nothing about it: a tyre is a value a submission need not carry, so its absence is a state worth depicting rather than a gap worth reporting. Since every compound ships and a submission cannot record anything else, that file now stands for "none recorded" and nothing else.
>
> A driver who **did** record one draws that compound. The five compounds are the bot's own artwork and all five ship, so a qualifying graphic draws the right tyre on every row before your league has made any tyre artwork at all — see **What the bot named, the bot supplies** below.

> **Optional: shorten the picture to the rows it actually fills.** A standings, attendance, results or lineup template drawn for fifty rows gives a division of twenty thirty rows of empty canvas. The lineup counts **teams** rather than rows, so its points are `team_<x>_vertical_crop_point`, and its reserve block sits in `footer_group` with the caption so it rides up and stays beneath the last team. Give each row a `row_<x>_vertical_crop_point` — a zero-height shape whose **`y` is where the picture should end when that row is the last one drawn** — and the bot cuts the canvas there. Put the last row's crop point at the height your file declares, so a full-size division is still drawn whole; a file that does not is drawn to its crop point anyway and the log says so.
>
> **Optional: narrow the picture to the rounds the season actually runs.** The same cut, across the other axis. The attendance sheet and both standings sheets draw a column per round and are built for twelve; a division running eight left four columns' width standing empty — a quarter of a standings picture. Give each round a `round_<z>_horizontal_crop_point` and the bot cuts there instead. Unlike the row crop point, this one is a shape with **width**: its `x` is the right edge of that round's column, and its `x` plus its `width` is where the canvas should end. Anything drawn beyond that `x` — the attendance sheet's whole sanction column, its heading and its plate — is carried in by what the cut removes, so it keeps its place beside the last round. Put the last round's crop point so it *ends* at the width your file declares, so a full-length season is still drawn whole. Rules ruled *across* the sheet are shortened for you, exactly as rules ruled down it are.
>
> Whatever you draw *below* the rows — a caption, a legend, a rule — goes in a group called `footer_group`, and the bot carries it up with the cut so it still sits under the last row. Anything lying wholly below the rows and outside that group is cut off.

> **A line ruled down the rows is shortened with the picture.** The separators between the round columns of a standings grid or an attendance sheet run past every crop point by design. Draw one to stop where you want it on a full-size picture — just above the caption band, say — and the bot brings its lower end up by exactly what the cut removed, so it stops in the same place on a short one. It works on a line, a rectangle, or a path drawing one straight vertical rule, wherever your editor put it — inside a positioned group is fine. What is left alone: anything inside `footer_group`, which moves as a whole; a shape you have scaled or rotated; and a path drawing more than that one rule, which the bot will not guess at.
>
> Both are entirely optional and go together: declare neither and your file is drawn at its full height exactly as it always was. The six shipped templates that draw rows (the lineup, both results, both standings and the attendance sheet) declare both. The calendar is the exception — it has always required a crop point per round.

> **The calendar needs a cancellation overlay on every round.** Give each round a `round_<x>_cancelled` element — a group or a shape drawn over that round, last in its group so it lies on top, and inside the round's own space, above its crop point. The bot leaves it on a cancelled round and removes it from every other, so draw it as you want a called-off round to look: the shipped calendar lays an almost opaque panel over the card with **CANCELLED** across it. It is **required**: a calendar drawing missing it for any round is refused, so a drawing of your own from before this change needs one added before the bot will accept it again. **Where you draw it is checked as well** — after the round's other fields, inside `round_<x>_group`, above that round's crop point, and big enough and near enough to cover the round. Copying one overlay into every round without moving it is refused by name.

> **Optional: veil a cancelled round's heading on a standings grid or an attendance sheet.** Give a round's heading a `round_<z>_cancelled` element — a group or a shape, drawn last in the round's group so it lies on top, and covering the round's heading (its number and flag). The bot keeps it on a round that has been cancelled and removes it from every other; the round's number and flag are filled all the same, and its result cells stay empty as they do for a round not yet raced. It is **optional**: a grid drawing none shows a cancelled round as it shows one not yet raced. **Where you draw it is checked** as the calendar's is — after the round's other fields, inside `round_<z>_group`, and covering the heading — except that a grid is cut across, so it must be **left** of that round's `round_<z>_horizontal_crop_point`, not above it. The shipped drivers' standings, constructors' standings and attendance sheet veil every round's heading with a dark panel and a red cross.

> **Optional: highlight the podiums, points finishes and fastest laps on a standings grid.** Both standings templates mark out the race cells of their season grid, so a league reading the picture sees where the season's results actually fell instead of a wall of identical numbers. The shipped files do this already.
>
> **The marks are artwork, not colours.** Each is an SVG in `resources/league/markers` — the same folder as the position-change markers and the attendance marks, all three being the bot's own vocabulary rather than values you chose — resolved exactly as team badges and flags are. Drop your own file in under one of these names and it is drawn; leave the folder empty and the bot's own marks are used.
>
> | File | Drawn for |
> |---|---|
> | `race_p1.svg` `race_p2.svg` `race_p3.svg` | A podium finish in the race — a full plate |
> | `race_points.svg` | Any other points-scoring race finish — a light tint |
> | `race_fastest_lap.svg` | The fastest lap — a triangle in the **top-left** corner |
> | `qualifying_p1.svg` `qualifying_p2.svg` `qualifying_p3.svg` | A podium in **qualifying** — a triangle in the **top-right** |
> | `qualifying_points.svg` | Any other points-scoring qualifying position |
>
> Gradients are fine, and so is any shape you like. The packaged qualifying marks are corner triangles that fade inward, each one **a step darker than the plate of its own placing**. That is deliberate two ways: a driver who qualified first *and* won sees the mark merge gently into the plate, while the same gold mark over a *bronze* plate stays plainly gold. If you redraw them, separate a mark from its plate by lightness rather than by hue alone — at 13 px the eye reads the edge from lightness, and a gold mark that differs from bronze only in hue looks like a stain.
>
> **The marks stretch to the cell.** They carry no fixed aspect ratio — a cell is a different shape on the drivers grid than on the constructors one, and no single ratio serves both — so draw artwork that survives being squashed a little. A rectangle or a corner shape does; a circle becomes an ellipse. **Only a marker slot may declare that it stretches.** A slot of any other class — a driver portrait, a team badge, a flag, a circuit map — is refused outright if it says it does, naming the field, whatever shape you drew it. Authoring a portrait slot to stretch would draw every face in your league squashed to the shape of the box, and no artwork you supply could correct it.
>
> The markers sharing the folder are the reason the whole `markers` class is the one class the bot never checks the shape of: it holds the square position-change arrows *and* the marks that stretch, and no one shape covers both. Draw an arrow at the wrong shape and it will simply be letterboxed, with nothing said.
>
> A cell can carry **three** marks at once — the race plate, the fastest lap in one corner and the qualifying mark in the other. That is a win from pole with the fastest lap, and it is why the two corner marks should each leave most of the cell alone.
>
> **The qualifying mark is drawn on the race cell**, in the corner nearest the small raised number it stands for. The raised number shares one run of text with the race result and has no fixed position of its own, so nothing can be drawn *behind* it — a corner of the cell is what can be, and that is what made qualifying markable at all.
>
> **The numbers on top are still the template's.** A file cannot colour text drawn over it, so the ink stays in the stylesheet as `.highlight_p1_text` and so on, with `.highlight_p1_sup_text` for the small qualifying figure raised beside the result — which sits on the plate and would otherwise keep its grey. Name no rule and the cell keeps the colour it already has.
>
> **Only the plate sets the ink.** Neither corner mark does — they sit in a corner while the numbers sit inboard over the plate, so the plate is the only thing you read them against. Naming a `.highlight_fastest_lap_text` rule has no effect; a fastest lap on a gold plate still takes the gold plate's ink.
>
> **To turn one mark off, draw nothing.** Deleting the file will not do it: this is one of the sets the bot named rather than you, so an absent file simply means the bot's own is drawn — the same rule that lets a fresh install work. Supply a **fully transparent SVG** under that name instead, and that highlight stops appearing while the others carry on:
>
> ```svg
> <svg xmlns="http://www.w3.org/2000/svg" width="128" height="56" viewBox="0 0 128 56"/>
> ```
>
> Save that as `race_points.svg` in your folder and no points finish is ever marked, while the podium plates and the fastest lap still are.
>
> **To turn the whole thing off**, remove the `row_<x>_round_<z>_..._background` and `..._fastest_lap` slots from your template. The grid then draws exactly as it did before any of this existed.
>
> **What counts as a points finish is whatever your points configuration pays for**, so a league that scores fifteen places marks fifteen cells and one that scores ten marks ten. The fastest lap is marked only where your configuration actually awards a fastest-lap bonus for that session *and* the driver finished inside any position limit you set — a league that awards none marks nothing, which is correct rather than broken. A driver disqualified from a win is drawn `DSQ` and gets no gold.
>
> **What counts as a points qualifying position is, again, your configuration.** A league that awards no qualifying points sees no qualifying mark below the podium, and one that awards none at all sees none whatever — the same rule as the race, applied to the session before it.

> **The standings grids are 1828 px wide.** They were 1200 and 1128 before their columns were widened for the widest thing a cell can hold — a `DSQ` with another outcome raised beside it — and 1728 until a team's **full name** took the team column out by another 100 px (#381). Each session column is 54 px. If you have re-laid a standings template of your own, give your columns the same room; nothing checks it for you, because SVG text simply overruns and reports nothing.

#### `/images config <directory>` — Where files are searched for
*Access: League manager*

Every directory is a path relative to the project root, and one that resolves outside it is rejected.

**`template-directory` is checked before it is stored; the other eight are not.** Name a folder for your templates and the bot looks in it for every drawing your **switched-on** outputs need, and checks each one, exactly as `/season placements-review` does. If any is missing or unusable the command is **refused**, naming each one and why, and your existing folder stays in force — so put your templates in place first, then point the bot at the folder. Drawings for outputs you have switched off are not required: that output posts as text and draws nothing, and switching it on later checks its own drawings at that moment. The eight artwork directories are accepted whether or not anything is in them yet, because a missing picture falls back to what the bot ships and files added later are picked up with no further command. A missing *template* has nothing behind it, so it would stop every graphic being produced at all.

| Subcommand | Default | Holds |
|------------|---------|-------|
| `template-directory` | `resources/defaults/templates` | The sixteen SVG templates |
| `track-image-directory` | `resources/league/tracks` | Circuit maps — the calendar and check-in graphics only |
| `team-image-directory` | `resources/league/teams` | Team logos, badges, cars |
| `flag-directory` | `resources/league/flags` | Country flags, for drivers and for rounds alike |
| `driver-image-directory` | `resources/league/drivers` | Driver portraits |
| `marker-directory` | `resources/league/markers` | Position-change markers, standings result marks, attendance limit marks |
| `weather-icon-directory` | `resources/league/weather` | Weather condition icons |
| `tyre-directory` | `resources/league/tyres` | Tyre compound icons |
| `division-logo-directory` | `resources/league/division-logos` | Division logos — optional, and drawn only where one of your own templates asks for one |

**Your artwork goes in `resources/league/`, and the eight asset directories already point there.** Drop a file in and it is drawn — there is nothing to configure. `league/` ships with a folder per class (`resources/league/teams`, `resources/league/flags` and so on) and is listed in `.gitignore`, so your artwork never appears in a diff and an update to the bot can never overwrite it. Note that git is therefore **not** backing it up: keep your source artwork somewhere of your own.

**Everything the bot ships sits under `resources/defaults/`, and you never edit it.** It is replaced wholesale when you update the bot. You do not point anything at it and you do not copy anything out of it: it is the second place the bot looks, automatically, whenever your own folder has nothing for a value.

The subcommands in the table above exist for the league that wants its files somewhere else entirely — any path inside the project root is accepted. Most leagues never need to run one. Naming the folder a directory already points at changes nothing: the reply says so and the log channel records that nothing changed. A refused template folder names every template at fault with its reason, in as many messages as the list needs.

**What is already there.** A clone ships the sixteen default templates and a fallback per asset class — two for `markers/`, whose files are not all one shape — so the module draws every graphic from the first render, entirely out of placeholders, before you have made anything. It also ships the five tyre compounds in full, those being the bot's own vocabulary rather than your league's. No circuit, team or driver artwork ships: that is your league's to make, and you replace the placeholders a class at a time, seeing your own files appear as you go. **Driver portraits are the one class you need not draw at all** — the bot can obtain them from your drivers' Discord profile pictures instead. See *Driver portraits from Discord* below.

**A set of filenames is reserved** besides `fallback.svg`, and they are the bot's rather than your league's: `tracks/mystery.svg` and `flags/mystery.svg`, drawn for a round whose circuit is concealed until it is run; `flags/other.svg`, drawn for a driver who chose no nationality in particular; the whole of `tyres/` — `soft.svg`, `medium.svg`, `hard.svg`, `intermediate.svg` and `wet.svg`; and the whole of `markers/` — `position_change_gained.svg`, `position_change_lost.svg` and `position_change_none.svg` for the three directions a standing position can move, the nine standings result marks, and the two attendance limit marks. Every name there says which of the three it belongs to, because one folder holds all three. Replace the artwork freely; keep the names, or the bot will not find them.

**You need not supply a `fallback.svg` of your own.** When a file for a specific value is not in your folder, the bot looks for a fallback there first and then in `resources/defaults/<class>/`. `markers/` is the one class with **two**: `position_change_fallback.svg` stands in for a missing movement marker and `standings_attendance_fallback.svg` for a missing standings or attendance mark, because a 64 × 64 arrow and a mark stretched into a result cell cannot share a placeholder. A plain `fallback.svg` there is still read, but only after the matching one — and since your folder's fallback is consulted *before* the bot's copy of the missing file, naming it for the shape it stands in for is what keeps it from being drawn in the wrong slot. Put eight of your ten team badges in `resources/league/teams` and every graphic still draws — the two without a badge get the packaged placeholder and a notice naming them. Put a `fallback.svg` in your own folder only when you want your placeholder rather than ours. The packaged directory is consulted for a *fallback* and nothing else: a file there under one of your teams' names is never drawn for you. What the bot itself named is the one exception — see below.

**What the bot named, the bot supplies.** Some of the values a picture draws are not yours at all: you never chose them and cannot be incomplete against them. Where your folder has no file for one, the bot draws **its own correct image** for that value rather than a generic placeholder — the one respect in which the packaged directory is searched under your value's own name rather than only for a fallback. Two kinds of value qualify:

- **Whole classes.** `resources/defaults/markers/` carries every mark the bot draws over a cell: the three directions a standing can move — `position_change_gained`, `position_change_lost`, `position_change_none`; the nine a standings result cell can earn — `race_p1`, `race_p2`, `race_p3`, `race_points` and `race_fastest_lap` for the race, and `qualifying_p1` through `qualifying_points` for where the driver qualified; and the two an attendance total can earn — `attendance_limit_near` and `attendance_limit_reached`. `resources/defaults/weather/` carries all eight the bot can ask for — `sunny`, `mixed` and `rain` for a session's type, and `clear`, `light_cloud`, `overcast`, `wet` and `very_wet` for a concrete weather. `resources/defaults/tyres/` carries the five compounds a session can be run on — `soft`, `medium`, `hard`, `intermediate` and `wet`, lettered `S`, `M`, `H`, `I` and `W` — there being no sixth for a league to choose. Every marker, every forecast, every mark and every tyre therefore draws a correct picture out of the box, whatever is or is not in your folder.
- **Two reserved names inside classes that are otherwise yours.** `mystery`, for a round whose circuit is concealed, and `other`, for a driver who chose no nationality in particular. Your flag folder is full of countries you chose; these two are not among them.

Your own file always wins where you supply one — this only ever fills a gap. Country flags, circuit maps, team badges, portraits and division logos are **not** covered by any of this: they are yours, and a missing one draws the placeholder. Replace the reserved artwork freely; keep the filenames. See [resources/README.md](resources/README.md) for the naming rule and the shape each class is drawn at.

> **The bot's own artwork has a fixed shape, and yours need not match it.** What ships is drawn at 3:2 for flags and square for everything else. If you re-shape a class in your templates — see *The shape of a picture is yours to choose* below — the packaged files keep their own shape and are drawn whole, their edge colour carried across the room left over, wherever they stand in for something you have not drawn. The bot says so once per graphic, naming both shapes. Drawing your own file for that class is what stops it.

**A division can carry its own logo, and nothing draws one until you ask.** `division-logo-directory` is the one artwork class no template the bot ships uses at all. To turn it on, add an image node with the id `division_logo` to a template of your own — anywhere on the canvas, at any size — and put one SVG per division in `resources/league/division-logos`, named for the division the same way every other file is named for its value: `Division 1` looks for `division_1.svg`. Every one of the sixteen kinds of graphic can carry one, so a league can brand its calendar and its standings differently, or brand nothing.

> **A division with no logo is drawn with nothing, and the bot does not tell you.** What ships is an empty picture, and this is the one class whose fallback raises no notice — having no logo is the ordinary state here rather than a gap, and a warning on every graphic you post would be noise. The cost is that a misspelt filename is silent too, and so is renaming a division: rename `Division 1` to `Div 1` and `division_1.svg` stops being drawn with nothing said. If a logo does not appear, check the filename against the division's name first.

**Your tiers can be drawn in their own colours, from one template.** This is off until you turn it on, and nothing the bot ships uses it. Mark an element of a template of your own with a class naming a colour *slot* — `colour-fill-accent` paints its fill, `colour-stroke-accent` its stroke, `colour-stop-accent` a gradient stop — then set that slot's colour per division. `accent` there is a name you choose; any slot name of lower-case letters, digits, `-` or `_` will do, up to 64 characters.

```
/images config per-tier-colour-toggle enable:True
/images config per-tier-set-colour division:Division 1 slot:accent colour:#3DD6F5
/images config per-tier-set-colour division:Division 2 slot:accent colour:#A78BFA
```

| Parameter | What it takes |
|---|---|
| `division` | The division the colour applies to. Completed from your current season. |
| `slot` | The slot id you marked in the template, e.g. `accent`. |
| `colour` | A `#` followed by exactly six hex digits. |

**The slot must have a colour to fall back on, and there are two ways to give it one.** The class only wins once a colour is configured and the feature is on, so without a fallback the element draws black for a league that never touches this.

Either keep the literal on the element —

```xml
<rect fill="#3DD6F5" class="colour-fill-accent"/>
```

— or, better where you are slotting a whole palette, declare the default once in the drawing's own stylesheet and let the class carry it:

```xml
<style>
  .colour-fill-accent { fill:#3DD6F5 }
  .colour-fill-ink    { fill:#F4F7FA }
</style>
...
<text class="colour-fill-ink">Driver Name</text>
```

The second form states each colour once rather than on every element that uses it. No drawing shipped with the bot marks a slot. Both draw identically in Inkscape and both are overridden the same way.

> **Once it is on, every slot needs a colour for every division.** A slot left unset for any division is reported by `/images config view` and by `/season placements-review`, is drawn in the colour the template itself carries, and refuses the approval of a season — the same way a lineup template that cannot draw does. Set the colour explicitly even where you want the tier drawn in the colour the template already carries; there is deliberately no command to clear one back to the default.

> **A colour is remembered by the division's *name*.** `Division 1` and `division_1` are the same tier, so your palette survives a new season — but renaming a division loses its colours, exactly as it loses its logo.

Colours are stored whether or not the feature is on and whether or not a template marks the slot, and `/images config view` lists them by tier, so you can set a season up before turning it on.

**Setting ten colours a tier one command at a time is tedious, so two commands take them in bulk.** `per-tier-bulk-colour` asks for a division and opens a form: paste one `slot colour` per line and they are set together. `colour-xml-import` takes several tiers at once, either as an attached XML file or pasted into a form:

```xml
<palettes>
  <division name="Division 1">
    <colour slot="accent">#3DD6F5</colour>
    <colour slot="ink">#F4F7FA</colour>
  </division>
</palettes>
```

> **A slot you do not mention keeps the colour it had.** Both are merges, not replacements, so a partial paste corrects part of a scheme rather than wiping the rest of it.

> **An import takes each division separately.** A block that cannot be read — an unnamed tier, a bad colour, a tier named twice, even spelt two ways ("Division 1" and "Division-1" are one tier) — is rejected whole and reported, and the other tiers still import. A division is never half-applied. A payload that is not valid XML at all is refused outright, since nothing can be salvaged from it.

**Choosing a whole palette by hand is the hard part, so there is a tool for it.** `tools/tier_palette.py` takes one accent, reads the rest of the palette out of your own drawing, and prints the `per-tier-set-colour` commands for a division — keeping each colour's lightness, giving it the accent's hue, and cutting its colourfulness to a third so the greys stay grey. It changes nothing; it prints commands. See [the image module guide](docs/how-to/configuring-the-image-module.md) for when to reach for it.

**This class alone is held to no shape.** The consistency rule below does not apply to it: two logo slots on the same template may be any two shapes, because you supply one file *per division* rather than one file for the class, and each division can draw artwork for both. You still cannot set `preserveAspectRatio="none"` on the slot — a logo letterboxes into its box like everything but `markers`.

**The shape of a picture is yours to choose.** The bot ships flags at 3:2 and everything else square, but nothing holds *your* templates to those numbers. What it does hold you to is **consistency inside one drawing**: every flag box on a given template must be the same shape as every other flag box on it, every team badge the same shape as every other team badge, and so on. Draw all twenty-four calendar flags at 2:1 and the bot is perfectly happy. Draw twenty-three at 2:1 and one square, and it refuses the drawing and names the box that is out of step.

The reason is that you supply **one file per thing**. There is a single `united_kingdom.svg`, and it goes into every flag box there is. If two boxes on a drawing are different shapes, that one file is letterboxed in one of them, and no artwork you could draw would fix it — the bot never pads or crops to fit.

> **The bot does not compare one drawing against another.** If your calendar draws flags at 3:2 and your standings draws them at 2:1, both are accepted and your flags are letterboxed on one of them. This is deliberate: checking it would make re-shaping a class impossible, because the first drawing you changed would disagree with the other fifteen and be refused. **So when you change the shape of a class, change it in every drawing that uses it.** Flags appear on fifteen of the sixteen templates and team badges on seven — those two are the ones easy to half-finish.

> **`markers` is the exception, and is never checked at all.** That one folder holds the square position-change arrows *and* the marks that stretch into a result cell, so there is no single shape for it to hold you to.

**A round is pictured two ways, and your template chooses.** A country flag and a circuit map are separate optional slots, so a template can draw either, both, or neither. The map is only offered on the **calendar** and the **check-in call**, where the round is the subject and there is room for an outline to read; on the standings, the attendance sheet and the weather forecasts a round is a column heading, at a size no circuit survives, so those draw the flag. Nothing here is a setting to flip — declare the slot you want in your template and the bot fills it. The calendar decides **per round**, so one round can carry both and the next just a flag.

**Flags are named for countries, not nationalities.** One directory serves a driver's flag and a round's, and every file in it is named for a country: `united_kingdom.svg`, `brazil.svg`, `united_states_of_america.svg`. A driver holding `British` draws `united_kingdom.svg` — the bot maps the nationality to its country for you. A round draws the flag of the country its circuit sits in, so Las Vegas, Miami and the Circuit of the Americas all draw the same `united_states_of_america.svg`: one file, three rounds, which is the intent and not a clash to work around. `Other`, recorded for a driver who answered the question with `other`, is not a country and keeps its own `other.svg`. A driver with no nationality recorded at all is different again: they are drawn without a flag rather than given `other.svg`. Fake drivers draw their flag from the nationality they hold, so a test roster exercises this directory as a real league does.

> **Spell the country as the bot's track list spells it** — `United Kingdom`, not `Great Britain`; `United States of America`, not `United States`. That is what makes a driver's flag and a round's flag resolve the same file.

> **Upgrading?** The asset directories now default to `resources/league/<class>` rather than `resources/defaults/<class>`. **Nothing on an existing server changes**: whatever each class is set to today is left exactly as it stands, whether you chose it or it was the old default. The new default applies to servers set up from here on. To adopt it, move your artwork into `resources/league/<class>` and set the class back with `/images config <class>-directory` — or carry on as you are, which keeps working.

> **Upgrading a league that already had flags named for nationalities?** Rename them to their countries — `british.svg` becomes `united_kingdom.svg`. A file under the old name is never looked for, so every driver would draw your `fallback.svg` instead.

> **Guinea-Bissau, the Democratic Republic of the Congo and Dominica now have their own flag.** Until now `Guinean`, `Congolese` and `Dominican` each covered two countries in English, and could only ever resolve one of them — Guinea, Congo and the Dominican Republic. A driver from the other country of each pair now has a distinct nationality of their own — `Bissau-Guinean`, `Congolese (Kinshasa)` and `Dominican (Dominica)` — resolving `guinea_bissau.svg`, `democratic_republic_of_the_congo.svg` and `dominica.svg`. The bare adjectives still resolve exactly as before.

Placing your own files is the operator's job; the bot resolves the paths and reports what it finds.

#### `/images use-pfp` — Driver portraits from Discord
*Access: League manager*

The lineup graphic draws a portrait for every seated driver, and looks for it in your driver
image directory under the driver's **Discord user ID** — `198273645123456789.svg`, not their
name. Supply nothing and every seat draws the packaged placeholder.

**The bot can fill that folder for you**, from the profile picture each driver presents on
your server. This is **off by default** and does nothing until you turn it on.

| Subcommand | Default | What it governs |
|------------|---------|-----------------|
| `toggle` | Off | Whether the bot may obtain portraits from Discord at all |
| `prerender-toggle` | On | Update the portraits a graphic needs just before drawing it |
| `daily-toggle` | Off | Update every seated driver's portrait once a day |

**Turn it on with `/images use-pfp toggle`** and the rest follows: pre-render updates are on
out of the box, so portraits are correct at the moment a lineup is posted. The bot only
downloads a picture that has actually changed, so a lineup that changes nothing costs nothing.

> **At least one of the two update methods must be on** while portraits are enabled. With
> neither, no picture would ever be fetched — which is what turning the feature off already
> does. A command that would leave neither on is refused and nothing is changed; enable the
> other one first, or turn the whole feature off.

**`/images use-pfp daily-toggle` asks you for a time** in a pop-up box, then asks you to
confirm, with **⏰ Enable daily updates** and **Keep it**. **That time is UTC**, not your local time, and the box says so — the bot schedules
everything in UTC. It defaults to `03:00`. Most spellings work: `3`, `03:00`, `3am`, `1530`.
Turning the daily updates back off needs no time and asks for nothing.

**The confirmation is recorded whichever way it ends.** Pressing **⏰ Enable daily updates** is logged as a success, **Keep it** as a cancel, and a confirmation left unanswered until it lapses as a lapse, naming the manager who opened it; either says that nothing was done from the confirmation and to run the command again if it is still needed. The confirmation closes in place at each ending, with no buttons, saying "✅ Confirmed. The outcome follows.", "↩️ Kept. Nothing was done from this confirmation." or "⏱️ This confirmation lapsed. Nothing was done from it. Run `/images use-pfp daily-toggle` again if it is still needed." Only the manager who opened it may answer it: anyone else is told "⛔ Not your action." and the press is recorded. One left open when the bot stops is recorded as lapsed at the next start. Pressing **⏰ Enable daily updates** twice stores and logs once: the second press is told the confirmation has already been answered. If the module is switched off, portraits are switched off, or the daily updates are switched on while the box or the confirmation stood open, nothing is stored and you are told so. If the setting is stored but the daily job cannot be scheduled, you are told the setting is stored and the job will be scheduled the next time the bot starts with the image module on, or when the module is next switched on, not that it is running; `/images use-pfp toggle` and `/module enable images` do the same when they cannot schedule the job. Switching the image module off removes the daily job, and the job does nothing while the module is off; switching it on again schedules it at the stored time where portraits and the daily updates are on, and a run whose time came while the bot was stopped is skipped, not made late. If portraits or the daily updates are switched off and the daily job cannot be removed, you are told the setting is stored and the job does nothing while it is off; `/module disable images` says the same, naming the module, when it cannot remove it.

Both methods can be on at once. Pre-render updates keep a posted lineup current; daily
updates keep the folder warm so the first lineup of a season is not the one that waits.

**`/season placements-review` fetches any portrait still missing, whichever method is on.**
Before it draws a lineup, the review fetches the portrait of each driver in it who has none
yet. A driver seated since the last daily update is therefore shown with their picture, as
the league will see them, rather than as the placeholder. A portrait already present is left
to the method you chose. With the feature off, the review fetches nothing.

**Which picture is used.** The one the driver presents on your server: their server-specific
profile picture where they have set one, and their ordinary Discord picture otherwise. A
driver who has set neither — carrying only the coloured default Discord generates — has
nothing fetched, and their seat draws the placeholder as before. Discord stores a square
picture; the circle you see in the Discord client is its own cropping, not part of the file.

**A fetched portrait takes the shape your lineup template draws.** The bot reads the shape of
your portrait boxes and trims the square picture to fit, keeping the middle and taking the
same amount off both sides — the part of a profile picture worth keeping is nearly always in
the centre. Square boxes, which is what ships, take the picture whole. If you re-shape your
portrait boxes later, every fetched portrait is redrawn at the new shape on the next refresh;
you need do nothing. Portraits you drew yourself are untouched by any of this.

> **Your own artwork always wins.** A portrait file you placed yourself is never overwritten
> and never fetched over. The bot only ever touches files it created — so you can draw
> portraits for some drivers and let the bot fetch the rest, and hand-drawn ones stay put.

A driver who removes their Discord picture has the fetched portrait removed too, and their
seat reverts to the placeholder. So does a driver deleted when the season ends: the portraits
fetched for their accounts go with them, and one you drew yourself stays. `/season placements-review` states all three settings, and refuses to
offer the approve button while the configuration is one that could never fetch anything.

#### `/images config` — Presentation
*Access: League manager*

| Subcommand | Parameter | Default | Description |
|------------|-----------|---------|-------------|
| `time-zone` | `zone` | `UTC` | IANA zone name, autocompleted. Times use the offset in force **on the date shown**, so a season spanning a daylight-saving change stays correct. |
| `time-format` | `clock` | 24-hour | 12-hour or 24-hour |
| `date-format` | `style` | `Sun 14 Jun 2026` | Eleven formats — five short, six written out (`Sunday 14th June 2026`, `14 June 2026`, `June 14, 2026`). The default carries the weekday |
| `fastest-lap-colour` | `colour` | `#A020F0` | `#` plus exactly six hex digits |
| `per-tier-colour-toggle` | `enable` | off | Whether your drawings take each tier's own colours. See *Your tiers can be drawn in their own colours* above |
| `nationality-toggle` | `enable` | on | Whether a nationality is accepted at all: asked by the signup wizard, and drawn as a flag on every graphic. See *The nationality switch* below |
| `per-tier-set-colour` | `division`, `slot`, `colour` | — | One slot's colour for one tier. Stored against the division's **name** |
| `per-tier-bulk-colour` | `division` | — | Opens a form; paste `slot colour` lines to set several at once |
| `colour-xml-import` | `file` (optional) | — | Several tiers at once, from an XML attachment or a pasted payload |

**A change of `time-zone`, `time-format` or `date-format` posts the calendars again.** The calendar of every division still racing whose calendar is posted is posted again, as a picture where it can be drawn, while the calendar picture output is on; the reply says the calendars are being posted again. Switching the calendar output on or off with `/images config toggle` does the same, in the form it gives them. A cancelled or finished division keeps the old style until `/division calendar-sync`. A calendar Discord refuses stops the queue for Retry or Discard, as every calendar post does; one you discard is named in the log with the command to run.

**A value the setting already holds changes nothing.** `time-zone`, `time-format`, `date-format`, `fastest-lap-colour`, `per-tier-colour-toggle`, `nationality-toggle` and `per-tier-set-colour` given what they already hold reply `ℹ️ Nothing changed: … is already …`, write nothing, and have the log channel record that nothing changed. `per-tier-colour-toggle` says that and nothing more: it does not list the slots still lacking a colour. The two bulk commands do the same when every colour they name is already held, and an import still lists each block it rejected. `toggle` and the three `use-pfp` toggles flip a setting, so they are not subject to it: a flip is resolved when it is asked, switching to the state opposite the one it read, and one that finds the setting already there when it runs (two presses made before the first was carried out) changes nothing and says so. Every refusal comes first.

**The nationality switch.** `nationality-toggle` decides whether your league accepts a nationality at all, and it is on by default. A driver holds one nationality: with the signup module on the driver gives it in the wizard, which asks for it first, and it becomes theirs when a manager approves the signup, replacing the one they held; with it off the wizard starts at the platform and a manager gives the nationality with [`/driver nationality`](#driver-nationality--set-or-clear-a-drivers-nationality). The switch being off refuses that command too. Where the switch is on, a driver holding no nationality is drawn without a flag and the bot reports an emptied flag, whether or not the signup module is on. Where it is off, no graphic draws a flag for any driver, even one who holds a nationality, and nothing is reported. It governs whatever the state of the Image module and of test mode, and **it is one of two `/images config` commands that work while the module is off**, the other being switching an output to text under `toggle`: a league that switches the module on later is drawn by it. The reply says what the wizard and the graphics now do, and given what it already holds it says nothing changed.

**The nationality switch is fixed for a season once its configuration is confirmed.** `nationality-toggle` works while no season is active or while the season is in configuration, and is refused from confirmation until that season ends, so that what one season stated cannot be changed afterwards: *"❌ The nationality switch is fixed for Season 3 now that its configuration has been confirmed. `/images config nationality-toggle` is available again once the season has ended, or while a new season is in configuration."* Every season keeps whether it accepted a nationality, recorded when its configuration is confirmed whether or not the signup module is on, and a completed season is never redrawn. `/images config view`, `/season config-review` and `/season placements-review` show it as *Nationality switch: on* or *off* whatever the state of the Image module, and `/signup config view` shows it beside the signup questions, naming this command.

`fastest-lap-colour` reports the contrast of the chosen colour against the background the race results template draws behind that field, and warns below 4.5:1 — the threshold at which text of that size stays legible. The colour is stored either way; it is the league's to choose. The background is every shape the template marks with the class `fastest-lap-background` (the shipped template marks its canvas and its row bands), and where several are marked the lowest figure is reported. The contrast is reported when the colour is changed: setting the colour it already holds changes nothing and measures nothing. Where the template is invalid, marks no shape with that class, or marks one whose colour is not a plain colour the bot can read, it says the contrast could not be measured rather than guessing.

`per-tier-set-colour` refuses a malformed colour and a slot name outside `a-z`, `0-9`, `-` and `_`, storing nothing in either case. It stores anything else — including a slot no drawing of yours marks, and a colour set while the feature is off — and says so, because a colour may reasonably be set before the drawing that uses it exists. `per-tier-colour-toggle` reports, on being switched on, every slot still lacking a colour and the tier it lacks it for.

**A division name the bot cannot store colours under is refused.** A name with no letter or digit in it (`---`, say) cannot be kept as a tier, so `per-tier-set-colour` and `per-tier-bulk-colour` refuse it before anything is stored, and an import passes the block over with the others it rejects.

**A colour form checks the Image module again when you submit it.** `per-tier-bulk-colour` and the pasted form of `colour-xml-import` open a form; if the Image module is switched off while it is open, the submission stores nothing and says so. The log channel records the command or form for each outcome, with the values set beneath it.

> **With per-tier colours on, every tier is measured and the hardest to read is reported.** If a background behind the fastest-lap time takes a tier's colour, the bot measures it in the colours of each division of your current season — the one being raced, or else the one being set up — and tells you the lowest figure and the division it belongs to. Where several divisions share that figure it names them all, and where every division does it says so. Divisions whose background cannot be read are named beneath it, with the reason, and the figure is the lowest of the rest. The warning follows that figure. With per-tier colours off it measures the drawing as authored, and it does the same — saying so — when no season is under way. Changing a tier's colours does not re-measure it: the contrast is reported only when the fastest-lap colour itself is changed.

> **One zone for everyone.** A text post writes a session time as a Discord timestamp, so every driver reads it in their own local zone. A picture cannot do that: whatever zone you set here is drawn on the graphic for every reader alike, with its abbreviation after the time. Set it to the zone your league actually runs in — it is the one thing an image tells a driver less precisely than the text it replaces.

#### `/images config view` — Show the configuration and whether it holds together
*Access: League manager*

No parameters. Lists every setting with a validity status, and each aspect as ✅ enabled, ❌ disabled, or ⚠️ enabled but invalid. An invalid report names the individual template at fault — which weather phase and variant, or which half of a results or standings pair — never just the group. It also says whether [driver portraits are taken from Discord](#images-use-pfp--driver-portraits-from-discord), and whether they are updated before each render, daily and at what time in UTC, or both, in the words of the two season reviews, so you can check them while a season is under way.

**While the Image module is off the view is refused, and still states the nationality switch.** The reply is *"❌ The Image module is not enabled. Use `/module enable images` first."* followed by *"Nationality switch: `on` — `/images config nationality-toggle` sets it, whatever the module's state."* (`off` where it is off, and `on` where the league holds no image configuration). Nothing is recorded in the log channel.

A report too long for one message arrives in parts, each beginning at a section or at the note on how deeply the templates were checked; a section too long for one is divided between its entries (outputs or templates), each kept with its reasons.

**Every aspect that is not ✅ says why, underneath itself — and what to do about it.** A ⚠️ names what is broken. A ❌ says the aspect is switched off, that the posting is made as text instead, and gives you `/images config toggle aspect:…` with the right choice already named; it then lists what would need fixing first if you switched it on — a template at fault, a source module that is itself switched off, or a missing rasteriser. What the ❌ promises is the same check the ⚠️ would report, so switching an aspect on never springs a surprise on you.

**Every fault names the command that fixes it.** A broken drawing names `/images template …` for *that* drawing, not for its group. A bad artwork folder names the `/images config …-directory` command that sets it. A source module that is off names `/module enable module_name:…`. The one exception is a missing rasteriser: no command of yours installs it, so the line says to ask whoever runs the bot rather than sending you after a command that will not help.

> **Written for you, not for a developer.** Both this report and `/season placements-review` say what is wrong in terms of your drawings and your folders, with no field ids. Both do print the folders you set, that being your own configuration read back, and how deeply the templates were checked. The exact fault goes to the bot's log, where whoever runs the bot can read it. Naming a template file with an `/images template …` command is the exception: that reply *does* name the field or the path, because you are looking at that one file at the moment you can fix it.

The report also states **how deeply templates were checked**. Layer 1 — the file resolves, parses as SVG, and declares a canvas — applies to all sixteen. Layer 2 checks that a template carries every field its image needs, and that it carries no field belonging to a different image type. Layer 3 checks that every wrapped field can actually be laid out: its rectangle exists, declares a width, and a height unless the field sets `max-lines`, and the field has a line height. All three now apply to all sixteen types, the last of their field sets having been specified. A fourth layer — a trial render — is not yet in force and is reported as *not applied* rather than as passed. The report never claims a template was verified more deeply than it was.

The same summary is appended to `/season placements-review`, which additionally names each template that would block approval. **The review withholds its Approve button** while any of them is unusable, and a button already standing when one breaks refuses when pressed.

#### `/images test` — Preview a kind against your own league
*Access: League manager*

Twelve commands, one per kind of image. Each is drawn against **your own league** — your rounds, your teams, your drivers, your circuits and your own artwork — and replies with the PNG, visible only to you.

| Command | Parameters |
|---------|------------|
| `/images test calendar` | `division` |
| `/images test lineup` | `division` |
| `/images test results` | `division`, `round` |
| `/images test standings` | `division`, `round` |
| `/images test attendance` | `division`, `round` |
| `/images test rsvp` | `division`, `round` |
| `/images test weather-p1` | `division`, `round` |
| `/images test weather-p2` | `division`, `round` |
| `/images test weather-p3` | `division`, `round` |
| `/images test weather-mystery` | `division`, `round` |
| `/images test verdict` | `division`, `round` |
| `/images test verdict-banner` | `division`, `round` |

`division` completes as you type. Both parameters are required, and your server needs a season for them to name.

**The previews work at every point in a league's life**, which is the point of them — you check your templates *before* committing to a season, not after.

| What your server holds | What is drawn | The parameters |
|---|---|---|
| An **approved** season | That season | Required |
| A season **pending approval**, and none approved | That season, drawn exactly as it will be once it is approved | Required |
| Both | The approved one | Required |
| **No season at all** | Nothing — the command is refused | Required, but there is nothing to name |

A season that has been completed or cancelled is not previewable; a server holding only those counts as holding none.

**When your server has no season**, a preview is refused and tells you to run `/season setup` first. The bot used to invent an entire league here — a division, a calendar, circuits and drivers — but an invented league shows you nothing about *your* configuration, which is the only thing a preview is for. Set a season up and preview against it.

Seven of the twelve draw no team and no driver — `calendar`, `rsvp`, `verdict-banner` and the four `weather-*` — so a division with no teams is enough for them. The other five need a roster and are refused until you have added teams.

**What is real, and what is invented.** Everything a league configures is real: the division and its tier, the season number, the calendar, the teams (the Reserve team among them only where it has a role), the seated drivers and their nationalities, and the artwork in the folders you set. What the bot invents is only what a round that has not been run cannot have — the finishing order, the forecast, the attendance points and the steward's verdict. The attendance sheet's points are your attendance penalties applied to invented answers, attendances, pardons and a reserve sent in, as the attendance module scores them, whether or not it is enabled; where you have configured none, or your penalties let no round confer a point, the module's defaults stand in so that every mark is drawn. Where the division is large enough, one driver has a round a pardon waived in full, drawn empty, and one reserve is drawn, from the round they were sent in, with the rounds before it empty; a reserve never sent in is not drawn, as on a posted sheet. The sheet's point limit is invented with the points, rather than read from what you configured: the most your penalties let one round confer, times the rounds run, and no more than ten (save where one round alone confers more), so that the sheet always carries a driver on the limit, two level two points short of it (one point short where the limit is two) and rows marked neither way, as far as your penalties let a total be made two points short. The driver on the limit is drawn sacked, because the attendance module is asked whom its rule would sack; at a division's last round it sacks nobody, so that driver is drawn seated with the mark of the limit reached, and a driver sacked at an earlier round is still shown sacked, where a round was run before it. A division with no seated driver at all has drivers invented for it as well, and the reply says so. The drivers invented are given a nationality only while the nationality switch is on, and none, counted nowhere, while it is off; a seated driver's flag is drawn or not by the same switch.

**The standings are invented to show every case at once**, as far as the division's size allows. Their points are made up with the finishing order, so that both tables carry two entries level on points — second and third, separated as a countback separates them — and one on none. A round before them is invented too, so that one entry has gained places, one has lost them and the rest hold theirs. Where the division has a reserve seated, one is drawn in the drivers' table as a driver that earlier round did not hold, with results in one round only, the latest run, where they stand in for a driver who sat it out, while another team runs a car short and scores nothing. Where the reserve can stand in for nobody (fewer than two teams besides Reserve have a driver) or no round has been run, they are not drawn; where reserves are the only drivers seated, all of them are listed, with points and no results. A large enough field carries a disqualification beside the retirement and the non-starter, in the results preview as on the standings grid.

**An unseated driver is drawn too.** Where the division races at least three drivers, the `standings` drivers' table draws as `Unseated` the racing driver on the fewest points above nought, other than the leader, whom no other driver is level with (none where no driver qualifies, so a small division whose only such driver is the leader shows no `Unseated` row), and the `attendance` preview draws the driver it marks `Sacked` the same way, each beside the fallback badge of your team folder and with no notice.

**Sanctions a preview can draw.** A fabricated verdict carries five seconds added, ten seconds added, three seconds removed, a disqualification, or no further action. Those are the outcomes the bot can record and issue; a preview never draws one it cannot.

**`verdict-banner` invents nothing at all**, alone among the twelve. A banner carries the season, the division, the round, the grand prix and its flag, and your server already holds every one of them.

**When a preview is refused**, the reply names the reason and nothing is rendered:

| Refusal | Applies to |
|---------|-----------|
| No division of that name in the season being drawn | all twelve |
| A parameter was omitted — Discord refuses the command before the bot sees it | all twelve |
| Your server has no season at all | all twelve |
| The division holds no configured round | `calendar` |
| The division holds no round of that number | the ten that take one |
| The division holds no team beyond Reserve | `lineup`, `results`, `standings`, `attendance`, `verdict` |
| The round is a mystery round | `weather-p1`, `weather-p2`, `weather-p3` |
| The round is **not** a mystery round | `weather-mystery` |

**What the preview tells you it had to make do with.** A picture the bot could still draw, but not exactly as your templates and artwork asked, comes back with a **notices** block beneath it — a font it had to substitute, a text it had to set smaller, a value it had no picture for. The notices are grouped by kind, each kind headed in plain words (*Font substituted*, *Text set smaller*, *Artwork not supplied by the league*, *Packaged artwork stretched*, *Field left empty*, *Crop point off the canvas*, *Tier colours not applied*), and repetitions are counted rather than listed, so twenty drivers all missing the same marker read as one line and not twenty; a notice standing alone names its field. A preview that draws several pictures says which each notice was met in. The same block is written to your log channel, opening with you and the preview's command, and the reply links to it so you can go back to it later.

> A real posting writes them to the **log channel** — never to the channel your drivers are reading — so a picture that fell back to a placeholder never announces it to the league. The command that triggered the posting lists them in its own reply as well, as `/images test` does.

**How many pictures.** `results` returns one per session of that round's format — two for a normal or endurance round, four for a sprint. `standings` returns both championships. `verdict` returns one per sanction, because how a steward's prose wraps is the only thing about that graphic worth judging by eye and one picture cannot show it. Every other kind returns one.

**Artwork, and what it tells you.** A preview resolves badges, flags and circuit imagery from the folders you configured, exactly as a real post does. Where a file is missing it draws the folder's `fallback.svg` and the reply names the asset it stood in for. Where a folder you configured could not be used at all, the reply names the folder and why. This is the difference between a preview that checks your drawing files and one that checks your whole configuration.

> **`lineup` ships with the bot like every other template, but the preview is still how you check it.** It is drawn against your real team list and refused where you have none beyond Reserve, because a lineup of nothing but reserves is not a lineup. Where the division has teams but nobody seated, drivers are invented so the drawing can still be judged.

> **`standings` draws both championships as the whole season, not just the round named.** Every round the division holds gets a column — run or not — with a result cell per session, and, on the constructors picture, a car per driver who drove it. The classification named by `round` sits beside that grid. **Each round of the preview is given a different finishing order**, and the fastest lap moves about the field, so you can judge the cell highlighting across a whole grid instead of down one row — a preview that named the same winner every round would tell you nothing about it. The orders are worked out from the round rather than drawn at random, so previewing the same round twice gives you the same picture to compare against.

**Checking your work.** Look at the exported PNG, not the SVG in a browser. They disagree on precisely the things worth checking — flowed text, substituted fonts, and the crop. The `/images test` commands return the PNG.

---

### Track Commands

#### `/track list` — List the available circuits
*Access: League manager*

No parameters. Returns the ID, circuit name and Grand Prix name of every track the bot carries, ephemerally.

This is the only `/track` command. The circuit list is **fixed**: a league can neither add a circuit of its own nor retune one, and the μ/σ overrides that earlier versions allowed have been removed along with the data they were stored in.

---

### Track ID Reference

Use these IDs — or the exact circuit name — in `/round add` and `/round amend`. Autocomplete will show the list as you type, and `/track list` prints it in Discord.

| ID | Circuit | Grand Prix |
|----|---------|------------|
| 1 | Albert Park Circuit | Australian |
| 2 | Shanghai International Circuit | Chinese |
| 3 | Suzuka International Racing Course | Japanese |
| 4 | Bahrain International Circuit | Bahrain |
| 5 | Jeddah Corniche Circuit | Saudi Arabian |
| 6 | Miami International Autodrome | Miami |
| 7 | Autodromo Internazionale Enzo e Dino Ferrari | Emilia Romagna |
| 8 | Circuit de Monaco | Monaco |
| 9 | Circuit de Barcelona-Catalunya | Barcelona-Catalunya |
| 10 | Circuit Gilles Villeneuve | Canadian |
| 11 | Red Bull Ring | Austrian |
| 12 | Silverstone Circuit | British |
| 13 | Circuit de Spa-Francorchamps | Belgian |
| 14 | Hungaroring | Hungarian |
| 15 | Circuit Zandvoort | Dutch |
| 16 | Autodromo Nazionale Monza | Italian |
| 17 | Circuito de Madring | Spanish |
| 18 | Baku City Circuit | Azerbaijan |
| 19 | Marina Bay Street Circuit | Singapore |
| 20 | Circuit of the Americas | United States |
| 21 | Autódromo Hermanos Rodriguez | Mexico City |
| 22 | Autódromo José Carlos Pace | São Paulo |
| 23 | Las Vegas Strip Circuit | Las Vegas |
| 24 | Lusail International Circuit | Qatar |
| 25 | Yas Marina Circuit | Abu Dhabi |
| 26 | Autódromo Internacional do Algarve | Portuguese |
| 27 | Istanbul Park | Turkish |
| 28 | Circuit Paul Ricard | French |

> A round stores the **circuit name**, not the ID. That name is also what the image module derives a circuit map's filename from — see [Configuring the image module](docs/how-to/configuring-the-image-module.md).

---

## Track Distribution Parameters

Phase 1 draws the rain probability coefficient (`Rpc`) from a **Beta distribution** parameterised by two values per track. Both ship with the bot and are **not configurable** — this section explains what they do, not how to change them.

| Symbol | Name | Meaning |
|--------|------|---------|
| **μ** (`mu`) | Mean rain probability | Expected average Rpc for this circuit |
| **σ** (`sigma`) | Dispersion | Controls how wide / unpredictable the distribution is |

The Beta distribution is natively bounded to [0, 1], so no clamping is needed under normal parameters.

### How σ affects the shape

Raising σ **widens** the distribution and pushes probability mass towards both extremes:

- **Small σ** (e.g. Bahrain: μ = 5%, σ = 2%): draws cluster tightly around the mean. Rare to see anything above ~10%; the track feels reliably dry.
- **Larger σ** (e.g. Belgium: μ = 30%, σ = 8%): draws spread across a wider band. You might see 5% or 55% in the same season — genuine unpredictability.

**Concrete tail probabilities (approximate)**:

| Track | μ | σ | P(Rpc ≥ 10%) | P(Rpc ≥ 25%) |
|-------|---|---|--------------|---------------|
| Bahrain | 5% | 2% | ~2% | < 0.1% |
| Bahrain | 5% | 5% | ~14% | ~3% |
| Belgium | 30% | 8% | ~97% | ~50% |

Raising Bahrain's σ from 2% to 5% increases the chance of a surprise wet event (≥ 10%) from ~2% to ~14%. Belgium at σ = 8% is almost always substantially wet, but occasionally surprises with a dry day.

### The J-shape / humped-bell transition

The Beta distribution changes shape depending on the derived parameters α = μν and β = (1 − μ)ν, where ν = μ(1 − μ)/σ² − 1.

- **When α < 1** (typical for low-μ, wider-σ tracks): the distribution is **J-shaped** — mode at 0, with a long right tail. Most draws are near 0, but genuine spikes into moderate territory are possible. This is exactly the desired behaviour for arid circuits like Bahrain or Qatar.
- **When α > 1 and β > 1** (typical for mid-μ tracks with moderate σ): the distribution is **bell-shaped (humped)** — centred around the mean with symmetric spread. United Kingdom (μ = 30%, σ = 5%) behaves like this.

### Feasibility constraint

σ must satisfy `σ < √(μ × (1 − μ))`. If this is violated, the Beta parameters become non-positive and sampling fails — Phase 1 blocks with an error to the log channel. Every packaged pairing satisfies it.

### Packaged values

All 28 circuits ship with pre-tuned values. They are the same for every league and cannot be overridden.

---

## Weather Pipeline

> **Setting the module up?** The three phases below are what it produces; [Configuring the weather module](docs/how-to/configuring-the-weather-module.md) is the order to configure it in, and [Weather Module Commands](#weather-module-commands) is the command reference.

Three phases fire automatically per round (non-Mystery formats only). There is no command to generate a forecast on demand; `/test-mode advance` is the only manual trigger.

| Phase | Horizon | Configured by | Output |
|-------|---------|---------------|--------|
| Phase 1 | T-5 days | `/weather config phase-1-deadline` | Rain probability coefficient (Rpc) |
| Phase 2 | T-2 days | `/weather config phase-2-deadline` | Rain/mixed/sunny slot per session |
| Phase 3 | T-2 hours | `/weather config phase-3-deadline` | Slot-by-slot weather labels per session |

The horizons shown are the packaged defaults, **not** fixed values — each is configurable, subject to the ordering rule in [Weather Module Commands](#weather-module-commands). A season runs on the values stored when it was approved.

Each phase's message **supersedes** the previous one: the earlier forecast is deleted only once the new one has posted, so a failed publish never leaves a division with no forecast at all. The old forecast's deletion is a job on the change queue: one Discord refuses stops the queue until it is retried, the earlier forecast standing meanwhile; a forecast Discord refuses stops the queue and is tried again as text. Whichever of a round's forecasts still stands is deleted 24 hours after the round starts, each deletion a job — or, if the bot was switched off at that moment, as soon as it starts again — and every message about that deletion names the phase it deletes. A mystery round's notice is taken down the same way, and every message about it calls it the mystery round notice, never a phase; once taken down it is not posted again if the round's date is later amended. An invalidation notice still standing is taken down then too, and every message about it calls it the invalidation notice. A round called off has the forecasts and notices it has posted deleted and its note posted at once; a round whose every session was entered as not held has them deleted like any round's. A division or a season cancelled has every forecast, mystery round notice and invalidation notice still standing in it deleted at once, after its note, whatever became of the round.

**Each phase is drawn, then posted.** The draw is recorded and its calculation written to the log channel in one step, and the forecast posted in a step after it. A forecast whose division has no forecast channel set stops the queue, the notice naming `/weather channel`: set one and press Retry. A forecast a league admin discards is not posted, and its draw stands, recorded and logged. A phase whose turn on the queue comes after its race has started, held behind a stopped queue, is dropped: nothing is drawn or posted for it.

All forecast messages go to each division forecast channel, on a message mentioning that division's role. The mention notifies the role whether the forecast is posted as text or as a picture. A forecast too long for one message is posted in parts, and every part is recorded with it and deleted with it, from the channel it was posted in, even after the division's forecast channel has been changed. Computation logs go to the server log channel.

**Amending a round withdraws its forecasts, and says so.** Where an amendment withdraws a forecast already posted, the forecast channel gets a notice that the forecasts posted for the round no longer stand. It names the round and lists what changed of its track, date and format, each old and new:

```
@Division 1 ⚠️ **Weather Forecast Invalidated**
Round 1 (Suzuka International Racing Course) has been amended, and the forecasts posted for it no longer stand.
**Track:** Silverstone Circuit → Suzuka International Racing Course
**Format:** Normal → Sprint
An updated forecast will be posted automatically.
```

Only the lines of what changed appear, and an empty value reads "not set". A round made a mystery round is told instead that no updated forecast will be posted, and lists no track; once the race has passed, nothing is said of one either way. It begins by mentioning the division's role and notifies that role alone, as a forecast does, so the drivers the forecast reached learn it is withdrawn; a division with no role set gets the notice with no mention, notifying nobody. It is posted as text whatever the image toggle says. Where no forecast was withdrawn, no notice is posted, save where an earlier notice still stands, as below.

The notice comes down once the updated forecast is up, or a mystery round's notice: after it, as a job of its own, so a forecast Discord refuses leaves the notice standing, and a deletion Discord refuses stops the queue until it is retried or discarded. Amend the round again while the notice stands with no forecast beside it, and a new notice names the latest change and pings the role again, the old one deleted once the new one is up; a mystery round whose mystery notice is up, and which stays a mystery round, gets none. It also comes down with the round's forecasts: a day after the round, at a cancellation, when weather is switched off and when test mode is switched off.

**Mystery rounds.** No weather is generated for a Mystery round — nothing is drawn, nothing is
computed, and no calculation is logged. At the Phase 1 horizon your drivers still get a message: a fixed
notice telling them the weather is not pre-generated and will be set by the game at race time. It
tags no division role, since the conditions are unknown to everyone alike. Nothing is posted at the
Phase 2 and Phase 3 horizons. The notice is taken down a day after the round, as a forecast is. A round amended to a mystery round after forecasts were posted gets the invalidation notice first, and this notice takes it down. An amendment or a re-arming that finds that horizon passed and the notice not yet posted posts it at once, while the race is ahead and weather is on. If Discord refuses the notice and a league admin discards it, nothing posts it again.

---

## Running Tests

With the virtualenv from Setup active, and the bot installed into it (`pip install -e .`), which
is how the tests import it:

```bash
pytest
```

The run spreads itself over as many worker processes as the machine has cores and free memory for.
`pytest -n 0` runs it in one process, as a debugger needs.

---

## Architecture

```
src/leaguebot/         The bot, one installed package
  __main__.py          Entry point: builds everything and starts the bot
  utils/               Helpers that know nothing of the bot
  framework/           The bot's machinery: the database and its migrations, the change queue,
                       the scheduler, the log channel
  core/                What every module shares: seasons, divisions, rounds, drivers, teams
  results/             Results & standings
  attendance/          Attendance
  signup/              Signup
  weather/             Weather
  image/               Image generation
                       Each holds a folder for each kind of code it has: cogs/ (slash commands),
                       services/ (rules and database code), models/ (dataclasses and enums),
                       utils/ (helpers), and in framework/ db/
tests/
  core/, results/, …   One folder per module, as under src/leaguebot/
  repository/          The repository's own rules: architecture checks, configuration, tools
  support/             Helpers the tests share
```

Why the code is laid out this way is in `docs/design/architecture.md`.
