# F1 League Racing Bot

A Discord bot that runs a league of the F1 games: its signups, its calendar, its results and its
championship tables. A league may have any number of divisions, each with its own drivers and rounds.

The bot keeps the seasons, divisions, rounds, teams and drivers itself. Everything else is a module,
switched on only if your league wants it:

| Module | What it does |
|---|---|
| **Signup** | Drivers sign up through a private questionnaire, and a league manager approves them |
| **Results & standings** | Takes the results of each round, scores them by your own points tables, and posts the results, the standings and the penalties |
| **Attendance** | Asks drivers before each round whether they are racing, gives empty seats to reserves, and keeps count of who misses races |
| **Weather** | Posts a random forecast for each round, in three steps from days ahead to hours before |
| **Images** | Posts the calendar, lineups, results, standings and more as pictures, in your league's own style |

Made with GitHub Copilot, Spec Kit and Claude, as an experiment.

## Where to read on

**To run a league with the bot**, start with [Setting up the bot for your league](docs/how-to/configuring-the-core-bot.md).
It goes from inviting the bot to the end of a season. Each guide ends with a table of its commands.

| Guide | Covers |
|---|---|
| [Core](docs/how-to/configuring-the-core-bot.md) | The bot's roles and channels, teams, seasons, divisions, rounds and drivers, and backing up |
| [Signup](docs/how-to/configuring-the-signup-module.md) | Opening signups, the questions, approving drivers |
| [Results & standings](docs/how-to/configuring-the-results-module.md) | Points tables, entering results, penalties and appeals |
| [Attendance](docs/how-to/configuring-the-attendance-module.md) | Check-ins, reserves, and what missing a race costs |
| [Weather](docs/how-to/configuring-the-weather-module.md) | When the forecasts are posted, and how they are drawn |
| [Images](docs/how-to/configuring-the-image-module.md) | Choosing what is a picture, and putting in your own artwork |

**For the rest:**

- [Releases](https://github.com/asergio-marques/f1_league_racing_bot/releases): what changed in each version.
- [Specifications](docs/wip-specs/): every rule the bot follows, numbered.
- [Contributing](CONTRIBUTING.md): reporting a problem, running the tests and proposing a change.
- [Test mode](docs/how-to/test-mode.md) and the [design documents](docs/design/): for whoever works on the bot.

## What it needs

- Python 3.12 or higher. 3.13 is recommended, being what the tests run on.
- A bot application of your league's own, from the [Discord Developer Portal](https://discord.com/developers/applications),
  and its token. One bot serves one league, on one Discord server.
- A computer that stays on. While the bot is stopped, nothing is posted.
- [Inkscape](https://inkscape.org/), only for the images module.

## Setup

### 1. Install it

```bash
git clone https://github.com/asergio-marques/f1_league_racing_bot.git
cd f1_league_racing_bot
git checkout v0.5.0            # a release; leave this out for the latest work
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
```

Install into the virtualenv, not system-wide: `requirements.txt` pins the versions the bot was tested
with, and on Debian and Raspberry Pi OS a system-wide install would run it on the system's own.

Every release before `v1.0.0` is a pre-release.

### 2. Configure it

```bash
cp .env.example .env
```

Edit `.env`:

```
BOT_TOKEN=your_discord_bot_token_here
DB_PATH=bot.db
SCHEDULER_DB_PATH=
```

`DB_PATH` is where the league's records are kept. `SCHEDULER_DB_PATH` is where the bot keeps the work
it has scheduled ahead; left empty, that is `scheduler.db` beside the first. The bot creates both files
when it first starts.

### 3. Set the application up on Discord

In the Developer Portal, under **Bot**:

- switch on the two [privileged intents](#privileged-gateway-intents);
- switch off **Public Bot**, so that nobody else can add the bot to a server of theirs.

Then, under **OAuth2 → URL Generator**, make an invitation with the [permissions](#required-permissions)
below, and open it to add the bot to your league's server.

### 4. Start it

```bash
python -m leaguebot
```

Run it from the repository's folder, with the virtualenv active. It writes the version it is running to
its log as it starts. Quote that version when you report a problem.

Then follow [the core guide](docs/how-to/configuring-the-core-bot.md#step-1--tell-the-bot-who-is-in-charge),
which begins with `/bot init`.

### Upgrading

1. Read what is said below of the version you are moving to.
2. Stop the bot, and [back it up](docs/how-to/configuring-the-core-bot.md#backing-up).
3. Fetch the new version: `git fetch --tags`, then `git checkout` with its tag.
4. With the virtualenv active, run `pip install -r requirements.txt` and `pip install -e .` again.
5. Start the bot.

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

**Upgrading to v0.5.0.** The bot refuses to start on a database from `v0.4.0` or earlier. It also became an installed package in v0.5.0. After updating to it, run
`pip install -e .` once in the virtualenv, and start the bot with `python -m leaguebot` rather
than `python src/bot.py`, changing a service's start command to match. Timed work saved by an
earlier version cannot be carried over, because each job names the code it runs by where that code
used to be. Upgrade with no signups open and no season racing, and create the database anew, as
above, before the first start: that deletes the scheduler's job store with it. A job store left in
place holds jobs the bot can no longer run, and one of them can stop the start from finishing. For
the same reason, do not restore a backup saved before v0.5.0: it brings the old job store back with
it.

## Required Permissions

Invite the bot with the scopes `bot` and `applications.commands`, and these permissions:

| Permission | What the bot uses it for |
|---|---|
| **View Channels** | Seeing every channel it posts in or reads |
| **Send Messages** | Everything it posts |
| **Embed Links** | The lineup, the check-in call and the hub |
| **Attach Files** | Posting pictures |
| **Manage Channels** | Creating and deleting signup, submission and amendment channels, and setting who sees the signup channel and the hub |
| **Manage Messages** | Deleting several messages at once, clearing its own old posts, and clearing answers and messages in the channels it creates |
| **Add Reactions** | Marking a typed answer or a pasted result ⏳ while it waits its turn |
| **Read Message History** | Finding its own posts again, to replace or delete them |
| **Manage Roles** | Giving and taking back the driver, division and team roles. The bot's own role must stand above them in the server's list |
| **Mention @everyone, @here, and All Roles** | Pinging your division, manager, league admin and base roles, where a role does not let anyone mention it. The bot never pings everyone |

A channel's own settings can take a permission away. The guides say what each channel needs, and the bot
refuses a channel where it lacks something, naming it.

### Privileged Gateway Intents

Both are switched on in the Developer Portal, under **Bot → Privileged Gateway Intents**:

| Intent | What the bot uses it for |
|---|---|
| **Server Members Intent** | Giving and taking back roles, and noticing a driver leaving |
| **Message Content Intent** | Reading the answers drivers type as they sign up, and the results you paste |

The bot does not start unless both are on.

## Licence

See [LICENSE](LICENSE).
