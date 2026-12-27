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
- A Discord Bot Token ([Discord Developer Portal](https://discord.com/developers/applications)), for a bot application of your league's own: one bot serves one league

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

### Upgrading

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
