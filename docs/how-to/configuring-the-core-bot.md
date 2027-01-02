# Setting up the bot for your league

Everything the bot does sits on top of one thing: a **season**, divided into **divisions**, each running a list of **rounds**. This guide is the **order to do things in**, from an invited bot to a confirmed season racing on Sunday, and on to its end.

It covers only the parts every league needs, whichever features you use. The five optional modules — signup, results & standings, attendance, weather and images — each have their own settings, and this guide tells you when to turn one on, not how to configure it.

Every command of the core bot is listed at the end, under [Commands](#commands), with its options and who may run it. Each module has a guide of its own, which ends the same way:

- **[Setting up the signup module](configuring-the-signup-module.md)** — if you want your drivers enrolling themselves, and help putting the ones who do into teams.
- **[Setting up the results & standings module](configuring-the-results-module.md)** — if you want results submitted, points scored and championship tables kept.
- **[Setting up the attendance module](configuring-the-attendance-module.md)** — if you want the bot asking your drivers whether they are racing, and keeping score of who does not.
- **[Setting up the weather module](configuring-the-weather-module.md)** — if you want generated forecasts before each round.
- **[Setting up the image module](configuring-the-image-module.md)** — if you want the bot posting pictures rather than text.

---

## A note on some words

**Division** — one championship within your league, with its own drivers, its own calendar and its own Discord role. A one-division league is perfectly normal; the bot simply has one of them.

**Tier** — where a division sits in the pecking order. Tier 1 is your top division. Every division needs one, they must all be different, and across the season they must run **1, 2, 3…** with no gaps. Tier is not the same as the division's name: you might call tier 1 "Pro" and tier 2 "Academy".

**Round** — one race weekend in a division's calendar. You never type a round number; the bot works them out by sorting your rounds by date.

**Seat** — one place in a team, held by one driver. Every team but Reserve has two in each division; Reserve has as many as you need. A driver in any other team is a **full-time** driver of that division, and a driver in Reserve is a **reserve**, called up to races as they are needed.

**Principal division** — the highest tier division a driver holds a full-time seat in. A driver can race in more than one division at once — full-time in one, a reserve in others — and this is the one the rules name when only one will do. Somebody full-time in tier 2 who reserves in tier 1 has tier 2 as their principal division; somebody who only ever reserves, or who holds no seat, has none. You never set it. The bot works it out from the seats the driver holds, so it follows along when you place, move or release them.

**Base role** and **driver role** — the league's roles for its people, as against the interaction and league admin roles, which are for the people who run it. The base role is who your members are, and the driver role is who your drivers are right now. See [step 1](#step-1--tell-the-bot-who-is-in-charge).

**Hub** — the one channel every member of your league can use the bot from, rather than only the people running it. The bot keeps a panel of buttons there; see [step 1](#step-1--tell-the-bot-who-is-in-charge).

**Stage** — where a season has got to. This matters more than anything else in this guide, because it decides which commands will even run. A season moves through them in one direction:

| Stage | What happens in it | How it ends |
|---|---|---|
| **Configuration** | You settle the team list, the modules and their settings, and test mode | `/season config-review`, confirmed |
| **Waiting** | Nothing yet — the season waits for its signup window. Skipped where the signup module is off | `/signup open` |
| **Signups** | Drivers sign up | The window closes |
| **Placements** | You build the divisions and calendar, and place the drivers | `/season placements-review`, confirmed |
| **Ongoing** | The season races. A new signup window may open mid-season, and its drivers are placed and confirmed the same way | Every division finishes |
| **Pending completion** | Every division is finished or cancelled | `/season complete` |

A season is **live** from `/season setup` until it is completed, cancelled or aborted, and a server holds one live season at a time. Divisions and rounds are created and deleted only in Placements; once a season is ongoing you can only amend and cancel.

---

## Before you start

**Somebody has to run the bot on a computer.** It is not a service you invite and forget — it is a program that must stay running for forecasts to post and results to be collected. If it is switched off, nothing happens while it is down. Some of it is picked up when it starts again — missed weather phases and mystery round notices, for races still to come, missed check-in calls and last notices whose deadline is still ahead, missed check-in deadlines, the forecasts and check-in messages due to be tidied away a day after a round, a signup window's auto-close timer, a signup left unanswered for 24 hours, and a held signup channel whose 24 hours ran out (deleted even while the signup module is off) are all recovered, a signup close the bot's stop cut off is finished, and so is a change the bot was part-way through, from the first step it had not done — but anything else that came due is simply missed. A command, button or form used just after a restart, while the bot is still catching up, shows "thinking…" (a button that acknowledges itself first just waits) and is answered once the catch-up ends, the commands that act at once rather than on the queue (`/bot pack`, `/bot factory-reset`, `/test-mode backup` save, lock and restore); do not press it again.

Three things have to be done on that computer, by hand, before any command in this guide works. They are covered in [Setup](../../README.md#setup) in the main README:

1. **Install it and give it your bot token** — the token comes from Discord's developer portal and goes in a file called `.env`. The bot application is your league's alone: one bot serves one league.
2. **Set three switches in that same portal** — turn on the *Server Members* and *Message Content* intents, and turn off *Public Bot*. The bot does not start without both intents. See [Privileged Gateway Intents](../../README.md#privileged-gateway-intents). With *Public Bot* off, nobody but the bot's owner can add it to a server.
3. **Start it once.** It builds its own databases on first run — two of them, `bot.db` for your league's records and `scheduler.db` for work it has scheduled ahead. There is nothing to create.

> **If you keep backups, keep both.** `bot.db` on its own is not a complete backup: without `scheduler.db` a restored season still knows its rounds, but every RSVP notice and result submission it was waiting to send has gone. Forecasts need no timer: they are worked out from `bot.db` and fall due on their own. A season under way cannot be approved again, but its scheduled work can be armed again: `/round rearm` does it for a round or a division, and `/season rearm` for the whole season, once the bot is back up (see [Step 13](#step-13--running-the-season)). The safe ways to copy them are under [Backing up](#backing-up). Backups are optional and entirely your choice — but a half-backup is worse than none, because it looks complete.

**Invite it to your league's server, and to no other.** `/bot init` claims the server it runs in. On any other server the bot refuses every command, saying *"⛔ This bot serves another server's league and takes no commands here."*, and ignores everything else that happens there. The computer running it logs a warning, at each start and each time the bot joins a server, for as long as it sits in more than one: remove it from the ones that are not your league's. To move the league, see [Moving the league to another server](#moving-the-league-to-another-server).

**Invite it with the right permissions.** All of them listed under [Required Permissions](../../README.md#required-permissions) are genuinely used, and the two worth checking twice are **Manage Roles** — the bot cannot place a driver without it — and **Mention @everyone, @here, and All Roles**, which it needs to ping a division role, and the manager role when a round's results are due, even though it never pings everyone.

> **The bot's own role must sit above the roles it hands out.** Discord will not let it grant a role positioned above its own, whatever permissions it has. Drag the bot's role up your server's role list before you start assigning drivers.

If somebody else hosts the bot for you, you need their help for those three steps and nothing else. Everything below you do yourself, from Discord.

---

## Step 1 — Tell the bot who is in charge

```
/bot init manager_role:@Stewards league_admin_role:@Owners interaction_channel:#bot-commands log_channel:#bot-logs
```

Four decisions, and they shape everything after:

| What you set | What it means |
|---|---|
| **Manager role** | The role a league manager holds, which a person must hold to command the bot at all |
| **League admin role** | The role a person must hold to govern the bot, and to do anything that cannot be undone |
| **Interaction channel** | The **only** channel the bot accepts commands in |
| **Log channel** | The league's record of who did what: every command, button and form that changes something, or tries to, whether it was carried out, refused, failed, cancelled or left to lapse. The bot also explains itself there — what it worked out, what it could not find, why something fell back |

Run it anywhere, and run it as a server administrator: until it has run there is no command channel to run it in and no league admin role to hold. It is one of five commands on that footing, and the other four are below.

**Give the two roles to different people, or the same people — that is your call.** The league admin role is the smaller circle: it is who may cancel a season, sack a driver or wipe the bot. The manager role is everyone who runs race weekends. Anyone holding the admin role can do everything the manager role can, so there is no need to give somebody both.

**Neither can be `@everyone`.** Every member of the server would then hold it, so `/bot init` refuses it for either role and claims nothing.

**Pick a private channel for logs.** The bot writes a great deal there, and it is written for you, not for your drivers. Each line of the record names the member who acted and what became of it, with the values they set and the ones those replaced, so it is the first place to look when somebody asks who changed something. Commands that only show you something, such as `/season status`, are not recorded.

**Give the bot what it needs in both channels first.** In the interaction channel it needs View Channel and Send Messages, and Attach Files where a lineup or calendar picture is on; in the log channel, View Channel and Send Messages. `/bot init` refuses a channel lacking any of these, naming each permission missing and the channel it is missing in, and both where both fail. It claims nothing when it does, and as no log channel is set yet the refusal goes to the bot host's log alone. It looks again as it claims the server, so a channel that breaks while the command waits refuses it then; run it again once the permission is back.

**Two levels of permission, and both are roles you pick.**

| To run | You need |
|---|---|
| Most commands in this guide | The **manager role** |
| Anything that cannot be undone: `/bot pack`, `/module enable` and `/module disable`, cancelling or deleting a season, division or round, aborting or completing a season, `/team remove`, `/driver sack`, and every `/test-mode` command | The **league admin role** |
| Confirming a season's configuration or its placements, on the button `/season config-review` or `/season placements-review` posts | Whoever ran that review, or the league admin role |
| `/bot init` and the four commands that change one setting | The league admin role **or** Discord's **Administrator** permission, from any channel |
| `/bot factory-reset` | The Discord **server owner**, and nobody else, from any channel |

The league admin role covers everything the manager role does, so whoever holds it can
run everything in this guide without also being given the manager role.

**Discord's own permissions do not come into it.** Administrator and Manage Server govern
your *server*; these two roles govern your *league*, and the bot reads only the roles. The
one exception is the five setup commands in the row above — they take Administrator too,
because they are what repairs the settings everything else depends on. `/bot factory-reset`
stands apart from both roles: it erases the league entire, so it is the server owner's alone.

So the manager role is not a licence to reconfigure the league — it is the gate
everything else sits behind. Drivers do not need it.

**`/bot init` answers at once** that it is saving the bot configuration, and updates that reply once it has. If the save fails, nothing is saved and the reply tells you to run `/bot init` again; with no log channel set yet, the fault is recorded in the bot host's log alone.

**`/bot init` runs once.** Run it a second time and it politely refuses — it will not overwrite what is already there, and of two run at the same moment the one that comes second is refused the same way. To change one of the four settings afterwards, use the command for that setting:

```
/bot log-channel channel:#new-bot-logs
/bot interaction-channel channel:#new-bot-commands
/bot manager-role role:@NewStewards
/bot admin-role role:@NewOwners
```

Each changes that one setting and touches nothing else, answering at once that the change is under way and updating that reply once it has run. Setting `/bot manager-role` or `/bot admin-role` to the role it already holds changes nothing — you're told so, and the hub's permissions are left alone; the two channel commands refuse outright instead if you give them the channel they already hold, and refuse a channel the bot lacks a permission it needs in (the same ones as at `/bot init`), naming each permission missing. Nothing is saved then, and a channel deleted while the command waits is refused as no longer on the server.

**The two roles that run the bot are kept apart from the rest.** `/bot manager-role` and `/bot admin-role` refuse `@everyone`, your base role, your driver role, any team's role, the Reserve team's included, and the role of any division of the season under way, naming what already has the role and changing nothing. The bot hands the driver, team and division roles to drivers itself, so sharing one would make a league admin of every driver you approve or place. One role may still be both the manager role and the league admin role.

> **These work from any channel, and a server administrator can run them.** That is on purpose. They exist for the day something goes wrong with the four settings themselves — somebody deletes the log channel, archives the command channel, or removes one of the two roles. If they needed the command channel or a league role to run, the one thing you could not repair would be the thing that had broken; and if they needed the league admin role, a server that had lost that role could never get it back. So these five, and only these five, also accept Discord's **Administrator** permission. Each of the four may also overtake a stopped job at the head of the league's lane — the stopped job stays stopped, but one of these four asked behind it need not wait with everything else. So may every command that points the bot at a channel; see [When a job stops the queue](#when-a-job-stops-the-queue).
>
> `/bot pack` is **not** one of them. It clears the settings rather than repairing them, so it asks for the league admin role and is given in the command channel like everything else.

To move your league to another server, or to start over from nothing, see [Starting over](#starting-over).

> **A command run in the wrong channel is refused, not ignored.** You get a short message only you can see. If a command seems to do nothing, check which channel you are in first.

**Two more roles, the league's own.** The base role is who your league's members are, and the driver role is who its drivers are right now:

```
/bot base-role role:@Members
/bot driver-role role:@Driver
```

| Role | What it means |
|---|---|
| **Base role** | Who your league's members are. You hand it out — the bot only ever does when it replaces a deleted one, below. With signups on, it decides who can see the signup channel, and it is pinged when signups open |
| **Driver role** | Who your drivers are. The bot grants it when you approve a signup, or, with the signup module off, when you confirm a driver's placement, and takes it back whenever a driver returns to Not Signed Up — turned down, sacked, or at the end of the season |

These are ordinary commands: the manager role runs them, in the command channel. **Once a season's configuration is confirmed they are fixed until that season ends**, so set them first. Make them two different roles: one is who may sign up, the other is who got through. Each command answers at once that the change is under way, then updates that reply once it has run. Setting either role to the role it already holds changes nothing — you're told so, and neither the hub's permissions nor, for the base role, the signup channel's are set again.

**The bot must be able to grant the driver role.** Put the bot's own role above it in your server's role list, and give the bot **Manage Roles**. `/bot driver-role` refuses a role it cannot grant — `@everyone`, a role a bot or subscription manages, or one above its own — and says why.

**Neither can be a role that runs the bot, a team's or a division's.** Both commands refuse the league admin role, the manager role, any team's role and the role of any division of the season under way, saying which it is and changing nothing. The base role may be `@everyone`.

> **A role deleted from the server can be replaced, even mid-season.** Nobody holds a deleted role, so the lock above does not apply to it: run `/bot base-role` or `/bot driver-role` with its replacement. The bot gives the new role to every current driver and names anyone it could not give it to; with the signup module off, a new driver role goes only to drivers whose placement is confirmed, the others being given it when theirs is. For the base role, give it to your other members yourself — the bot knows only its drivers. Until you do, signups cannot be opened: `/signup open` refuses while either role is gone, or while the bot cannot grant the driver role. Where the grant itself fails outright, the role is still saved — you're told it's saved but could not be given to the drivers, to give it to them by hand.

**A hub for your members, if you want one.** Every command here is for the people running the league. The hub is a channel for everybody else: the bot keeps a single panel of buttons there, and anyone who can see the channel can press them.

```
/bot hub-channel channel:#league-hub
```

It is visible to your base role — or to every member, if you have not set one — and to both league roles, and nobody but the bot can post there. Change any of those roles later and the hub follows. Give it a channel of its own: setting the hub replaces that channel's permissions. The bot needs View Channel, Send Messages, Embed Links, Manage Channel and Manage Permissions there; with any missing the command is refused before anything is changed, naming each permission missing. The panel starts with **About**, which tells whoever presses it which bot this is, which version it runs and when that version was made; modules add their options to it as they are built. The panel is posted, and brought up to date, as a job of the change queue: a panel Discord refuses stops the queue (see [When a job stops the queue](#when-a-job-stops-the-queue)) and the hub stays set. Moving the hub posts the panel in the new channel before it is deleted from the old.

The command is itself a change on the queue: you are told at once that it is under way, and that reply is updated once it has run. Like every command that sets a channel, it runs even while the queue is stopped at a job, which stays stopped. Where the hub's permissions cannot be set at all — a fault of the bot's own, not Discord refusing one — the hub is still set, and the reply adds that its permissions could not be updated.

**One team already exists.** Your team list always holds the **Reserve** team, which has unlimited seats and belongs to every division. You cannot remove or rename it. Nothing else ships with the bot — your team list starts empty apart from it.

---

## Step 2 — Turn on the modules you want

```
/module enable results
```

Five modules, **all off to begin with**. The bot works without any of them, but a bare bot only holds a calendar.

| Module | What it adds |
|---|---|
| `signup` | A sign-up process drivers work through themselves, in their own private channel — see [its own guide](configuring-the-signup-module.md) |
| `results` | Result submission, points, standings, penalties and appeals — see [its own guide](configuring-the-results-module.md) |
| `attendance` | Check-in calls before a race, attendance records, and penalties for missing one — see [its own guide](configuring-the-attendance-module.md) |
| `weather` | Generated forecasts published in three phases before each round — see [its own guide](configuring-the-weather-module.md) |
| `images` | Posts pictures instead of text — see [its own guide](configuring-the-image-module.md) |

**Order matters, and so does timing:**

| Module | The rule |
|---|---|
| `attendance` | Turn `results` on first. Attendance is refused without it |
| `signup` | Switched on or off only with no season, or while the season is in configuration. Confirming the configuration fixes it |
| `weather`, `results`, `attendance`, `images` | Cannot be turned **on** once a season's placements are confirmed. Decide before then |
| Any module | Cannot be turned **off** while a season is pending completion |

> **Turning one off is not guarded the way turning it on is.** No module can be *enabled* mid-season, but `results` and `attendance` can still be *disabled* mid-season. Turning `results` off asks you first, naming what it costs, with **🔌 Disable and delete the results** and **Keep it**, and it is the expensive one — mid-season it deletes the season's results entire. Turning `attendance` off asks nothing.

**Each switch answers at once** that the module is being turned on or off, and updates that reply once it has run. A switch waiting its turn is judged again as it starts: one asked before a season's placements were confirmed, say, is refused if they have been confirmed by the time it runs.

> **Turning `results` off takes `attendance` with it.** If attendance is on, the bot warns you what the cascade will take and disables nothing until you press **🔌 Disable both**; you are told at once that the change is under way, that message is then updated to name both modules, and the log channel records it as well.

> **And if a season is running, turning `results` off destroys that season's championship.** Every classification recorded, every standing computed from them, and every results and standings message already posted are deleted; every round still waiting on results, report verdicts or appeal verdicts is closed as having run without results, which is what lets you complete the season afterwards. Every penalty and appeal verdict already announced is removed from the verdicts channel with them; auto-sack and auto-reserve announcements stay. Your points configurations, your division channels and your standings setting are kept. You are warned and must confirm, and none of it can be undone. Once you have, the bot tells you at once that it is turning `results` off and updates that message with what went; if it takes longer, the log channel says so. If a removal fails, the queue stops there: see [When a job stops the queue](#when-a-job-stops-the-queue). See [Configuring the results module](configuring-the-results-module.md).

**Turning a module off clears less than you would expect.** The signup module keeps its channel, its time slots and its question settings, and leaves the channel hidden as it was, taking only Send Messages off the manager role and the league admin role there and putting it back, once it has checked the channel, when you switch it on; the base role and the driver role are the league's, and no module's switch touches them. Of the rest, `attendance`, `weather`, `results` and `images` forget no *configuration* at all — every channel, timing, deadline, penalty value and points configuration survives, and the module comes back as it was, once its kept channels are checked: a channel deleted meanwhile, or given to another setting while the module was off, is named for you to set again, and one the bot cannot use keeps the module off until you put it right. Until it is switched back on, the module's lines in the placements review may still show a channel another setting has taken. Only a first switch-on gives the packaged values. What `results` does destroy, where a season is running, is that season's results themselves, which are not configuration; see the call-out above. What weather does do is cancel its own scheduled jobs — the forecasts for every remaining round. Switched off mid-season, `weather` and `attendance` also take down what they left standing: each division with a forecast or a check-in call still posted gets a silent note in that channel saying it is no longer valid, and the forecasts or calls are then deleted; see [Setting up the weather module](configuring-the-weather-module.md) and [Setting up the attendance module](configuring-the-attendance-module.md). Turning a module off stops that module's work and nobody else's: the jobs belonging to the modules you left on go on running.

Each module then has its own configuration, which is not covered here. Follow its guide, linked in the table at the head of this step.

> **Decide now, not later.** Signup is fixed the moment a season's configuration is confirmed (all but its time slots, which can change until signups first open), and none of the other four can be turned *on* once its placements are. Turning `results` or `attendance` off mid-season does real and irreversible damage — `results` deletes the season's championship outright — and each module you turn on adds to what confirming a season demands of you. This step being early is not an accident.

---

## Step 3 — Build your team list

```
/team add
/team list
```

`/team add` opens a form. It asks for three things, and each does one job:

| | What it is for |
|---|---|
| **Shorthand** — `IND` | What you **type**: commands and the team column of a results submission. It is also the filename of the team's badge. At most 16 characters. |
| **Full name** — `India Motorsport` | What is **shown**: every post, every graphic, every reply. At most 32 characters, no two teams may share one, and none may be `Unseated`, the word the standings and the attendance sheet show for a driver holding no seat. |
| **Role** — `@India Motorsport` | Granted to a driver when you seat them, taken away when you do not. |

A team belongs to the **server**, not to a season, so you do this once and it carries forward. **One role, one team:** a role another team already holds, the Reserve team included, is refused, and so are your league admin, manager, base and driver roles and the role of any division of the season under way. The role must also be one the bot can grant — not `@everyone`, not a role managed by Discord or a bot, and not one sitting above the bot's own highest role; each is refused as you choose it, saying why.

> **You never type a role to name a team.** Every command that takes a team suggests the shorthands as you type, showing the full name beside each, in alphabetical order of the full names, and a role mention typed in its place is refused.

**The rules for a team's names** are checked the moment you set them:

- Both names may hold only letters (accented letters included), digits, spaces, `_` and `-`, with at least one letter or digit. So there is no room for a comma, an emoji, a mention or other punctuation, nor for a modifier letter such as `ʼ` or `ー`, which does not count as a letter.
- Neither may be wrapped in underscores, as `__GP__` is: Discord reads that as formatting.
- A **full name** is at most 32 characters, no two teams may share one, whatever the capitals, and none may be `Unseated`.
- A **shorthand** is at most 16 characters. It may begin with a digit.
- **A shorthand has to stay distinct once it is turned into a filename**: lower case, accents dropped, and every run of anything but letters and digits made one underscore. `Golf GP` becomes `golf_gp`, so `Golf-GP` beside it is refused, as both would draw the same badge. `reserve` is kept for the Reserve team.
- A shorthand may not be another team's full name, nor a full name another team's shorthand. One team's own two names may be the same word.

> **These rules apply whether or not you ever use pictures.** A name is only cheap to fix at the moment you set it, so the bot constrains it then, rather than leaving you stuck with a name you cannot correct without losing that team's history.

**Set the Reserve team's role too, if your league runs with reserves:**

```
/team modify team:Reserve
```

Its form holds the **Role** alone: choose `@Reserve` in it and submit. The Reserve team's names are not yours to change, and the form never offers them.

**The role is what says whether you run with reserves.** While Reserve has no role, the bot seats nobody there, heads no Reserve block on the lineup or the check-in call, places no reserves at the check-in deadline, and will not set auto-reserve: see [Running without reserves](#running-without-reserves). The season reviews do not remind you, so set the role before placing anyone if you want reserves. Emptying the field clears the role, which you can do until placements are confirmed, once nobody sits in Reserve. From then it can only be replaced, though a league that started without reserves may still set one and start using them.

Every division you create later is built from this list, each team with **two seats**, and keeps the names the team held then. Build the list before you confirm a season's configuration: from that moment until the season ends, `/team add` and `/team remove` are refused, and so are the two names in `/team modify`.

**`/team modify` is how a team changes.** Name the team by its shorthand and it opens a form filled with what the team holds now; change what you like and submit. The two names may change only while the list is open, as above. A team's role is the exception — if a role is deleted from the server, point the team at its replacement in any state but pending completion. (By then nothing is being raced and completing the season revokes every team role anyway, so the repair waits for the next season.) Every driver already seated in the team moves to the new role with it, and the rounds the team has already raced stay its own — a result records the team, never its role or its name. If you change the shorthand, the reply tells you the badge filename to rename.

**Each change to the list answers at once** — "Adding **…**", "Removing **…**", "Changing **…**", "Setting the Reserve team's role" — and updates that reply once it has run. It is judged again as it starts, so a role deleted from the server while it waited, a name another team took meanwhile, or a season whose configuration was confirmed meanwhile refuses it then, and a `/team modify` form submitted once the season has reached pending completion is refused. Where a team's role changes, its seated drivers are moved to the new one a driver at a time: the reply counts only those moved in full, and names under **⚠️ Done, but on Discord:** any whose role Discord would not give or take, for you to set by hand. The new role stands either way.

Use `/team list` to see the whole list — each team as *full name — `shorthand` → @role* — and `/team lineup` once drivers are placed. Both list the teams alphabetically by full name, ignoring case, the Reserve team last.

`/team lineup` answers you alone, unless you set `public` to post it where you gave the command. A lineup it cannot show is refused to you alone either way.

### Running without reserves

**A Reserve team with no role means your league runs without reserves.** A role since deleted from the server still counts as held, so replace it rather than leave it. Without reserves:

- no driver is placed in Reserve: `/driver assign`, a line of `/driver assign-bulk`, `/driver move` and an auto-reserve are refused, and the team is not suggested as you type;
- the lineup, the check-in call and the previews carry no Reserve heading;
- the check-in deadline closes the check-in and posts nothing;
- `/attendance config autoreserve` cannot be set, and a season cannot be confirmed with it on.

The signup wizard still asks each driver whether they want to be Full-Time or Reserve.

---

## Step 4 — Look at the circuit list

```
/track list
```

The bot carries **28 circuits**, each with an ID and a full name — `12` is Silverstone Circuit, `22` is Autódromo José Carlos Pace. You use either when adding a round, and autocomplete offers them as you type. Picking a suggestion is the easiest route, but you are not tied to it: the ID on its own, the name in any capitalisation, and the whole line as the dropdown shows it (`12 – Silverstone Circuit`) all work, so retyping or pasting an entry is safe. Where an ID and a name appear together, the ID decides.

**The list is fixed.** You cannot add a circuit of your own, rename one, or change how wet the bot thinks it is. Each circuit's rainfall behaviour ships with the bot and is the same for every league.

Worth a look now rather than mid-way through building a calendar, because the names are the official circuit names rather than country names, and they are what a round is stored under.

| ID | Circuit | Grand Prix |
|---|---|---|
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

---

## Step 5 — Start the season

```
/season setup game_edition:25
```

The game edition is the year of the F1 game you are racing on — `25` for F1 25. The bot numbers the season for you, and dates its start to today's date in UTC.

It answers at once that it is starting the season setup, and updates that reply once the season is begun. It is refused while another season is live — one still being set up names `/season abort` (before its signup window opens) and `/season cancel`, the ways to throw it away — and is judged again as it starts, so a season begun in the meantime refuses it then.

The season is now **in configuration**. Nothing you do from here is live until its placements are confirmed.

**This is the last moment steps 2 and 3 are open.** Configuration is where the season's settings are decided, and confirming it fixes them until the season ends:

- the **team list** — `/team add`, `/team remove`, and the two names in `/team modify`;
- the **signup module** — turning it on or off, and every setting in [its guide](configuring-the-signup-module.md);
- **test mode**, which can be switched on or off only now — see [Testing with test mode](test-mode.md);
- and the game edition you just gave.

The other modules' settings stay open after confirmation, but none of them can be turned **on** once placements are confirmed. If your league attaches points configurations to its seasons, attach them now — see [Configuring the results module](configuring-the-results-module.md).

---

## Step 6 — Confirm the configuration

```
/season config-review
```

The bot posts the configuration to the channel, a message per subject: test mode, each module on or off with whether that can still change, the team list with its roles, and the settings of each module you turned on — signup, attendance, the points configurations attached, the weather deadlines and the image outputs — in the same words the placements review uses later. With the image module off, the image outputs message is still there and holds one line, the nationality switch (*✅ Nationality switch: on*), which governs a league whose image module is off. Then it checks everything that can be checked before the season has any divisions:

| The check | Only with |
|---|---|
| The signup channel, and the league's base role and driver role, are set; the signup channel is still on the server and the bot holds what it needs there; both roles are still on the server; the bot can grant the driver role | `signup` |
| Every team's shorthand can be used | — |
| A points configuration is attached, every attached one exists, and each is in order | `results` |
| Inkscape is installed, every template a switched-on output draws is valid, every colour slot a drawing uses has a colour, and the driver-photo setting could fetch something | `images` |

Anything wrong is listed with the command that fixes it, and no button is offered. Put it right and review again.

Your reply says it is under way, then *✅ Configuration review posted.* once the review is up. Where nothing is wrong, the review ends by asking whether you confirm the configuration, with a **Confirm** button beneath it. It is governed exactly as the placements button in step 12 is — who may press it, the five minutes, the refusal if anything changed since the report, and a press turned away for any other reason leaving the review up for you to put it right and press again, unless the season has changed meanwhile, which closes it; a press from someone who may not confirm, one made while another is being worked or one made while a confirmation is already in hand leaves it as it was.

**Your press is answered at once**: Discord shows "thinking…", privately, while the checks run, and then the acknowledgement ("⏳ Confirming season 3's configuration. …", naming its job) or a refusal takes its place, and the confirmation is carried out on the change queue. The review comes down once the queue has accepted the press. A second press while that confirmation is waiting, running or stopped confirms nothing and is told so. If its save fails it stops the queue (see [When a job stops the queue](#when-a-job-stops-the-queue)); if a league admin discards it, nothing has been confirmed and the season is still in configuration, so run `/season config-review` again.

When it goes through, the season moves on:

- **With the signup module on**, to **Waiting** — its signup window is yours to open next, in step 7.
- **With the signup module off**, straight to **Placements** — skip to step 8.

> **Every one of these checks runs again when you confirm placements.** Only the signup settings, save the time slots, and the team list are fixed at this point, so a points configuration or a template can still go wrong in between — and the placements review will say so.

---

## Step 7 — Take signups

```
/signup open
```

Skip this step if the signup module is off. Opening the window moves the season to **Signups**; closing it — with `/signup close`, or at the close time you set — moves it to **Placements**. Everything in between is the signup module's job, and [its guide](configuring-the-signup-module.md) covers it.

---

## Step 8 — Build the season

The season is now **in placements**. This is when the calendar is built, because it is only now that you know how many drivers signed up and how many divisions they fill.

### Add your divisions

```
/division add name:Pro role:@Pro Division tier:1
/division add name:Academy role:@Academy tier:2
```

All three are required. Tiers must be unique, and by the time you confirm placements they must run 1, 2, 3… with no gaps — so if you delete your tier 2 division, something has to become tier 2.

**A division's role is its own.** The bot gives it to every driver placed in the division, so `/division add`, `/division duplicate` and `/division amend` refuse your league admin, manager, base and driver roles, any team's role, the Reserve team's included, and another division's, naming what already has it. A cancelled division keeps its role until the season ends. The role must also be one the bot can grant — not `@everyone`, not a role managed by Discord or a bot, and not one sitting above the bot's own highest role — and none is while the bot lacks **Manage Roles**. Each refusal says why and changes nothing. Whether the bot can grant the role is judged as you give the command; what already has it is judged again when the command runs.

**Keep the name plain.** A division's name heads everything the bot posts for it, text and pictures alike, so it cannot hold an emoji, Discord formatting such as `**bold**`, a role mention, a mention of a member, `@everyone` or `@here`. The same goes for every command that names or renames one.

If two divisions race the same calendar at different times, build the first one fully and then:

```
/division duplicate source_name:Pro new_name:Academy role:@Academy tier:2 hour_offset:2
```

That copies every round across and shifts each by the offset you give. Far quicker than typing a second calendar. There are two offsets — `day_offset` and `hour_offset` — and you can use either or both. Both may be negative; only `hour_offset` accepts a decimal.

Got something wrong? Until placements are confirmed you can fix any of it:

| Command | Use it to |
|---|---|
| `/division amend` | Change a division's name, tier or role — one, two or all three at once |
| `/division rename` | Change only the name |
| `/division delete` | Remove a division and all its rounds (unassign its drivers first: a division with a driver placed in it cannot be deleted) |

Once the season is being raced, `/division amend` does one thing only: it replaces [a division role deleted from the server](#replacing-a-deleted-division-role).

> **`/division add` is refused outside placements.** A season still in configuration, or waiting on or taking its signups, has no divisions yet — confirm the configuration and close the window first.

**Each of these answers at once**, naming what it is doing ("⏳ Adding division **Pro** (Tier 1). …"), and updates that reply once it has run; so do the round commands below. Each is judged again as it starts, so a name or tier taken by a change asked ahead of it, or a division deleted meanwhile, refuses it then. If its save fails it stops the queue (see [When a job stops the queue](#when-a-job-stops-the-queue)); if a league admin discards it, nothing of it was done, and the reply says so and to run the command again.

### Add the rounds

```
/round add division_name:Pro format:NORMAL scheduled_at:2026-03-08T20:00:00 track:12
```

Four things to know:

- **Times are UTC**, always, in the form `YYYY-MM-DDTHH:MM:SS`. Give one with a zone, such as `2026-06-14T20:00+02:00`, and the bot converts it to UTC for you. When the bot posts a time to your drivers it converts it to each person's own local time, so put in the real UTC time and let it do that.
- **You never give a round number.** The bot sorts the division's rounds by date and numbers them. Add a round in the middle later and everything after it renumbers itself.
- **Four formats**: `NORMAL`, `SPRINT`, `MYSTERY` and `ENDURANCE`. You type the format rather than picking it from a list — case does not matter, but a name that is not one of the four is refused. Only `track` offers autocomplete.
- **A `MYSTERY` round takes no track**, and every other format must have one. That is the whole point of a mystery round: the circuit is kept secret until the weekend.

`/round delete` removes one while the season is in placements, and renumbers what remains. `/round amend` changes one's track, time or format, and its reply names the round by its number after any renumbering.

> **Two rounds in the same division cannot share a date and time.** The command refuses the second one and names the round already sitting there, and `/round amend` likewise refuses moving a round onto another's time. A cancelled round does not hold its time: you can move a round onto it, and the cancelled round keeps the lower number. Confirming placements refuses such a season too, so this only saves you finding out later — duplicating a division with an offset of zero is the usual way it happens.

### Or paste the whole calendar at once

A full season is twenty-odd rounds per division, and adding them one command at a time is slow. Two commands take the lot in one go.

**`/round add-bulk`** takes a division name and opens a box. One round per line, times in UTC:

```
2026-03-08T20:00, Normal, 12
2026-03-15T20:00, Sprint, Hungaroring
2026-03-22T20:00, Mystery
```

Same rules as `/round add` — the track can be an ID, a name, or the `12 – Silverstone Circuit` form, and a `MYSTERY` round must leave it out. The box holds 2000 characters, which is a full season and more if you use track IDs, and rather less if you write the circuit names out in full.

**`/round add-xml`** takes no parameters and covers several divisions at once. Its one difference is worth the trouble: each round states its **local** time and the zone it is in, and the bot works out UTC for you.

```xml
<config>
  <division name="Pro">
    <round>
      <datetime>2026-03-08T20:00</datetime>
      <timezone>Europe/Lisbon</timezone>
      <format>Normal</format>
      <track>12</track>
    </round>
  </division>
</config>
```

Zone names are the IANA ones — `Europe/Lisbon`, `America/Sao_Paulo` — and must be spelled exactly, capitals included. Rounds can be in any order. About 23 rounds fit in the box, so a long season goes in over two runs.

Three things to know about both:

- **They add, never replace.** Running one twice does not wipe the first batch, which is what makes splitting a long calendar across runs safe.
- **One bad line rejects the whole thing.** Nothing is added and every problem is listed at once, with the line number. Fix the text and paste it again — that is the intended way to use them, and it is why nothing is half-applied.
- **`add-bulk` sidesteps daylight saving entirely** by taking UTC. If a round of yours falls near the weekend the clocks change, that is the safer command: a local time in the hour a clock skips forward does not exist, and the bot will take it at face value rather than querying it.

---

## Step 9 — Point each division at its channels

The bot posts nothing to a channel you have not named. Two channels are yours to set whatever else you use:

```
/division calendar-channel name:Pro channel:#pro-calendar
/division lineup-channel name:Pro channel:#pro-lineup
```

They are set **per division**, so a league with three divisions sets three of each. Each answers at once ("⏳ Setting the lineup channel for **Pro** to #pro-lineup. …") and updates that reply once it has run. It is judged again as it starts — a division deleted, a season ended or a channel taken by another job meanwhile refuses it then — and a division renamed meanwhile still gets its channel.

The bot needs permissions in each channel, and a channel can take away what the server gave it. The lineup channel needs View Channel, Send Messages and Embed Links, and the calendar channel View Channel and Send Messages; either also needs Attach Files while its picture is on. **A command that sets a channel checks this when you run it**, and again as it starts: it refuses a channel where the bot lacks any, naming each permission missing and changing nothing, so you give the bot them there or pick another channel. Where the bot cannot tell, because Discord does not answer, the channel is saved. Each module's guide names what its own channels need.

The other six belong to modules, and each is set by its module's own command. Set the ones whose module you turned on in step 2:

| Command | Needs this module | Carries |
|---|---|---|
| `/weather channel` | `weather` | Forecasts, and a silent note when a round is cancelled |
| `/results channel results` | `results` | Session results |
| `/results channel standings` | `results` | The championship tables |
| `/results channel verdicts` | `results` | Penalty and appeal verdicts |
| `/attendance channel rsvp` | `attendance` | Check-in calls |
| `/attendance channel attendance` | `attendance` | The attendance sheet |

**Confirming placements will refuse a season that is missing any of these** — the calendar and lineup channels for every division, and the six for every enabled module — so it is cheaper to do them all now than to discover it at step 12. A channel set and since deleted from the server counts as missing, and so does one the bot can no longer see or post in, or has lost a permission it needs in: it is named with the permission it lacks ("**Pro**'s lineup channel is missing permissions the bot needs there: Embed Links"), and you give the bot the permission back or set another channel. Confirming a mid-season window's placements checks them all again.

> **A channel can be repointed at any stage of the season.** If one is deleted mid-season, run the same command with its replacement; nothing about the season has to be undone. Every one of the eight commands runs even while the queue is stopped at a job — that job stays stopped — so a post stopped for want of its channel is put right by setting the channel and then pressing Retry on its notice. The channels belong to that season: once it ends they no longer count, and the next season's divisions are given their own.

> **A channel does one job.** Every one of these commands refuses a channel that is already set as something else — including your `/bot init` command and log channels, your signup channel, and the same kind of channel in another division. A two-division league therefore needs its own results channel for each, its own calendar channel for each, and so on. The one exception is a channel kept by a module that is switched off: another setting may take it, and the module gives it up when you switch it on, naming it for you to set again.
>
> It is not tidiness. Several of these postings **replace** the message they put up last, finding it by an id they store against the channel — so two purposes sharing a channel is how a lineup comes to delete a standings table.
>
> Setting a channel to the value it already has is refused too, but says so plainly rather than reporting a clash: nothing else holds it, and nothing is changed.

---

## Step 10 — Place your drivers

```
/driver assign user:@Alice division:1 team:ECH
/driver unassign division:1 user:@Alice
/driver reject user:@Bob
/driver reject account:<@123456789012345678>
/driver assign-bulk
/driver nationality user:@Alice nationality:British
```

Every driver the signup window let through is **Unassigned**, and each of them has to be **settled** before placements can be confirmed: placed in a team with `/driver assign`, or turned down with `/driver reject`. A signup still awaiting approval, or sent back for a correction, is unsettled too — finish reviewing it. [The signup guide](configuring-the-signup-module.md) covers reading the queue and its seeds.

**With the signup module off there is no signup, so no one is Unassigned.** `/driver assign` places a member straight from Not Signed Up, giving the bot a profile for them as it does: name the member and the seat, and they are placed. Take back a placement with `/driver unassign`, and when it was the driver's last they return to Not Signed Up. `/driver reject` then turns down a driver holding only placements not yet confirmed, removing every one and freeing its seats.

**A placement is not live until it is confirmed.** Nothing is granted and nothing is posted when you assign: the division and team roles (and, with the signup module off, the driver role) are handed out, and every lineup posted, when you confirm placements in step 12. Until then, `/driver unassign` takes a placement back without trace.

A driver may hold one seat per division. A team runs out of seats; the Reserve team always has room, but takes nobody while it has no role.

**With the signup module off, you give each driver's nationality yourself.** The wizard that would have asked is not running, so a flag on the lineup, the standings and the other graphics comes from `/driver nationality user:@Alice nationality:British` — a nationality, a country or `other`, offered as you type — and `/driver nationality user:@Alice` with no value clears it. The member needs a profile first, which `/driver assign` gives; any stage of the season will do, and nothing is redrawn when it changes, the next graphic showing it. With the signup module on the command is refused: the nationality is the one the approved signup gave. It is refused too while the league's nationality switch is off (`/images config nationality-toggle`, whose state the configuration review states even with the image module off), since a league that accepts none has none to set.

**To seat a whole grid at once, `/driver assign-bulk`.** It opens a box: paste one driver to a line, `<@driver>, division, team`, with the division by its tier number or name and the team by its shorthand, and every driver is placed in the order of the list, or none is. Each line is judged as `/driver assign` judges it and against the lines above it too, so a driver listed twice for one division, or more drivers than a team has seats, has the later lines refused. The list is refused at the first of three checks it fails, each naming every line at fault of its kind by number and reason: a line that cannot be read; a driver, division or team not found (a driver with no profile, or one who has left the server, among them); then what the seats, the drivers' states, test mode and the templates allow, and whether a driver has left the server since the list was sent. Once the lines are read, and before any is looked up, a season whose stage places no drivers, or an archived one, refuses the whole list once, naming no line. Correct those lines and paste again; correcting one kind may bring the refusal of the next, and nothing was placed. The box holds about a hundred lines, so a larger grid goes in two pastes. To get a driver's mention, type `@` and pick them in an ordinary message, or copy their ID and write it as `<@ID>`. Like `/driver assign`, it grants and posts nothing for a driver not yet seated until placements are confirmed in step 12; a line giving a driver who holds a confirmed seat a further one mid-season is confirmed at once, and its roles are given and its division's lineup posted once the list is saved. Mid-season, a line for a driver holding no confirmed seat is refused by its number outside the placements of a closed signup window.

**Each of the three answers at once** — "Assigning **`Alice`** to **Echo Racing** in **Pro**", "Unassigning …", "Turning down **`Bob`**" — and updates that reply once it has run, judged again as it starts: a seat filled, a season moved on, a driver no longer Unassigned or a driver being assigned who has left the server meanwhile refuses it then. `/driver reject` takes the driver role back once the driver is turned down (with the signup module off none is taken, none having been given); where Discord refuses that, the reply says so under **⚠️ Done, but on Discord:**, for you to take it by hand, and the rejection stands. With the signup module on, a rejection also withdraws the approval of the driver's signup. If a save fails it stops the queue (see [When a job stops the queue](#when-a-job-stops-the-queue)); if a league admin discards it, nothing was changed, and the reply says so and to run the command again.

**A driver who has left the server is settled by typing their mention.** Discord's member field no longer offers them, so `/driver reject`, `/driver unassign`, `/driver release` and `/driver sack` take `account` in place of `user`: a mention typed as `<@ID>`, of any account they have raced under. Give one of the two, not both. `/signup unassigned list` shows the ID of a driver still to be settled, and the log channel's *Driver left server* line gives the mention of one who was approved or placed. The reply says that they have left the server, and no role is taken. With the signup module on, `/driver unassign` returns them to Unassigned, so turn them down with `/driver reject` as well. `/driver assign`, `/driver assign-bulk`, `/driver move` and `/driver nationality` refuse a driver who has left, also where they leave while the change waits its turn.

With test mode on, a fake driver is created by `/test-mode roster add`, signed up by `/signup start` and placed here once approved (with the signup module off, placed here straight away), and `/driver assign` and `/driver assign-bulk` are refused for real ones, a member with no profile among them. Every `/driver` command then names its driver by mention (a pasted list too), and acts on a fake driver as on a real one — see [Testing with test mode](test-mode.md).

---

## Step 11 — Review the placements

```
/season placements-review
```

The bot posts the whole season to the channel, **as several messages rather than one**:

1. The season, and each module on or off, in the same words as the configuration review. Approving fixes every module but signup (which the configuration's confirmation fixed): one left off stays off, and one switched off later stays off.
2. Signup settings.
3. Attendance settings.
4. Points configurations.
5. Weather deadlines.
6. Image outputs — which of the nine are on, and what is wrong with any that are not. With the image module off, the nationality switch alone.

Then a block per division giving its role, its channels, its full calendar and its lineup.

With the image module on and the calendar or lineup output switched on, that division's calendar and lineup arrive as the drawn pictures rather than as text, so what you approve is what your league will actually receive. See [Configuring the image module](configuring-the-image-module.md) for the switches. A picture that cannot be drawn takes the **Approve** button away until you fix it. So does anything else the image module's own checks find, though the review draws only those two pictures: the program that draws them missing, a drawing for another output you have switched on that will not load, a lineup drawing too small for one of your divisions, a driver-photo setting that could never fetch anything, and — if you have turned per-tier colours on — a colour slot one of your drawings uses that a division has no colour for. The review names each.

A module you have not switched on has no settings to show, so its message is simply not posted — six is the most you will see, not the number you should expect. The image outputs are the exception: with the image module off, their message states the nationality switch alone.

Read it properly. It is the last look you get at the season as a whole before it goes live, and it names anything that will stop confirmation.

> **A calendar with dates behind you takes the button away.** Two things can be wrong with a season's dates, and each division's calendar in the review carries its own:
>
> - **A round that has already run.** Its result submission would be opened late, at once, and not at the round's start. This applies **whatever modules you run** — a league with neither weather nor attendance has no windows to miss, but it has this one.
> - **A round already inside one of its windows** — its check-in call or a weather phase deadline fell due before you ran the review. See [Configuring the attendance module](configuring-the-attendance-module.md) and [Configuring the weather module](configuring-the-weather-module.md) for the timings this applies to.
>
> Only the **latest** round of each kind is named, beside that division's calendar. Every earlier round is implied by it: put that round right and you have put all of them right. Move the round with `/round amend`, or for a window shorten the window instead, then review again. Either way you get no **Approve** button until it is settled.
>
> The confirmation checks it a second time, because the review stands for five minutes and a round can cross a window while it is sitting there. So you can also meet this as a refusal on the button itself, having seen nothing wrong in the report.

**And every signup must be settled.** A driver still Unassigned, awaiting approval or correcting their signup takes the button away. The review lists each of them by name, in its public report, so that anyone reading it can see who is still waiting — go back to step 10. It says of one who has left the server that they have (*Alice — not yet placed, and has left the server*), as do the mid-season review and a refused confirmation.

---

## Step 12 — Confirm the placements

The review ends by asking whether you accept the season, with a **✅ Approve** button beneath it. Press it. **No command does it for you** — approving commits your season, and the review is the evidence it is committed on, so the two are deliberately one action.

**You can press it if you ran the review, or if you hold the league admin role.** Anybody else who presses is told privately that they cannot, and nothing is approved. Running the review needs only the manager role, so you may well be able to review a season you cannot approve — that is why the question is posted where everyone can see it rather than to you alone. Show it to a league admin and they can answer it from the same message.

> **The review is posted on the change queue**: a notice that the graphics are being drawn, the report, then for each division its banner, its configuration and its pictures, then the unsettled signups, and last the question with its button. Each picture stands in its own division's block, and the notice goes once the last picture is up. Your reply says it is under way. A picture that will not draw withholds the question altogether, and you are told privately which one failed. A picture that drew, but not exactly as your templates and artwork asked, is named in your reply: it ends with **⚠️ Image notices**, each picture (*Pro calendar*, *Pro lineup*) with a *see them in the log* link to the log message holding its notices, and each notice beneath. Your reply opens *✅ Placements review posted.*, the notices beneath it where there are any.
>
> **The button stands for five minutes from when the question appears, and only for the season it was posted for.** Pressing it — even a press that is turned away — does not buy more time. When they pass, the message is deleted and replaced by one mentioning you to say the review has expired — run `/season placements-review` again. If the bot restarts while a review is waiting, the same thing happens as soon as it comes back up, report and all, because the five minutes cannot have run while it was off. A press after the five minutes is refused and recorded, even while the queue is stopped, and a season that changed while the review waited on the queue is refused too.
>
> **Under test mode the approval first asks whether to save the databases.** Each answer changes that question where it stands, with no buttons left: *"💾 Saving the databases, then approving."*, *"✅ Approving without saving."* or *"❌ Cancelled. Nothing was approved or saved from this question."* If the review expires while the question waits, the question itself says that nothing was approved from it, and to run `/season placements-review` again if it is still needed.
>
> If your press is turned away — a date gone by, a channel missing, anything else the approval checks — or you cancel at the backup question, or it fails on a fault in the bot, the review and its button stay: put it right and press again until the five minutes are up. The exception is a press turned away or cancelled once your season has changed since the report was drawn up, which closes the review, as below. A press turned away before the season is looked at — from someone who may not approve, while another press is being worked, or while an approval is already in hand — leaves the review as it was. Otherwise only a press the bot takes in hand clears it. Press once and wait: while your press is being worked the review will not expire under you, and a second press is turned away.
>
> Before it expires, the button still refuses if anything has changed since the report was drawn up — and it tells you what: the rounds, the channels, the seated drivers, the signups still waiting, test mode, the team list and its roles, even a drawing file edited on the bot's computer. Nothing is approved, and the review is cleared away as an expired one is, but the notice that replaces it mentions whoever ran the review and says it was closed because the season has changed, not that it expired, and to run `/season placements-review` again.
>
> The rule is simply that **what you read is what you approve**. A report describing a season you have since changed is not something anyone can approve from, so it stops being offered.

**The review disappears once you press Approve and the queue has accepted the approval, and not before.** The whole report goes, pictures and all, ahead of the approval's own work — it described a season waiting on your decision, and you have made it. A press the queue refuses at once leaves the review standing, unless the season has changed meanwhile. If the approval is then refused when its turn comes on the queue, or a league admin discards it, your season stays in placements with the review gone: run `/season placements-review` again. What you are told about the approval itself is private to you and stays, so you still see whether anything needed your attention. A review that expired is cleared the same way.

**These will refuse the season whatever modules you use:**

| The refusal | The fix |
|---|---|
| The season has no divisions, or every one is cancelled | `/division add` one |
| Division tiers are not 1, 2, 3… with no gaps | `/division amend` the tiers |
| A division has no rounds at all | Add one, or delete the division |
| Two rounds in a division share a date and time | Reschedule one |
| A team's shorthand cannot be used | The team list is fixed once the configuration is confirmed, so only `/season cancel` and configuring the season again clears it. `/season config-review` refuses such a shorthand, so a season rarely gets this far with one |
| A division is missing a channel it posts to — its calendar or lineup channel, or one an enabled module needs — or one has been deleted from the server, or the bot lacks a permission it needs in one | Step 9 — the message names the division, the channel, the command and any permission missing |
| A signup is unsettled | Step 10 |
| A division's role has been deleted from the server, or the bot cannot grant it | The message names the division and why. Point it at another role with `/division amend`, or, where the role is only too high or the bot lacks **Manage Roles**, move the bot's role above it or give the bot the permission |
| The signup channel is unset, deleted from the server or missing a permission the bot needs there (module on) | The message names which. `/signup channel` sets or replaces one that is unset or gone; where the permissions are missing, give the bot them, since `/signup channel` is refused once the configuration is confirmed unless the channel is gone from the server |

**And more, depending on what you turned on** — every check from step 6 made again: a missing or badly ordered points configuration, a signup channel that is unset, deleted or unusable, an unusable image template. The base role and the driver role are the exception: confirming the configuration fixed them, so they are not checked again. Each is named individually with the command that fixes it. `/season placements-review` shows you all of them before you get here, and withholds the Approve button rather than offering you one that would be refused.

**The approval is judged again when it runs.** The review stands for minutes and the approval may wait on the queue, so when its turn comes the dates, the division channels, the divisions' roles, the drawing program and every refusal an enabled module gives are checked once more, and again on each retry of its save. A refusal then approves nothing, ends the approval with its reply updated, and the queue goes on.

The press is answered at once, Discord showing "thinking…" privately while the checks run, and the approval is then acknowledged ("⏳ Approving season 3 …", naming its first job), the review is cleared, and the rest is carried out on the change queue, each step a job of its own (see [When a job stops the queue](#when-a-job-stops-the-queue)). The bot:

1. **Saves the season** in one go — the calendar's sessions, the confirmed placements, the points configurations and the season's state. Either all of it is saved or none of it is.
2. **Arms the season's timed work** — every round's result collection whatever modules you run, and check-in calls with attendance on. Forecasts need none: they fall due on their own. It is done after the save, so a season that is not approved has nothing armed.
3. **Confirms every placement's roles**: division and team roles are granted to every placed driver, or the division's alone where the team has no role set, one job each. With the signup module off, and a driver role set, the driver role is granted in the same job; a driver role the bot cannot give stops the queue as any grant does, and Retry follows once you have put it right.
4. **Posts the lineup** to each division's lineup channel.
5. **Posts the calendar** to each division's calendar channel. A long text calendar arrives as several messages, in order.
6. **Posts the opening classification** to each division's standings channel, and the opening sheet to its attendance channel — every driver and team on zero, with the season's rounds drawn empty beside them.

Your season is **ongoing** from the moment it is saved in step 1, before anything is granted or posted. So a round you spot as wrong while the calendar is still arriving can be moved with `/round amend` straight away, and `/round add` is closed from then on.

**A season already being approved is not approved twice.** Pressing Approve on another review of the same season while the approval is waiting, running or stopped on a failure is refused at once, without naming the job, and is not asked the backup question.

**If one of steps 2 to 6 cannot be done, the approval still stands.** The job that failed stops the queue until it is retried or, save the arming, a league admin discards it; the arming can only be retried, since without it no round would ever run. Your confirmation then lists each job a league admin discarded, under **Not everything could be done**:

- a driver the bot could not give their roles — grant them by hand, and `/team lineup` shows who is placed where;
- the notice that the season's posts were being made, where it could not be posted;
- a lineup that was not posted — no command posts one again, and it is posted with the next change to that division's drivers;
- a calendar that was not posted — post it with `/division calendar-sync`;
- opening standings and attendance sheets that were not posted — no command posts them again, and each round's results and attendance post them as usual;
- part of a division's opening standings left standing when the job stopped, naming the channel and the message — delete it by hand;
- that notice, where it could not be deleted, with its link — delete it by hand.

A picture the approval drew with notices is named in the confirmation too, whatever else it says, under **⚠️ Image notices**: each calendar, lineup, opening standings table and opening attendance sheet (*calendar — Season 3 Pro*, *lineup — Pro*), a *see them in the log* link and each notice beneath. The same list goes to the log channel. A driver who has left the server is simply passed over.

> **If your confirmation never arrives**, look in the channel you ran the review in. Discord gives the bot fifteen minutes to answer a button, and an approval that waits on a stopped queue can outlast them, as can a restart of the bot while it ran. The bot then posts one line there instead, mentioning you: whether the season was approved, and that the log channel has the rest. The same line follows an approval refused when its turn came on the queue — the season, its dates, its channels, its divisions' roles or the drawing program having changed while it waited — with the reason it was refused, and one a league admin discarded before it began, saying it was not approved.

**Confirming a mid-season window's placements works the same way.** Pressing **✅ Confirm placements** shows "thinking…" at once, privately, while the checks run, then is acknowledged, naming the confirmation's first job, and carried out on the change queue. A second press while one is waiting, running or stopped is refused at once. Where every division is already done, the press is refused, and so is a confirmation that finds it so when its turn comes: there is nothing left to place drivers into, so run `/season complete`, which winds the season down. The placements and the season's return to ongoing are saved together, or not at all. Then each new driver's roles are granted and each affected division's lineup posted, each a job of its own. A role or a lineup Discord refuses stops the queue until it is tried again, by you or by the bot, or a league admin discards it (see [When a job stops the queue](#when-a-job-stops-the-queue)), and never undoes the confirmation. The placements stand once confirmed. Each lineup drawn with notices is named in your confirmation under **⚠️ Image notices**, with a *see them in the log* link. Anything left undone is listed in your confirmation under **Not everything could be done**: a driver the bot could not give their roles, whom you give them by hand; a lineup not posted, which is posted with the next change to its division's drivers; or a division's earlier lineup message that could not be deleted, with its link, which you delete by hand, the new one standing. The log channel lists the same, and also the channel you ran the review in where it could not be told how the confirmation ended. No job of the confirmation is one that cannot be discarded: if its save is discarded, nothing has been confirmed and the season is still placing drivers, so run `/season placements-review` again. The same one-line notice stands in for a confirmation that cannot reach you.

> **The opening classification needs the results and attendance modules, not the images module.**
> Steps 4 and 5 draw nothing without `/images`; step 6 posts either way — as a drawing where the
> `standings` and `attendance` outputs are switched on, and as the ordinary text tables where they
> are not. It goes to the channels those modules already use, so a division with no standings
> channel simply gets nothing. A division whose sheets will not post stops the queue until it is
> retried, and once a league admin discards it, it is named in your confirmation.

---

## Step 13 — Running the season

```
/season status
```

Shows where every round of the season stands, in a reply only you can see. It opens with the season's number, its stage and its start date. Each division follows with its next round, a mystery round included, and then every round of it by date, a round you called off marked "🚫 called off". Under each other round, raced or not, one line for each module that is on gives its own word for where the round stands and each of its steps: ✅ done, ⏳ due on a date, ⏭️ passed over (a forecast never posted for a raced round, a last notice the deadline overtook, or a clean-up the cancellation of a division removed without carrying out; one it carried out reads ✅ done). The forecasts, the check-in and the results are the three lines. With results on, the results line reads not open yet, results to enter, in reports, in appeals or final, and names each session as in, pending or not held. This one only needs the manager role, so you can let more people run it.

A step marked **⚠️ no timer** will not happen by itself: the bot holds no timer for it. The reply ends by saying what to do. Run `/round rearm` for that round, or ask a league admin for `/season rearm` to arm every round again (both below). Under test mode, `/test-mode advance` runs it instead. A step marked 🧪 is one test mode leaves to `/test-mode advance` by design, and is not lost.

Things change. While the season is ongoing:

| Command | What it does |
|---|---|
| `/round amend` | Change a round's track, time or format — any combination of them, judged and applied as one change. The confirmation closes where it stands: **✏️ Amend round 3**, **Keep it** or two minutes unanswered turn it into what became of it ("✅ Confirmed. The outcome follows.", "↩️ Kept. Nothing was done from this confirmation." or, left unanswered, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/round amend` again if it is still needed."), with no buttons left and no message beside it. Pressing the first is acknowledged at once and carried out on the change queue, the reply updated with the round list when it is done. Once the round is saved, the division's calendar is posted again, the last of the amendment's posts, and the old one deleted; a division whose calendar was never posted gets none. A calendar post or deletion a league admin discards is named in the reply, and every picture drawn with notices is listed under **⚠️ Image notices**. Whatever fell due while it stood stopped there — a forecast, a mystery round's notice, a check-in call or deadline, the clean-up a day after the round — is caught up when it goes through, as a restart does, and a round still Not run whose time has passed has its result submission opened at once, outside test mode, as a restart opens one late; except a check-in call whose deadline passed meanwhile, which is given up: the log channel says so and any answers left for the round are cleared. Changing the time renumbers the division's rounds, and the new time must still be ahead — a round is never moved into the past. Forecasts are thrown away only where the round has moved far enough that they would not have been drawn yet; the confirmation tells you which before you commit. Making a round `MYSTERY` clears its circuit, and is refused while the round's first forecast stands unless its moment moves too, as a change of circuit is; naming a track with the `MYSTERY` format is refused. Giving it the values it already holds changes nothing, and it says so; a cancelled round, or one with its results in, is refused whatever you give, and so is every amendment of any round of a division, track and format included, while a cancellation of the division or of any of its rounds is on the change queue, naming the job — chiefly because a new time renumbers the rounds — and while the season's completion, cancellation or abort is waiting, running or stopped, naming the job |
| `/round cancel` | Call off one round. Asks first, in a message only you can see, with **🗑️ Cancel round N** and **Keep it**. Once you press the first, it is acknowledged at once and carried out on the change queue, the reply updated when it is done. The bot announces nothing itself — tell your drivers — but each module turned on tells the round off in its own channel, mentioning nobody, at the moment its own post would have come, or at once where that post is already out, as set out under [Who is told about a cancellation](#who-is-told-about-a-cancellation); the latest standings and attendance sheet are posted again with the cancelled round veiled, and the calendar is reposted with the round struck through, the image notices of all three listed in your reply with a link to the log. Refused once the round's results have been entered — the drivers' reports and appeals depend on them — and once its submission channel has accepted results; where a result is accepted between your asking and the save, the cancellation is refused and the round's timed work is armed again as it stood, your reply gaining the image notices of anything drawn in catching up. A submission channel open with nothing accepted yet is closed and deleted with the round. Refused, naming the job, while the season's completion, cancellation or abort is waiting, running or stopped |
| `/round rearm` | Put back the timers a round has lost — after a restore from a backup, a fault, or a job a league admin discarded, a forecast, a check-in call or a results submission that never came. Name the division and the round; leave the round blank for every round of the division. It is a league manager's command, acknowledged at once ("⏳ Arming round 3 in **Pro** again …") and carried out on the change queue. A round still to be run or awaiting its results gets all its timed work back; a round already raced, awaiting verdicts or final, or called off with every session entered as not held, gets its next-day clean-ups and nothing more; any other round has nothing owed, and you are told "had no timed work left to arm. Nothing was changed." What had fallen due meanwhile is caught up as for an amended round, and nothing already done is done again. A division is answered once, naming the rounds being armed and those with nothing left, and the log channel then names each round as it is armed. Pictures drawn with notices in catching up are listed under **⚠️ Image notices**, with a *see them in the log* link: in the reply for one round, and for a division added to it as each round is armed, under a heading for each. It works in pending completion too, for a finished round's clean-ups, and under test mode, where submissions are left to `/test-mode advance`. Refused, naming the job, while the season's completion, cancellation or abort is waiting, running or stopped, and for a season that is not ongoing or pending completion. If its job stops the queue, a league admin may Discard it, and the round is then left as it stands: run `/round rearm` for it again once the fault is cleared |
| `/season rearm` | The same for every round of the season at once, with no parameter. A league admin's command, since it sweeps the whole season. The reply gains each round's **⚠️ Image notices** as it is armed; once it is full, the next come as a further message only you can see |
| `/division cancel` | Call off a whole division. Asks first, in a message only you can see, with **🗑️ Cancel the division** and **Keep it**. Once you press the first, it is acknowledged at once and carried out on the change queue. Every round of it whose results have not been entered is cancelled with it, one whose submission channel is open with nothing accepted yet included (its channel is deleted); rounds whose results are in keep them. Refused while a round's submission channel has accepted results, naming the round. Told at once, as set out under [Who is told about a cancellation](#who-is-told-about-a-cancellation), and not at the moments a round's are, and its latest standings and attendance sheet are posted again. Refused, its rounds' timed work armed again as it stood, if a session is accepted between your asking and its save, your reply gaining the image notices of anything drawn in catching up; refused for a division that has finished, there being nothing left to call off, and, naming the job, while the season's completion, cancellation or abort is waiting, running or stopped |
| `/division calendar-sync` | Post a division's calendar again, as it now stands. Acknowledged at once ("⏳ Posting the calendar of **Pro** again. …") and carried out on the change queue, the reply updated when it is done. The new calendar is posted first and the old one deleted by a job after it; where it was drawn with notices, the reply lists them under **⚠️ Image notices** with a *see them in the log* link. Refused before the season's placements are confirmed, which is when a calendar is first posted, and once every division is done — there is no round left for the calendar to describe |

> **The posted calendar updates itself only on an amendment, a cancellation or a restyle.** It is the calendar the season was approved with, and it stays that way until you amend a round with `/round amend`, which posts it again with the change on it, or cancel a round, a division or the season, or a round ends cancelled because every session was entered as `CANCELLED`, which reposts it with the cancelled rounds marked, or until the pictures' time zone, clock format or date format is changed while the calendar picture output is on, or that output is switched on or off, which reposts the calendar of every division still racing (see [configuring the image module](configuring-the-image-module.md)). Where one of those posts was discarded, `/division calendar-sync` posts it while the season is still being raced.

### Who is told about a cancellation

**The bot announces nothing of its own.** Telling your drivers that a race is off is yours to do. What the bot does is stop each module carrying on as though the race were still on, in that module's own channel and only where the module is on.

**When you cancel a round**, nobody is mentioned, and each note goes out when the post it replaces would have:

| Module | What is posted | When |
|---|---|---|
| Attendance | A notice in the check-in channel that there is nothing to answer | When the check-in call was due. At once where the call is already up, and the call is then taken down |
| Weather | A silent note in the forecast channel that no forecast is coming | When the first forecast was due. At once where a forecast is already up, and it is then deleted. It waits where no forecast channel is set |
| Results | A silent note in the results channel that no results are coming, and one in the standings channel that they do not change | At the round's own time, or at once where that has passed |

Where the moment of the check-in call or the first forecast has passed with nothing posted, its note goes out at once. No check-in notice is posted once the check-in deadline has passed. No weather note is posted once the race has started, save one taking the place of a forecast still up, and none from 24 hours after the round's start.

**When you cancel a division or the season**, the notices go out at once. The check-in notice mentions the division's role, the only mention a cancellation makes, and no note goes to the standings channel. Every check-in call and forecast still up in the division is taken down, those of rounds already raced included.

**In every case**, the latest standings and attendance sheet are posted again with the cancelled rounds marked, and so is the calendar, with the round struck through or covered. A league with none of the three modules on is posted the calendar alone. The answers drivers gave to a check-in that was already up are kept, and for a cancelled round the log channel lists them.

**A round whose every session you entered as `CANCELLED` ends cancelled too**, and is announced in the same way, save that its check-in call and forecasts stay up until a day after the round.

Anything the bot could not post or delete, and a league admin discarded, is named in your reply with what puts it right. A note that waited for its moment is named in the log channel instead.

### Changing the lineup

| Command | What it does |
|---|---|
| `/driver move` | Move a driver from their seat to another team, in the same division or another — one change, roles and lineups included |
| `/driver release` | Take a driver out of one division while they keep their other seats |
| `/driver assign`, `/driver assign-bulk` | Give a driver who already holds a confirmed seat a further seat in a division where they hold none, confirmed at once. A driver holding none is placed as in step 10 |
| `/driver sack` | Remove a driver from the season altogether. A league admin's |

Each changes a placement that is already confirmed (or, for `/driver assign` and `/driver assign-bulk`, gives a driver already holding a confirmed seat a further one, confirmed at once, the lineup of its division posted and the division's and team's roles given, nothing taken; undo it with `/driver release`), so it takes effect in full, roles and lineups included, as soon as its turn on the change queue comes. It answers at once — "Moving **`Alice`** to **Echo Racing** in **Pro**", "Sacking **…**", "Releasing **…** from **…**" — and is judged again as it starts. Then the seats are saved, the driver's roles are taken and given, and the lineup of each division touched is posted, once, the new lineup going up before the old one is deleted; the reply is updated when it is done, listing under **⚠️ Image notices** each lineup drawn with notices, with a *see them in the log* link. A role Discord refuses does not undo the change: the reply names it under **⚠️ Done, but on Discord:**, for you to give or take by hand. `/driver release` and `/driver sack` take a driver who has left the server, named by `account` as in step 10: no role is taken, and the reply says that they have left. `/driver move`, `/driver assign` and `/driver assign-bulk` refuse one, also where they leave while the change waits its turn. If the save fails it stops the queue; if a league admin discards it, nothing was changed, and the reply says so and to run the command again. A lineup whose text Discord refuses, or one whose division has no lineup channel set, stops the queue until you put it right and it is tried again, by you or by the bot, or a league admin discards it; the notice names the command that sets a missing channel. A driver moved, released or sacked keeps their place in the season's history: when the season ends they get an entry for every division they took part in, the ones they left included. The points they scored in a division they leave stay there. A sacked driver keeps their profile until the season ends, and may sign up again in a later window. `/driver release` is refused for a driver's only confirmed seat — a placement not yet confirmed elsewhere does not count — so move or sack them instead.

**Seat drivers before the round starts.** A round keeps the lineup it starts with, and its results are judged by it: a driver seated or confirmed afterwards cannot be entered in them, while one moved, released or sacked afterwards still can, under the team they held then. A round moved ahead with `/round amend` after it started takes its lineup again at the new start, save for the drivers of a session already entered, who keep their place.

### Changing the account behind a driver

A driver who loses their Discord account, or moves to a new one, keeps everything they have
earned. Make the new account their current one:

```
/driver reassign new_user:@TheirNewAccount old_account:<@123456789012345678>
```

Name the driver by any account of theirs — with `old_user` where it is still in the server, or
with `old_account`, a mention typed as `<@id>`, where it has gone, which is the usual case.

The old account becomes one of the driver's **past** accounts. Nothing is rewritten: every
result, standing and history entry keeps the account it was recorded under, and a completed
season is left exactly as it was. The bot counts the driver once all the same, and names them by
their new account in everything it draws or posts from then on. A result pasted, a penalty given
or a check-in pressed under the old account still counts as theirs.

Things to know before you run it:

- **You can only run it while you are placing drivers** — while the season is in placements,
  or mid-season while the drivers of a closed signup window are being placed. Everywhere else
  it is refused, including between seasons. Once the season is being raced, `/driver move` is
  the command for changing where a driver sits. So a driver who changes account in the close
  season is re-keyed when the next season reaches placements, which is when you would be
  placing them anyway — do it then, before you seat them.
- **Finish any signup in progress first.** The command is refused while the driver, or the new
  account, is collecting answers, in review or in correction. Approve it, reject it or have it
  withdrawn, then run the command.
- **The new account must be in the server,** and it cannot be another driver's past account.
  The command is refused also where the account leaves while the change waits its turn.
  Nothing is changed by a refusal. Where the account leaves later still, as the change is being
  made, the change stands and the reply says that they have left the server.
- **If the new account has signed up already, the two merge.** This is the usual case: the
  driver signed up again on the new account before you noticed. Deal with that signup first —
  reject it if the driver is still seated on the old account — then run the command. The two
  become one driver; the one holding the live season's seat or signup is kept and the other's
  results and history join it, and its nationality where the kept driver holds none. It is refused where both hold the live season, or where both
  took part in the same division of the same season, since one person cannot stand twice in
  one season's standings.
- **It answers at once** ("Making @TheirNewAccount the current account of the driver on …")
  and updates that reply once it has run. Every refusal is judged again as the change starts, so
  a signup begun meanwhile still refuses it, and nothing is changed. If the save fails it stops the
  queue; if a league admin discards it, no account was changed, and the reply says so and to run
  the command again.
- **The roles follow the account.** The signed-up, division and team roles move to the new
  account and come off the old one, if it is still in the server. A role since deleted from the
  server is named as no longer on it, and the rest are still given. The reply lists, under
  **⚠️ Done, but on Discord:**, anything Discord would not let the bot do — usually a role above
  the bot's own — in plain words, and the change of account stands.
- **So does a signup channel still held open** after its approval or rejection: it moves to the
  new account and is deleted when it was already due. If the new account has one of its own,
  that one is kept and the old one is deleted when the queue reaches it. Where Discord refuses the
  moved channel's permissions, the reply says so as it does for a role, and the change of account
  stands.
- **You can switch back.** Naming one of the driver's past accounts as `new_user` makes it
  current again.
- **A past account cannot press Sign Up.** It is told to use the current account; switch back
  first if the driver wants to use the old one again.
- **Their portrait is fetched again, not carried.** A portrait is the picture of the account
  itself, so the old one is discarded and the new account's own is taken before the next
  graphic is drawn. A portrait you put in the driver directory yourself is never touched.

### Signing up drivers mid-season

A signup window can be opened again while the season is ongoing. The same two steps follow it: closing the window moves the season to **Ongoing, placements** where anyone is left to settle — place or reject them as in step 10, then run `/season placements-review`, which in this stage reviews only the lineups and, after them, the drivers to confirm. Pressing ✅ Confirm placements is acknowledged at once, as the season's approval is, and the confirmation runs on the change queue: the placements and the season's return to ongoing are saved together, then each new driver's roles are granted and each lineup that changed is posted once, each a job of its own. A role or lineup Discord refuses stops the queue until you put it right and it is tried again, by you or by the bot (or a league admin discards it, and it is named in your confirmation, to do by hand); if the save itself is discarded, nothing has been confirmed, so run `/season placements-review` again. A press turned away leaves the review up to press again, unless the season has changed meanwhile, which closes it, as in step 12; a second press while a confirmation is under way is refused at once. No division or round can be added mid-season.

**The mid-season review checks what can have changed since the season started.** It withholds its button, telling you why, while a signup is unsettled, a channel a division posts to has been deleted, a division's role has been deleted or cannot be granted, the image module's configuration is at fault — the rasteriser, a template, the tier colours or the portrait settings — or a lineup it shows does not draw with the new drivers in it. It also refuses the confirmation, when you press it or when it comes to run, if every division is already done: run `/season complete` instead, which winds the season down. Every division's lineup is shown alike, with the new drivers seated in it: where lineups are pictures, each is drawn, and otherwise each is text. The drivers to confirm follow the last lineup. The divisions' roles are judged again when the confirmation runs, and each time its save is tried again. It does not check the league's or the teams' roles, the signup settings, the team list or the points again: the season settled those at the start. A deleted channel is put back as in step 9, and a deleted division role is [replaced](#replacing-a-deleted-division-role); nothing else about the season has to change.

Where the window closes with nobody left to settle, the season goes straight back to ongoing.

### Replacing a deleted division role

```
/division amend name:Pro role:@Pro Division
```

While the season is ongoing, in any of its three ongoing states, a division's role can be replaced once it has been deleted from the server. It can be any division not cancelled, a finished one included. Give `role` alone: a new name or tier is refused, and so is replacing a role still on the server. In pending completion the command is refused. The new role is held to [the same rules](#add-your-divisions) as when a division is added.

The bot gives the new role to every driver with a confirmed seat in the division, one job each. Test drivers, placements not yet confirmed and drivers who have left the server are passed over. A grant Discord refuses does not stop the queue: the reply and the log channel name each driver who could not be given the role, for you to give it to them by hand.

> **Deleted while the roles were being given?** Where the role is deleted after placements are confirmed but before every driver has it, each driver's job stops the queue, and `/division amend` waits behind it. A league admin discards those jobs; then run `/division amend`, which gives the new role to every confirmed driver of the division. A discarded job gives none of that driver's roles, so give their team's role, and with signups off the driver role, by hand: your confirmation names each of those drivers.

---

## Step 14 — Ending a season

```
/season complete
```

**Nothing ends a season by itself.** Once every division is finished or cancelled, the season moves to **pending completion** on its own, and `/season complete` is what ends it. Before then the bot refuses, listing the outstanding rounds. It refuses as well while a round's results are being amended, naming the round and its channel — finish or cancel that amendment first. A mid-season signup window does not hold it up: with every division done there is no round left to place anyone into, so the window is closed and every pending placement turned down — each unplaced or unconfirmed driver returns to Not Signed Up, as `/driver reject` would. From pending completion there are four things left and no others: **amending the results of a round already final**, **repairing a division's channels** — the final classification and the final attendance sheet are posted to them, so one deleted has to be repointed — **arming a finished round's next-day clean-ups again** with `/round rearm` or `/season rearm`, and completing the season. `/division calendar-sync`, `/team modify`, the `/results` syncs, the reserves toggle and every `/results amend` command are refused, and no module can be turned off.

`/season complete` is **acknowledged at once and carried out on the change queue**, the reply updated when it is done. Its jobs run in this order, and any job that fails stops the queue (see [When a job stops the queue](#when-a-job-stops-the-queue)):

1. each division's **final classification** is posted, then its final attendance sheet; a division that was cancelled gets none;
2. the season's roles are revoked, one driver at a time;
3. an open signup window is closed;
4. **in one save**, a history entry is written for every division each driver took part in (one they were moved or released from included), every driver returns to **Not Signed Up**, drivers who never raced are deleted (their signups kept with the season; former drivers are kept), test mode is switched off with the drivers it created kept, and the season is archived — written last, so a save that fails leaves the season as it was. With weather on, every forecast, notice and called-off round's note still up then comes down;
5. each driver the save returned has their signup channel closed or their driver role taken back, one job each;
6. the saved test-mode state, if there was one, is deleted.

A final classification or a final attendance sheet drawn with notices is named in the reply, under **⚠️ Image notices**: each picture, a *see them in the log* link and each notice beneath. The season is announced in the log channel when the last job is done. Nothing is completed until the save in step 5 goes through; if a league admin discards it, the reply says so and you run `/season complete` again — its final classifications are posted again. Pressing `/season complete` while one is already waiting, running or stopped is refused, naming the job.

> **What "finalised" means here.** A round is finished once its **appeals review is approved** —
> not when you submit its results, and not when you approve its penalties. Each stage in between
> has its own name, and `/season status` shows which one a round is sitting in: *awaiting results*
> if they are not all entered, or are entered and wait for an earlier round of the division to be
> finished, *awaiting report verdicts* if they are posted and the reports are
> being judged, *awaiting appeal verdicts* if those are done and the appeals are not. Any of them
> counts as outstanding, which is usually the answer when the refusal names a round you thought was
> done: go back to its submission channel and finish the review it names. A cancelled round does
> not hold anything up. A division is finished once every one of its rounds is, and the season
> completes once every division is finished or cancelled.

> **If you do not run the results module**, a round becomes final as its time passes — there are no
> results to wait for — so your seasons complete without any of this.

> **The final classification is the mirror of the opening one.** Each division's standings channel
> gets its final standings and its attendance channel a final sheet, both headed `Final
> Classification` and holding the state at that division's last round with results. A division that
> ran no round gets none, and nor does a cancelled division. Both are posted **beside** the last
> round's rather than replacing it, so the channel ends the season holding both — it is the
> season's last word and nothing should be able to delete it. As in approval, one that will not
> post **stops the queue**: set the channel and press Retry. If a league admin discards it, the
> season goes on to complete without that division's final classification (or sheet), and no
> command posts it again; the reply names it, and any part already posted, for you to delete by
> hand.

An archived season cannot be edited. Start the next one with `/season setup` and a new game edition; your team list, your modules and your `/bot init` settings all carry over.

**You cannot build next season while this one is still live.** A server holds one live season at a time, whatever its stage, so the season has to be completed, cancelled or aborted before `/season setup` will start another. Archived seasons are not live and never get in the way: every completed season, and every season cancelled once it was raced, that you have ever run stays in the database, with its rounds, results, standings and driver histories intact, kept for the statistics module to come. No command reads them yet.

If you need to stop a season rather than finish it, which command depends on whether its signup window has opened: `/season abort` before, `/season cancel` from then on.

A season in configuration or waiting for its signup window is abandoned with `/season abort`:

```
/season abort
```

It asks first, in a message only you can see, naming the season: press **⛔ Abort the season** to go on, or **Keep it**. Left unanswered for two minutes, nothing is changed.

> ⚠️ **`/season abort` keeps nothing.** The season is deleted with its divisions, rounds and every
> signup made for it, and it leaves no history, nor a season number: it never raced. It is
> acknowledged at once and carried out on the change queue: in one save, every driver returns to Not Signed Up, those who never raced are
> deleted, test mode is switched off, and the season is deleted, last; then each driver's signup
> channel is closed or their driver role taken back. Any job that fails stops the queue, and a
> second `/season abort` or `/season cancel` is refused naming the job. It is a league admin's, and
> it frees the server for a new `/season setup` once the queue has finished it. Once the signup
> window has opened it is refused, and the season is cancelled instead.

A season from its signup window on, in signups, placements or ongoing, is cancelled:

```
/season cancel
```

It asks first, in a message only you can see, naming the season: press **🗑️ Cancel the season** to go on, or **Keep it**. Left unanswered for two minutes, nothing is changed.

> ⚠️ **`/season cancel` is irreversible, and it is not `/season complete` with a different name.**
> It is acknowledged at once and carried out on the change queue, in this order. The scheduled work of
> every round is removed. Then, **in one save**, every submission channel open with nothing accepted
> yet is closed, every placement not yet committed is discarded, each round awaiting its verdicts is
> made final, and every division is cancelled, and with each one every round whose results are not yet
> in; the season is not yet marked cancelled, so its channels stay readable while it is announced. Each
> channel closed is deleted, each division is told by its modules (the check-in channel, the forecast
> and results channels, the latest standings and attendance sheet posted again, and the calendar reposted with the rounds struck through), each call comes
> down, each forecast, mystery round's notice and invalidation notice standing is deleted, the season's roles are revoked,
> the signup window is closed. Last, **in a second save**, every driver gets a history entry for each division they took
> part in, marked as cancelled, every driver returns to Not Signed Up, those who never raced are
> deleted, test mode is switched off and the season is marked cancelled; then each driver returned has
> their signup channel closed or their driver role taken back. Any job that fails stops the
> queue. A second `/season cancel`, or any other end of the season, is refused naming the job while
> this one is waiting, running or stopped. It is refused while a submission channel of any round has accepted results, naming the round, and refused again, the rounds' timed work armed again as it stood, if a session is accepted between your asking and its save, your reply gaining the image notices of anything drawn in catching up. Rounds whose results
> are in keep them — cancelling never throws a result away — and the
> season is archived rather than deleted. A round whose results were in but whose reports or
> appeals were still open is closed as final on the way, because those verdict commands are
> refused once the season is cancelled and the round would otherwise wait for ever; the drivers
> in it count as having raced, so their profiles are kept. A cancelled season is league history, marked as cancelled so it can be told apart from one that ran to
> its end. The saved test-mode state is kept, as the season was abandoned rather than run to its end.
> What you lose is the ending: no final classification is posted. If a league admin discards the
> second save, the divisions and rounds stand cancelled but the season does not: run `/season cancel`
> again to finish it (nobody is told twice), or, if the season has since moved to pending completion,
> complete it with `/season complete`. As a season being raced it is available only while the season is ongoing, and not while a round's results are
> being amended — finish or cancel that amendment first, or the history would carry its corrections.

A season cancelled in signups or placements, before it is raced, is ended exactly as an abort ends one, and the account above is of a season being raced: the season and its signups are deleted, it leaves no history and takes no number, an open signup window is closed, each signup in progress is cancelled with its channel deleted 24 hours on, and nothing is announced to the divisions. Its reply reads "The season has been cancelled". A season still in configuration or waiting is refused by `/season cancel`: abort it. The server's one live season is freed once the queue has finished.

---

## Backing up

This is done on the computer running the bot, by whoever hosts it. The bot keeps two databases: `bot.db`, your league's records, and `scheduler.db`, the work it has scheduled ahead. Where whoever set the bot up gave them other names, in `DB_PATH` and `SCHEDULER_DB_PATH`, use those. Back both up in the same run, so that the pair comes from one moment.

**Do not copy `bot.db` on its own while the bot is running.** The latest changes may still sit in a `bot.db-wal` file beside it, and the copy would miss them. Either of these is safe:

```bash
# With the bot running: one self-contained copy of each database
sqlite3 bot.db ".backup backup-bot.db"
sqlite3 scheduler.db ".backup backup-scheduler.db"
```

```bash
# With the bot stopped: each database with its -wal and -shm files, which may not exist
cp bot.db* scheduler.db* /your/backup/location/
```

**To restore**, stop the bot and put each copy back under its original name, with no `-wal` or `-shm` file left beside it from the database it replaces. Where only `bot.db` could be restored, arm the season's work again with `/season rearm`.

> **A backup made under an older version may not fit a newer one.** Before upgrading, read what the [README](../../README.md#upgrading) says about the version you are moving to.

---

## What the bot keeps about a member

If a member asks what the bot holds about them, point them to this section.

**What is kept:**

- every Discord account they have raced under, and their username and display name as they stood at each signup;
- their answers to each signup they submitted: nationality, platform and platform ID, availability, whether they race full-time or as a reserve, preferred teams and teammate, lap times and notes;
- the nationality they hold now;
- their check-in answers, attendance, placements, results, standings and penalties;
- what your league managers decided about them, and any reasons they gave: signups turned down or sent back, placements, moves, sackings, penalties, appeals and attendance pardons;
- their profile picture, only where your league draws portraits from Discord (`/images use-pfp toggle`). Switching that off keeps the pictures already obtained; and
- what they did with the bot, in your log channel and in its own audit. The log channel shows what they chose with a button or a menu during a signup.

**What is not kept:** lap time screenshots. They go when the signup channel is deleted. A signup never submitted is not kept with the season either.

> **One exception.** The bot also keeps a record of the work it has carried out, which nobody can read from Discord. It holds everything typed or pressed during a signup, even one never submitted, and links to the screenshots but not the pictures. Only `/bot factory-reset`, or restoring a state saved in test mode, clears it, and each leaves a copy on the computer running the bot.

**For how long:**

- A submitted signup is kept with its season, even one rejected or withdrawn. It is deleted only if the season is aborted, or cancelled before it was raced.
- The profile of a driver who has raced is never deleted, even if they leave the server. A driver counts as having raced once a round's final results show that they started, so without the results module nobody does.
- A driver who never raced loses their profile when the season ends, with their placements, attendance, check-in answers and any picture the bot obtained for them. Their signup stays with the season.
- The log channel keeps its messages until somebody deletes them. The bot never clears its audit, even of a driver whose profile is gone. The audit also holds the penalties and pardons your league managers approved, with their reasons, and the results an amendment or a resubmission replaced, so those stay there even once switching the results module off has erased the season's results.
- `/bot factory-reset` erases the bot's records and deletes its own messages from your server, but not everything on the computer running it. The backup it takes first, any state saved in test mode and the profile pictures already obtained stay there until whoever hosts the bot deletes them.

**Who can see it:** what the bot posts in your league's channels is for everyone who can see the channel: lineups, check-in calls, results, standings, verdicts and attendance sheets, with a driver's flag or picture where your pictures draw one. The rest is for your league managers and admins, and for whoever hosts the bot, on whose computer it is stored, backups included. Keep the log channel to them. A driver also sees their own signup channel until it is deleted. The bot sends nothing to any service but Discord.

**What a member can ask for:** their nationality to be cleared. With the signup module off, a league manager does it with `/driver nationality user:@Alice`, giving no nationality, as long as they are still on the server and your league accepts nationalities. With the module on, only a newly approved signup changes it, and `other` is an answer they can give. Either way, the old answer stays in their earlier signups, the log channel, the bot's audit and its record of the work it has carried out.

Their history in the league always stays linked to their account.

---

## Starting over

There are two ways, and they are very different. **`/bot pack`** moves your league to another
server and keeps it. **`/bot factory-reset`** erases it.

### Moving the league to another server

Your drivers, past seasons, team list, points configurations and module settings all come with
you. The old server's channels and roles do not, so you set those again on the new one.

1. **Finish the season you are running.** `/bot pack` is refused while a season is current — at
   any stage short of completed or cancelled. The refusal names the one command that ends the season
   at its stage: `/season abort` in Configuration and Waiting, `/season cancel` in Signups and
   Placements, `/season complete` in Pending completion, and in the three ongoing states
   `/season complete` once every round is finished, or `/season cancel`.
   `/bot pack` is refused too while any lane of the change queue holds a job, save a failed edit of a post, naming it and its lane,
   and a job is named first, even with a season current, so the queue must finish before the season's
   refusal is met. Let the queue finish; if it is stopped at a job, press Retry on that job's notice in
   the log channel, or Discard if you are a league admin, as in
   [When a job stops the queue](#when-a-job-stops-the-queue).
2. **Pack, in the command channel:**

   ```
   /bot pack
   ```

   It asks first, in a message only you can see: press **📦 Pack** to go on, or **Keep it**. Left unanswered for two minutes, nothing is changed. Once you press **📦 Pack**, the bot writes a line to the log channel saying the pack is under way, then lets go of this server. From now until the
   next step, every button and form it has ever posted is refused, wherever it is pressed.
3. **Invite the bot to the new server** and run `/bot init` there, as in step 1. It claims the
   new server and takes the four settings afresh; test mode and your module settings are as you
   left them.
4. **Give each team its role again**, with `/team modify`, the Reserve team's included if you run with reserves — the roles on
   the old server mean nothing on the new one. Set the league's two roles again with
   `/bot base-role` and `/bot driver-role`, the hub with `/bot hub-channel` if you had one,
   and if the signup module is on, its channel with `/signup channel`.
5. **Set up the next season** as normal. Each division takes its role and channels from the new
   server.
6. **Remove the bot from the old server** when you are ready. Its messages there stay, and their
   buttons refuse; nothing on the old server acts on your league any more.

> Test mode does not stop a pack. Test drivers move with the league like everybody else.

### Erasing everything

```
/bot factory-reset
```

Only the Discord **server owner** can run this, from any channel. It asks first, in a message only you can see: press **💥 Erase everything** to go on, or **Keep it**. Left unanswered for two minutes, nothing is erased. Once you press it, it takes a backup of both of
the bot's databases on the computer running it, and erases nothing if the backup fails. The reply says so, and that the fault is recorded in the log channel or, where the bot serves no server, in the bot host's log. Then it
erases the league — seasons, drivers, every team but Reserve, settings, all of it — and deletes the channels the
bot created and every message the bot posted on this server. Nobody else's messages are touched.
When the clean-up ends, the bot leaves one line in the log channel saying who ran the reset and how the clean-up ended; it is the one message of its own that stays. `/bot init` is refused until the clean-up has finished. Afterwards you start again from step 1 of this guide.

The clean-up can take a long while on a server with a long history. The bot sends you a direct
message and keeps it up to date. When the clean-up ends, a new message tells you the result and
the first is removed. If no new message arrives and the first stops changing, it names the
channel the clean-up stopped in. Getting the backup back is done on the computer running the bot, not by a
command.

---

## Checklist before you confirm placements

- [ ] The bot is running, and its role sits above every role it must grant
- [ ] `/bot init` has been run, both roles are set, and the log channel is one your drivers cannot read
- [ ] Every module you want is on — none can be turned on once placements are confirmed
- [ ] Every team is on the list, each with a role, and the Reserve team has one too if you run with reserves
- [ ] Division tiers run 1, 2, 3… with no gaps
- [ ] Every division has at least one round, and no two rounds in it share a time
- [ ] Every round time is in UTC
- [ ] Mystery rounds have no track; every other round has one
- [ ] Every division has a calendar channel and a lineup channel
- [ ] Every division has the channels each enabled module needs
- [ ] Every signup is settled — each driver placed or rejected
- [ ] `/season placements-review` reports nothing blocking

---

## When a job stops the queue

Nearly every command, button and form that changes something is carried out as a **change on the queue**: a list of jobs, one after another, each with a number of its own ("job #12"). You are told at once that it is under way — "⏳ Adding division **Pro** (Tier 1). This message will be updated when it is done; …", naming its first job — and that reply is updated once it has run. It is judged again as it starts, so a change made stale by one asked ahead of it is refused then, in the words it would have been refused in at once. The same request asked again while the first is still waiting to start is refused as a repeat, and asked again once anything else has been asked, or once the first has started, it waits its turn, unless the command refuses one already in hand (below). Reading commands such as `/season status` or `/team list` are answered at once, and so are `/bot pack` and `/bot factory-reset`. **Any job that fails stops its lane**, and nothing behind it on that lane runs until that job is cleared. One exception is a change to a setting — a `/bot` setting, a division's channel, switching a module on or off (but for turning `results` or `signup` off, which can stop the queue on a removal or a close of the signup window), a module's setting such as a `/weather config` deadline, a `/results config` or `/results amend` command, or an `/images` setting — and `/bot init` with them: if its save fails, nothing is saved, you are told to run it again, the log channel records the failure (the bot host's log, for a `/bot init` with no log channel yet), and the queue goes on. Work that follows a setting and that the setting does not need, such as giving a replaced role to every driver, leaves the setting saved, and the reply says what was not done. The other exception is the settings a league repairs the bot with, which may overtake a stop on the league's lane instead of waiting behind it — see below. Every message the bot posts, edits or deletes is a job, bar five things, a refusal of which stops no lane: a log line, a reply to your command, button or form, the notice of a stop, a factory reset's clean-up and its progress and closing messages, and the note given to a member who types again while an earlier message of theirs waits. A log line and the notice of a stop are kept and posted again later; a refusal of the other three is lost and not tried again. That covers the hub's panel, a season's review, `/test-mode purge`'s deletions and each question put to a member in a channel the bot keeps for one conversation.

**There is a lane for the league, one for each division's forecasts and weather notes, and one for each conversation the bot keeps in a channel of its own**: a driver's signup channel, a round's submission channel, an amendment. Everything you start with a command or a timer runs on the league's lane, even a post in a conversation's channel — save what a driver's signup hands back to that driver alone (the closing notice a withdrawal, an approval or a rejection asks, a correction's choices and its prompt to re-submit, and the review panel), which runs on their lane, so a refusal there stops that driver alone — and so does what a button starts unless the press answers a conversation (a button answering a signup question, staging a penalty, No Penalties / Confirm, Resubmit Initial Results), which runs on that conversation's lane; a signup's Approve, Reject, Request Changes and Cancel Signup and a review's approval are the league's; "the queue" means the league's lane unless a conversation's is named. **The repair settings** — `/bot log-channel`, `/bot interaction-channel`, `/bot manager-role` and `/bot admin-role`, and every command that points the bot at a channel: `/bot hub-channel`, `/signup channel`, `/division calendar-channel` and `lineup-channel`, `/weather channel`, `/results channel` and `/attendance channel` — stay on the league's lane with everything else, save that each may overtake a stopped job at its head: the stopped job stays stopped, so a stop on the league's lane — or a full house of conversations — never holds one of them up, and one can land before a change asked earlier, though not before one asked after it. That is what lets a stop notice for a missing channel tell you to set the channel and press Retry. `/bot base-role` and `/bot driver-role` are not among them, and wait their turn. A lane stops alone: a driver mid-signup, a manager mid-paste and a penalty review carry on while the league's lane is stopped, and a stopped conversation holds only itself. A message typed into a conversation's channel is marked ⏳ at once and answered when its turn comes; a second one typed while the first waits is deleted with a note saying so. Every button press is acknowledged privately as under way. The changes with the most jobs are turning `results` off; approving a season, with its arming, grants and posts; `/round cancel` and `/division cancel`, with their notices, call take-downs and calendar repost; `/season complete`, `/season cancel` and `/season abort`, with their final classifications, notices, roles, signup window and signup channels; the wind-down once every division is done, with its signup window and signup channels; confirming `/round amend`, with its re-arming, call, forecasts and notice; a round's review in the results module — opening it, approving its reports and its appeals, and approving either stage of an amendment, with the attendance sheet and each sanction that follows; and approving a points amendment in the results module, with its reposts, sheet and sanctions. The rules below hold for every change on the queue.

You will see:

- **One ❌ message in the log channel**, with **Retry** and **Discard** buttons. It names the job's number, the lane's channel where it is a conversation's, what the job was, the request it belongs to, who asked and the kind of fault in plain words (that the bot could not read or write its database, that Discord refused a request, that Discord could not be reached or did not answer, that the bot hit an internal fault, or the job's own reason such as a channel not set), never the error's technical name, and it mentions the league admin role (a conversation's notice only when no other conversation's is standing). It also says what the bot will do next, and whether the job can be discarded. The reply to the request says it is stopped and will be tried again. Managers and admins have to be able to read the log channel to use the buttons.
- **Where the job was posting a picture**, the notice, and the line of a Retry that fails, also say what became of it. A picture that could not be drawn comes with the reason, and with what to correct, or that the fault is the bot's and its detail is in the host's log, or that the host must install Inkscape; where a season's cancellation posted it, the reason stands alone, as nothing puts that picture right. Where a text was sent in its place, they also say whether that was refused too, was not confirmed by Discord or could not be recorded. Where Discord did not take the picture, they say so, and that a further try posts the text instead or, for a picture drawn afresh on every try (a season review's, and a standing check-in call's redrawn one), draws it again; once the text has been sent, what became of that. A forecast or a mystery round's notice is sent as text in the same try, so a notice for one says that neither the picture nor the text went up, and that the next try may be a picture again. Two standings pictures that fail together are each named. A picture that was posted and not recorded adds nothing.
- **A stuck forecast, forecast notice or weather note waits on its own division.** That division's later posts wait behind it, and a reply whose post is waiting says so and names the job; other divisions and your commands carry on. A deletion Discord refuses holds nothing back. A stuck one is tried again at once when you set the channel it needs.
- **A request asked meanwhile is acknowledged as usual**, joins the back of the queue, and says which job the queue is stopped at. It runs once that job is cleared — unless it is one of the repair settings above, which runs at once, past the stop, and says so, while that stopped job stays stopped and everything else behind it still waits.

Clear it in this order.

1. **Put right what failed.** Where the fault was a missing channel or a lost permission, set the channel or restore the permission first. Retrying before then only fails again.
2. **Wait, or press Retry.** The bot tries the job again by itself one minute after it first failed and then every five minutes, for as long as it is needed, and writes nothing in the log channel for a try of its own that fails. Where the fault is the bot's own, it tries once more, a minute later, and then only when it restarts. The notice says which to expect. A league manager or a league admin can press **Retry** on the notice at any time to try the job at once, except while the bot is trying it already: that press is refused, and you press again once the try has ended. A Retry that fails is recorded, naming who pressed it, and leaves the queue stopped.
3. **Or press Discard, as a league admin.** It drops that one job and the queue runs on. Some jobs cannot be discarded, because losing one could stop a season from being started or completed, or would leave you no way to put it right: the arming of a season's timed work once it is approved, and of an amended round's; the opening of a round's results submission, and the clearing of a cut-short one at a restart; the replacing of a submission channel deleted by hand; saving the new lineup of a round moved ahead after it started, and keeping in it the drivers of a session saved afterwards; the save of a round's, a division's or a season's cancellation; forgetting a review that was taken down; the closing jobs of a penalty review and of an appeals review, of both approvals, and the marking of a resubmission; the job that closes a resubmission's start, each session pasted or points configuration chosen in one, and its replacement of the round's results; the opening of an appeals review; the ending of a round whose every session was entered as not held; marking a round's check-in over and placing its reserves; and, for a signup, posting a driver's review panel, the lapse and the choice of a correction, the timers of a signup, saving a submitted signup and ending one. The notice of such a job says that it cannot be discarded and what would follow without it. Discard on one is refused, saying the same, and the job stays stopped: put right what stopped it, then wait for the bot's next try or press Retry. A change stopped at its check whose first job is one of these is refused too; one whose later jobs only are can be discarded whole. Arming a round's timed work again, after a refused cancellation or by `/round rearm`, can be discarded, and the round is then left as it stands: the stop notice says so, and `/round rearm` for it once the fault is cleared puts it right. The log channel records who discarded it and what was not done, with a link to each message a failed post left standing, for you to delete by hand. Where the bot does not know whether Discord took a forecast, a forecast notice or a weather note, and will not send it again, the log channel says that it may stand, naming the channel: delete it by hand if it is there. It says the same of the old channel where the post goes to a new one. Where the bot sends it again to the same channel and a second copy, or part of one, may stand beside the post now up, the log channel says so: delete the extra one if there is one. The change's later jobs still run, each checking it is still due. A league manager's press is refused. What the job leaves undone is named in the reply to the request and in the log channel: for the save a change begins with, that nothing of the change was done, and to run the command again; for a removal in turning `results` off, or the messages a review could not delete, each message with a link, for you to delete by hand; for a post, what was not posted and the command that posts it; for a cancellation's notice, the channel; for its calendar, `/division calendar-sync` while the season is still being raced, or, once the season is cancelled, that no command posts it again and the earlier calendar stands, to delete by hand if it should not; for a check-in call, its messages, for you to delete by hand; for an amendment's check-in call posted again, `/attendance post-check-in`; for a check-in deadline or a clean-up an amendment caught up, that the bot does it at its next start; for a calendar, lineup or attendance sheet whose earlier message could not be deleted, the message with a link, to delete by hand, the new one standing; for a calendar, lineup or sheet not posted, that the earlier one still stands; for a forecast drawn but not posted, the forecast, its draw standing in the log channel, and for a mystery round's notice Discord refused, the notice: `/round rearm` or `/season rearm` posts either again while the race is still ahead; for a forecast, forecast notice or weather note that could not be deleted, each message still up, with a link, for you to delete by hand; for a cancellation's submission channel, the channel to delete by hand; for a signup window's auto-close not armed, `/signup close-time cancel` and then `add`, or the bot arms it at its next start; for a signup channel that a close of the signup window could not lock after its notice went out, that the driver can still type in it until it deletes itself a day on, or you delete it by hand sooner; for a season's end, the roles of the drivers named, to take back by hand, the signup window (close it with `/signup close` once the season's end has finished, clearing any close time still to come first), a signup channel closed without its notice, which needs nothing more, or not closed, which is yours to delete by hand, the saved test-mode state, which the next `/test-mode toggle` that switches test mode off deletes; for a final classification or sheet, that no command posts it again; for the removal of a cancellation's scheduled jobs, that nothing was cancelled and that you run the command again; for a verdict, the driver, whose decision you post yourself; for a round ending cancelled, a notice, the check-in record or a calendar not posted, named in the log channel alone, there being no reply; for a sanction, the driver and the `/attendance sync` that applies it, or, for a sanction whose role change was discarded, the roles to take or give by hand. Where the job was one a round's review depends on (the approval's save, the opening of the review, or a prompt), the review is asked for again at once, with a fresh prompt in place of the dead one, and the reply says whether to press **Approve** again. Where the job was a resubmission's replacement of the round's results, or one of its requests for a session, the resubmission fails, and the penalty review is likewise asked for again at once. See [the results guide](configuring-the-results-module.md#settling-the-round-penalties-then-appeals). A driver with no signup channel left when a season's end comes to tell them is passed over and named as such: that is not a discard, and leaves nothing to do.

A job that goes through says so, and its notice loses its buttons. So does a stop that clears because the job is found no longer due, or because the request it belonged to is refused at its check.

**What a picture had to say is not lost with its post.** The notices of what it was drawn without reach the log channel once, whether the job goes through on a later try, is discarded, or is found to have nothing left to post, and where the request's reply lists image notices, it lists these too. After a Discard, or a job found to have nothing left to post, the log channel also gives the reason a picture could not be drawn where no stop notice or failed Retry had given it, and no "posted as text" line is written then. Where a text had been sent and not recorded, the Discard's line links it, for you to delete by hand.

**A change that ends a conversation** (a season's end returning a driver mid-signup, say) marks it ended: the answers waiting in it are dropped as no longer due, and a turn already stopped stays stopped until Retry or Discard. Cancelling a round is the exception for its submission: it closes the submission; a paste already waiting there whose turn comes before the round's submission channel is deleted is refused in the channel, and one whose turn comes after is dropped as no longer due, the channel and its conversation being gone.

**After a restart the bot tries a stopped job again at once**, save a turn of a conversation that has since ended. Its notice stands as it was, and nobody is mentioned again. A change the bot was part-way through, with no job failed, is finished as the bot starts: a round whose review or approval is on the queue is left to it, and one that never reached the queue is put back through it.

**A request is refused while the same one is in hand.** Approving a stage of a round's review again while the first approval is waiting, running or stopped is refused, and so is `/results rounds amend` for a division with a job of a review on the queue; the refusal names the job. Approving a season again is refused too, without naming the job; cancelling a round or division again, or a round whose division's cancellation is in hand, is refused naming the job. So are completing, cancelling or aborting a season again, **and every request about a season whose end is in hand**: while its completion, cancellation or abort is waiting, running or stopped, completing, cancelling or aborting it, cancelling one of its rounds or divisions, `/round amend` and `/results rounds amend` are all refused at once, naming the job. `/results rounds amend` is held by a cancellation in the division as well, and so is every `/round amend` of any round of the division, whatever it changes, chiefly because a new time renumbers the rounds. Let it finish, or press Retry or Discard on its notice. The other way round, `/round cancel` and `/division cancel` are refused, naming the job, while a `/round amend` of a round of the division is waiting, running or stopped; and `/results rounds amend` is held by a `/round amend` of the division too.

A button pressed by someone who may not use it, or on a notice whose job no longer stops the queue, is refused, and the log channel records the refusal. So is Retry or Discard pressed while the bot is trying that job: press it again once the try has ended.

## If something looks wrong

| What you see | Usually means |
|---|---|
| A command refuses with a short message only you can see | You are not in the command channel, or you hold neither the manager role nor the league admin role. Check the channel first — it is almost always the channel |
| A command does not appear in Discord's menu at all | The command list has not reached your server yet. Whoever hosts the bot can push it through at once with [`!sync`](#commands) |
| `/driver` takes a member, though test mode is on (or a text field, though it is off) | The bot could not change the `/driver` and `/signup` commands when test mode last changed, and the reply said so. `!sync` shows the right ones at once; a restart does the same. Where no server is claimed, as after a factory reset, either one syncs the global commands and takes `/driver` and `/signup` off every server the bot is on |
| "This command is a league admin's" | It asks for the league admin role, which you do not hold. The table at the top of this guide lists which commands those are; someone holding that role has to run them |
| "No league admin role is configured" | Your league was set up before the bot had one. A server administrator can put that right from any channel with `/bot admin-role`, and every league admin command works again |
| The bot placed a driver but the role did not appear | The bot's own role sits below the role it is trying to grant. Move it up |
| `/division add` or `/season placements-review` refused, naming placements | The season is not in placements yet. Confirm its configuration with `/season config-review`, and close its signup window if it has one |
| `/team add` or a signup setting refused, naming the season | The season's configuration is confirmed, which fixes them until it ends |
| Confirmation refuses over tiers | A division was deleted and left a gap. `/division amend` something into it |
| A command setting a division's channel — `/division lineup-channel`, `/weather channel` and the rest — says no season is live | A division's channels belong to the season being built or raced. Once a season ends they no longer count; set the next season's up once its divisions exist |
| "Unknown track" | The circuit name has to match exactly. Use the ID instead, or `/track list` to see the spellings |
| A round appears at the wrong time to your drivers | You entered local time, not UTC. `/round amend` it |
| The calendar in the channel is out of date | It changes by itself only on an amendment, a cancellation or a restyle of the pictures' dates. Where one of those posts was discarded, or for any other change, run `/division calendar-sync` while the season is still being raced |
| A calendar, a lineup or an attendance sheet stands twice in its channel | The new one was posted but the deletion of the old one stopped the queue. Press Retry on its notice; if a league admin discarded it, the reply and the log channel name the old post with a link to each of its messages, and you delete them by hand |
| A division posts nothing where the others post fine | That division is missing the channel for it. Check step 9 |
| The season will not complete | Some round has not had its appeals review approved. The refusal names them — approve the appeals in each round's submission channel, or cancel a round that will never be raced |
| Drivers placed mid-season were turned down on their own | Every division finished while their placements were still unconfirmed. There was no round left for them, so their placements were discarded and they returned to Not Signed Up |
| "❌ … stopped on a fault in the bot, not on anything you entered" | The bot ran into a fault of its own, not a mistake in what you typed. Where the reply says it may have been partly done, check what the command was meant to change before you run it again. Some commands undo themselves and say so instead — the module is still off, nothing from the paste was saved — with what to do next. Where the reply says the fault is recorded in the log channel, a line there names the command and the kind of fault: if it happens again, give that line to whoever hosts the bot. Where it says the bot host's log, there may be no line in the log channel: ask whoever hosts the bot |
| A ❌ message in the log channel says the queue is stopped at a job, with Retry and Discard buttons | A job failed and nothing behind it runs until it is cleared. Put right what it names, then wait for the bot's next try or press Retry; a league admin can press Discard instead, save on a job that cannot be discarded. See [When a job stops the queue](#when-a-job-stops-the-queue) |
| A message typed in a signup, submission or amendment channel has a ⏳ on it and nothing follows | Its turn is waiting, or its conversation's lane is stopped. Read the ❌ notice in the log channel, which names that channel, and clear it as above. Only that conversation is held; the league and the other conversations carry on |
| A button's message now says "⛔ This is no longer in use. Nothing was changed." (or you were told so privately) | The confirmation or panel behind it has been answered, has lapsed, or was left by a restart, so nothing answers the button any longer. Nothing was changed by your press; the log channel records it. Run the command again if you still want it |
| A confirmation now says "ℹ️ A newer confirmation has replaced this one. Nothing was done from this one." | The same command was run again for the same thing, by you or another member, and only the newer confirmation is live. The log channel names both members. Answer the newer one, or run the command again |
| A button answers "⏳ The bot is starting. Try again in a moment. Nothing was changed." | You pressed it while the bot was still starting, and the start-up had not yet ended. The message was left as it is, and the log channel records the press. Press it again in a moment: a live button works, and one no longer in use is refused as above |
| A command, button or form was acknowledged with ⏳ and its reply never changed | Its job, or one ahead of it, has stopped the queue. Read the ❌ notice in the log channel and clear it as above |
| A forecast, a check-in call or a results submission never came for a round, after a restore or a fault | Its timer was lost: `/season status` marks the step ⚠️ no timer (a forecast has none to lose; one that is stuck has its notice in the log channel). Run `/round rearm` for the round, or for its division, or `/season rearm` for the whole season: it puts back what the round still owes and catches up what fell due |
| Nothing at all is happening on schedule | The bot is not running. Starting it again picks up missed weather phases (of several due for a round, only the latest is posted) and mystery round notices for races still to come, missed check-in calls whose deadline has not yet passed, missed check-in deadlines, the tidying away of forecasts and check-in messages a day after a round, a signup auto-close timer, and a signup close a stop cut off; anything else that came due while it was down is missed |

Anything the bot works out, fails to find, falls back on or fails at is written to the log channel. So is every outcome of a command, button or form that changes something, whoever used it: what it set, what it refused and why (a line starting ⛔), and a confirmation cancelled (↩️) or left to lapse (⌛), each naming the member, or replaced by a newer one or closed by a change to what it listed (↪️), naming both members; a confirmation still open when the bot stopped is recorded as lapsed once it starts again, ending "It lapsed when the bot stopped." (Discarding a stopped job that noted a confirmation ended may make the next start record that confirmation as lapsed, though it was answered, replaced or closed by a change; its notice says so.) A confirmation's buttons Discord would not let the bot remove get one line of their own, saying a press of one is refused. A refusal made before `/bot init` or after `/bot pack`, in a direct message, or by someone on another server is answered as ever but goes to the host's log alone, not to this channel. So does every failure while the bot serves no server, of its own work included: the reply to a command, button or form that fails then ends "The fault is recorded in the bot host's log.", as it does where the bot cannot read its database to find this channel. When something is behaving oddly and this table has not explained it, read that channel — the answer is nearly always sitting in it.

**If the log channel itself cannot take a line,** the bot keeps the line and delivers it later, and tells you so with "⚠️ Failed to write to log channel (id=…). Please check bot permissions." in a reply only you can see, not in the channel where you gave the command. You are told once, however many of your lines fail, and after the reply to your command where it has not been answered yet. Where nobody's command can still be answered, such as a timed job, only the host's log records it. Check the bot's permissions in the log channel; if the log channel was deleted, set a new one, and the lines that waited go there.

---

## Commands

Every command is run in the bot's usual command channel, save where a row says "in any channel". `division` takes the division's name or its tier number, `team` takes the team's shorthand, and `scheduled_at` is written `2026-03-08T20:00:00`, in UTC unless it names a time zone.

| Command | Options | Who | What it does |
|---|---|---|---|
| `/bot init` | `manager_role`, `league_admin_role`, `interaction_channel`, `log_channel` | League admin or server administrator, in any channel | Sets the bot up on your server. Runs once |
| `/bot manager-role` | `role` | League admin or server administrator, in any channel | Changes the role a league manager holds |
| `/bot admin-role` | `role` | League admin or server administrator, in any channel | Changes the role a league admin holds |
| `/bot interaction-channel` | `channel` | League admin or server administrator, in any channel | Changes the one channel commands are given in |
| `/bot log-channel` | `channel` | League admin or server administrator, in any channel | Changes the log channel |
| `/bot base-role` | `role` | League manager | Sets the role your league's members hold. Fixed once a season's configuration is confirmed, unless the role is deleted |
| `/bot driver-role` | `role` | League manager | Sets the role your drivers hold. Fixed once a season's configuration is confirmed, unless the role is deleted |
| `/bot hub-channel` | `channel` | League manager | Sets the channel your members can use the bot from |
| `/bot pack` | — | League admin | Frees the bot from this server, to move the league to another. Asks first |
| `/bot factory-reset` | — | Server owner, in any channel | Erases the league and every message of the bot's. Asks first |
| `/module enable` | `module_name` | League admin | Switches a module on |
| `/module disable` | `module_name` | League admin | Switches a module off. Asks first where it would delete a season's results, or switch attendance off with results |
| `/team add` | — | League manager | Opens a form to add a team. Can be used only until the season's configuration is confirmed |
| `/team modify` | `team` | League manager | Opens a form to change a team's names or its role. The names can be changed only until the season's configuration is confirmed |
| `/team remove` | `team` | League admin | Removes a team. Can be used only until the season's configuration is confirmed |
| `/team list` | — | League manager | Lists the teams with their shorthands and roles |
| `/team lineup` | `division` (optional), `public` (optional) | League manager | Shows who is placed where in the season being raced, to you alone unless `public` is set |
| `/track list` | — | League manager | Lists the circuits and their IDs, to you alone |
| `/season setup` | `game_edition` | League manager | Starts a season. `game_edition` is the year of the game, such as `25` |
| `/season config-review` | — | League manager | Posts the season's configuration for review, with the button that confirms it |
| `/season placements-review` | — | League manager | Posts the season for review, with the button that approves it |
| `/season status` | — | League manager | Shows where every round of the season stands, to you alone |
| `/season rearm` | — | League admin | Puts back the lost timers of every round of the season |
| `/season abort` | — | League admin | Deletes a season whose signup window has not opened. Asks first |
| `/season cancel` | — | League admin | Cancels a season from its signup window on. Asks first |
| `/season complete` | — | League admin | Ends a season whose every division is finished or cancelled |
| `/division add` | `name`, `role`, `tier` | League manager | Adds a division, with a role of its own that the bot can grant. Can be used only while the season is in placements |
| `/division duplicate` | `source_name`, `new_name`, `role`, `tier`, `day_offset` (optional), `hour_offset` (optional) | League manager | Copies a division and its rounds, moving each by the offsets, with a role of its own that the bot can grant. Can be used only while the season is in placements |
| `/division amend` | `name`, `new_name` (optional), `tier` (optional), `role` (optional) | League manager | Changes a division's name, tier or role while the season is in placements. While it is raced, only replaces a role deleted from the server |
| `/division rename` | `current_name`, `new_name` | League manager | Changes a division's name. Can be used only while the season is in placements |
| `/division delete` | `name` | League admin | Deletes a division and its rounds. Can be used only while the season is in placements |
| `/division lineup-channel` | `name`, `channel` | League manager | Sets the channel a division's lineup is posted in |
| `/division calendar-channel` | `name`, `channel` | League manager | Sets the channel a division's calendar is posted in |
| `/division calendar-sync` | `name` | League manager | Posts a division's calendar again. Only while the season is being raced |
| `/division cancel` | `name` | League admin | Cancels a division. Only while the season is being raced. Asks first |
| `/round add` | `division_name`, `format`, `scheduled_at`, `track` (optional) | League manager | Adds a round. `track` is left out for a mystery round, and needed for any other. Can be used only while the season is in placements |
| `/round add-bulk` | `division_name` | League manager | Opens a box to add many rounds to a division, one to a line. Can be used only while the season is in placements |
| `/round add-xml` | — | League manager | Opens a box to add rounds to several divisions, in local time. Can be used only while the season is in placements |
| `/round amend` | `division_name`, `round_number`, `track` (optional), `scheduled_at` (optional), `format` (optional) | League manager | Changes a round's circuit, time or format. From the placements on. Asks first once the season is being raced |
| `/round delete` | `division_name`, `round_number` | League admin | Deletes a round. Can be used only while the season is in placements |
| `/round cancel` | `division_name`, `round_number` | League admin | Cancels a round. Only while the season is being raced. Asks first |
| `/round rearm` | `division_name`, `round_number` (optional) | League manager | Puts back a round's lost timers, or those of every round of the division |
| `/driver assign` | `user`, `division`, `team` | League manager | Places a driver in a team |
| `/driver assign-bulk` | — | League manager | Opens a box to place many drivers, one `<@driver>, division, team` to a line |
| `/driver unassign` | `division`, `user` (optional), `account` (optional) | League manager | Takes back a placement not yet confirmed |
| `/driver reject` | `user` (optional), `account` (optional) | League manager | Turns down an Unassigned driver or, with the signup module off, one whose placements are not confirmed |
| `/driver nationality` | `user`, `nationality` (optional) | League manager | Sets a driver's nationality, or clears it where `nationality` is left out. Only while the signup module is off |
| `/driver move` | `user`, `from_division`, `team`, `to_division` (optional) | League manager | Moves a driver with a confirmed seat to another team, or another division |
| `/driver release` | `division`, `user` (optional), `account` (optional) | League manager | Takes a driver out of one division, where they hold a seat in another |
| `/driver sack` | `user` (optional), `account` (optional) | League admin | Removes a driver from the season |
| `/driver reassign` | `new_user`, `old_user` (optional), `old_account` (optional) | League manager | Makes another Discord account a driver's current one. Name the driver by `old_user`, or by `old_account` where that account has left the server. Only while drivers are being placed |

With test mode on, every `/driver` command names its driver by a mention, and `/signup start` appears. The `/test-mode` commands are always in Discord's menu, but all save `/test-mode toggle` are refused while it is off: see [Testing with test mode](test-mode.md).

**`!sync` sends the bot's commands to Discord again.** It is typed as a message, by the owner of the bot's Discord application and nobody else, on the server or in a direct message to the bot. Use it after an update, or where a command is missing or out of date in Discord's menu. The answer counts the commands sent and deletes itself after 15 seconds: reload Discord (Ctrl+R on a desktop) before using `/driver` or `/signup`. Your own message is deleted too, where the bot has Manage Messages in that channel. Where it fails, the answer says so and names where the reason is: the log channel or, where the bot serves no server or cannot read its database to find that channel, the bot host's log.
