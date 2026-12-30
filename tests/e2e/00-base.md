# 00 — The base

Builds a test league from no database file: every module on, eleven racing teams and the
Reserve team, a two-division test season of three rounds each with forty-five fake drivers
signed up through its signup window and seated, approved and ready to run. Saves that
state as a locked backup, which every later spec restores, and ends by previewing every
picture kind once, as a league setting up its first season would. Read
[the README](README.md) first for the step format and how to report a failure.

Its script, `tools/e2e/specs/spec_00_base.py`, runs these steps by itself, by the same numbers: change the two
together.

## Fixture

Every name and value below is fixed here, once. The later specs reuse them; do not vary them.

| Thing | Value |
|---|---|
| Bot host folder | The folder the bot is started from, with `.env` holding `DB_PATH=bot.db` and `SCHEDULER_DB_PATH=` (empty) |
| League admin role | `@League Admin` — held by you, the tester, who are also the server owner or hold Discord's Administrator permission |
| Manager role | `@League Manager` |
| Base role | `@Members`, set to allow anyone to mention it |
| Driver role | `@Driver` |
| Division roles | `@Division 1`, `@Division 2` |
| Team roles | `@Alpha Racing`, `@Bravo Motorsport`, `@Charlie GP`, `@Delta Racing`, `@Echo Racing`, `@Foxtrot Motorsport`, `@Golf GP`, `@Hotel Racing`, `@India Motorsport`, `@Juliett GP`, `@Kilo Racing`, `@Reserve` |
| Interaction channel | `#bot-commands` |
| Log channel | `#bot-log` |
| Signup channel | `#signup` |
| Signup availability slot | Monday 20:00 UTC, the one slot |
| Division 1 channels | `#d1-calendar`, `#d1-lineup`, `#d1-weather`, `#d1-results`, `#d1-standings`, `#d1-verdicts`, `#d1-rsvp`, `#d1-attendance` |
| Division 2 channels | `#d2-calendar`, `#d2-lineup`, `#d2-weather`, `#d2-results`, `#d2-standings`, `#d2-verdicts`, `#d2-rsvp`, `#d2-attendance` |
| Season | Season #1, game edition `25` (F1 25), season id 1 |
| Divisions | `Division 1` (tier 1, role `@Division 1`), `Division 2` (tier 2, role `@Division 2`) |
| Teams (shorthand — full name — role) | `ALP` — Alpha Racing — `@Alpha Racing`; `BRV` — Bravo Motorsport — `@Bravo Motorsport`; `CHL` — Charlie GP — `@Charlie GP`; `DLT` — Delta Racing — `@Delta Racing`; `ECH` — Echo Racing — `@Echo Racing`; `FOX` — Foxtrot Motorsport — `@Foxtrot Motorsport`; `GLF` — Golf GP — `@Golf GP`; `HTL` — Hotel Racing — `@Hotel Racing`; `IND` — India Motorsport — `@India Motorsport`; `JLT` — Juliett GP — `@Juliett GP`; `KLO` — Kilo Racing — `@Kilo Racing`; `Reserve` — Reserve — `@Reserve` |
| Division 1 seating | Every racing team full: 11 teams × 2 = 22 racing drivers, and 2 in Reserve — 24 in all |
| Division 2 seating | `BRV` (Bravo Motorsport) **empty**, no driver; `CHL` (Charlie GP) **partial**, one driver in its two seats; the other nine full — 19 racing drivers, and 2 in Reserve — 21 in all |
| Points configurations | `Standard` and `Half Points`, seeded by test mode |
| Image outputs | All nine switched on |

**Calendar.** Every time is 20:00 (Division 1) or 21:00 (Division 2), Europe/London, which in
early March is UTC.

| Round | Division 1 | Division 2 |
|---|---|---|
| 1 | `2035-03-01` 20:00 — Normal — Silverstone Circuit (12) | `2035-03-01` 21:00 — Normal — Autodromo Nazionale Monza (16) |
| 2 | `2035-03-08` 20:00 — Sprint — Hungaroring (14) | `2035-03-08` 21:00 — Sprint — Circuit de Spa-Francorchamps (13) |
| 3 | `2035-03-15` 20:00 — Mystery | `2035-03-15` 21:00 — Normal — Circuit Zandvoort (15) |

**Drivers.** Fake drivers, IDs 9000000000000000001 to 9000000000000000045, created, signed up
and approved with the nationality below by `/test-mode roster sign-up-bulk` (step 23) while
signups are open, then all seated in the team and division below by one `/driver assign-bulk` (step 30)
once the season is in placements. Seats are per division, so each division's lineup is its own:
Division 1 fills every team; Division 2 leaves `BRV` empty and `CHL` with one driver.

| ID | Driver | Team | Division | Nationality |
|---|---|---|---|---|
| 9000000000000000001 | Adam Archer | ALP | Division 1 | British |
| 9000000000000000002 | Bruno Bianchi | ALP | Division 1 | Italian |
| 9000000000000000003 | Carlos Cortes | BRV | Division 1 | Spanish |
| 9000000000000000004 | Dirk Dekker | BRV | Division 1 | Dutch |
| 9000000000000000005 | Emil Engel | CHL | Division 1 | German |
| 9000000000000000006 | Felix Fournier | CHL | Division 1 | French |
| 9000000000000000007 | Gabriel Gomes | DLT | Division 1 | Brazilian |
| 9000000000000000008 | Hiro Hayashi | DLT | Division 1 | Japanese |
| 9000000000000000009 | Ian Irwin | ECH | Division 1 | Australian |
| 9000000000000000010 | Jari Jokinen | ECH | Division 1 | Finnish |
| 9000000000000000011 | Kevin Keller | FOX | Division 1 | American |
| 9000000000000000012 | Liam Lavoie | FOX | Division 1 | Canadian |
| 9000000000000000013 | Mateo Morales | GLF | Division 1 | Mexican |
| 9000000000000000014 | Niels Nygaard | GLF | Division 1 | Danish |
| 9000000000000000015 | Olivier Orsini | HTL | Division 1 | Monegasque |
| 9000000000000000016 | Pim Prasert | HTL | Division 1 | Thai |
| 9000000000000000017 | Quinn Quayle | IND | Division 1 | Austrian |
| 9000000000000000018 | Rafael Rossi | IND | Division 1 | Argentine |
| 9000000000000000019 | Samuel Shaw | JLT | Division 1 | British |
| 9000000000000000020 | Tomas Torres | JLT | Division 1 | Italian |
| 9000000000000000021 | Ugo Ulivi | KLO | Division 1 | Spanish |
| 9000000000000000022 | Victor Vance | KLO | Division 1 | Dutch |
| 9000000000000000023 | Willem Wouters | Reserve | Division 1 | German |
| 9000000000000000024 | Xavier Xu | Reserve | Division 1 | French |
| 9000000000000000025 | Yuki Yamada | ALP | Division 2 | Brazilian |
| 9000000000000000026 | Zane Zeller | ALP | Division 2 | Japanese |
| 9000000000000000027 | Aaron Abbott | CHL | Division 2 | Australian |
| 9000000000000000028 | Bastien Blanc | DLT | Division 2 | Finnish |
| 9000000000000000029 | Conor Cole | DLT | Division 2 | American |
| 9000000000000000030 | Diego Duarte | ECH | Division 2 | Canadian |
| 9000000000000000031 | Elias Eriksen | ECH | Division 2 | Mexican |
| 9000000000000000032 | Finn Fischer | FOX | Division 2 | Danish |
| 9000000000000000033 | Gianni Galli | FOX | Division 2 | Monegasque |
| 9000000000000000034 | Hugo Hartley | GLF | Division 2 | Thai |
| 9000000000000000035 | Isaac Ingram | GLF | Division 2 | Austrian |
| 9000000000000000036 | Jonas Janssen | HTL | Division 2 | Argentine |
| 9000000000000000037 | Kai Kimura | HTL | Division 2 | British |
| 9000000000000000038 | Lucas Lambert | IND | Division 2 | Italian |
| 9000000000000000039 | Marco Moretti | IND | Division 2 | Spanish |
| 9000000000000000040 | Noah Novak | JLT | Division 2 | Dutch |
| 9000000000000000041 | Owen Oakley | JLT | Division 2 | German |
| 9000000000000000042 | Pablo Pena | KLO | Division 2 | French |
| 9000000000000000043 | Quentin Quint | KLO | Division 2 | Brazilian |
| 9000000000000000044 | Rory Reid | Reserve | Division 2 | Japanese |
| 9000000000000000045 | Stefan Sommer | Reserve | Division 2 | Australian |

## Conventions in this spec

**The reply** of a step is the bot's answer once the change is done. Almost every command here is a
change on the bot's change queue, which first answers that it has the change in hand and replaces
that within a second or so: a step quotes the outcome alone.

**The log line** of a setting reads `<you> | <command> | Success`, with its values on the lines
beneath, indented two spaces. `<you>` is your display name and mention (see the README).

Every command is run in `#bot-commands`, as you, unless the step says otherwise.

---

## Part A — The server, the modules and the teams

### Before the bot starts

1. **Prepare the server by hand.** In Discord, outside the bot:
   - create every role and channel in the Fixture, with `#bot-commands` in a category, so that
     the channels the bot makes beside it can be seen to be in that category too; on a re-run,
     clear the Fixture's posting channels first, since a previous run's posts remain in them;
   - give yourself `@League Admin`;
   - in `@Members`' settings, switch on **Allow anyone to @mention this role**: steps 12 and 22
     refuse a base role the bot cannot ping (`signup/services/channel_uses.py`, `ping_needs`);
   - drag the bot's own role **above** every role in the Fixture;
   - give the bot, in every Fixture channel, View Channel, Send Messages, Embed Links, Attach
     Files, Read Message History and Manage Messages;
   - give the bot's own role, **on the server itself**, not only on a category or a channel,
     Manage Channels, Manage Roles (Manage Permissions), Manage Messages and Mention @everyone,
     @here, and All Roles. The last lets it ping the division roles and `@League Manager`, which
     not everyone may mention. The others it needs because it replaces
     every permission overwrite of the channels it sets up, `#signup` and the hub, its own
     included (`signup/services/channel_setting.py`, `hub_service.apply_hub_permissions`), so a
     grant held only there is gone after step 12; and it creates each round's results and
     amendment channels in the category of `#bot-commands`, sets their permissions, and deletes
     them when done.

   On the bot host: Inkscape is installed and found (see `CLAUDE.md`, "Working conventions"), and so
   is Inter, the font the default templates name: `sudo apt install fonts-inter` on Debian and
   Raspberry Pi OS, restarting the bot after installing it. Without it every text of every picture
   raises a `Font substituted` notice.
   For team badges to draw, `resources/league/teams/` holds each under the team's shorthand in lower
   case (`alp.svg`). On Linux an upper-case name (`ALP.svg`) is not found, and the badge falls back.
   For flags to draw, `resources/league/flags/` holds the league's flag artwork; without it each
   driver draws the packaged fallback flag, and the image steps report it as an image notice.

   **Expect:** nothing from the bot. This step only prepares what the spec assumes.

2. **Start from no database.** Stop the bot. In the bot host folder, delete each of these that
   exists: `bot.db`, `bot.db-wal`, `bot.db-shm`, `scheduler.db`, `scheduler.db-wal`,
   `scheduler.db-shm`, `bot.bkup.db`, `scheduler.bkup.db`, `backup.lock`, `bot.staged.db`,
   `scheduler.staged.db`, `bot.prerestore.db`, `scheduler.prerestore.db`. (`DB_PATH` names
   `bot.db`, read from the folder the bot is started in; with `SCHEDULER_DB_PATH` empty, the
   bot puts `scheduler.db` beside it. The backup, staged and pre-restore files and
   `backup.lock` sit beside `bot.db` too.)

   **Expect:** none of the files listed remains.

3. **Start the bot:** `python -m leaguebot`, from the bot host folder, with the virtualenv active.

   **Expect:**
   - **Host log:** `Starting bot...`, then `Logged in as <bot user> (id=<bot id>)`, then
     `Synced <n: the number of top-level slash commands> slash command(s)`.
   - `bot.db` and `scheduler.db` now exist in the bot host folder.
   - Nothing posted on Discord: no log channel is set yet.

### Claiming the server

4. **Do:** `/bot init manager_role:@League Manager league_admin_role:@League Admin interaction_channel:#bot-commands log_channel:#bot-log`

   **Expect:**
   - **Reply:**
     ```
     ✅ Bot configuration saved!
     **League admin role**: <@&<League Admin role id>>
     **Manager role**: <@&<League Manager role id>>
     **Interaction channel**: <#<bot-commands id>>
     **Log channel**: <#<bot-log id>>
     ```
   - **Log** (`#bot-log`):
     ```
     <you> | /bot init | Success
       league admin role: League Admin (<@&<League Admin role id>>)
       manager role: League Manager (<@&<League Manager role id>>)
       interaction channel: <#<bot-commands id>>
       log channel: <#<bot-log id>>
     ```

5. **Do:** `/bot base-role role:@Members`

   **Expect:**
   - **Reply:** `✅ **Base role** set to <@&<Members role id>>.`
   - **Log:**
     ```
     <you> | /bot base-role | Success
       role: Members (<@&<Members role id>>) (was not set)
     ```

6. **Do:** `/bot driver-role role:@Driver`

   **Expect:**
   - **Reply:** `✅ **Driver role** set to <@&<Driver role id>>.`
   - **Log:**
     ```
     <you> | /bot driver-role | Success
       role: Driver (<@&<Driver role id>>) (was not set)
     ```

### The modules

7. **Do:** `/module enable module_name:results`

   **Expect:**
   - **Reply:** `✅ Results & Standings module enabled.`
   - **Log:** `<you> | /module enable results | Success`

8. **Do:** `/module enable module_name:attendance`

   **Expect:**
   - **Reply:** `✅ Attendance module enabled.`
   - **Log:** `<you> | /module enable attendance | Success`

9. **Do:** `/module enable module_name:weather`

   **Expect:**
   - **Reply:** `✅ Weather module enabled.`
   - **Log:** `<you> | /module enable weather | Success`

10. **Do:** `/module enable module_name:signup`

    **Expect:**
    - **Reply:** `✅ Signup module enabled.`
    - **Log:** `<you> | /module enable signup | Success`

11. **Do:** `/module enable module_name:images`

    **Expect:**
    - **Reply:** ``✅ Image module enabled. All output aspects start disabled — use `/images config toggle`.``
      Nothing follows it: a further paragraph here means Inkscape was not found.
    - **Log:** `<you> | /module enable images | Success`

12. **Do:** `/signup channel channel:#signup`

    **Expect:**
    - **Reply:** `✅ Signup channel set to <#<signup id>>.`
    - **Log:**
      ```
      <you> | /signup channel | Success
        channel: #signup (was not set)
      ```
    - **Permissions:** the bot replaces every permission of `#signup`. `@everyone` may not view it;
      `@Members` may view it and use commands, and may not send messages; `@League Manager`,
      `@League Admin` and the bot may view it and send messages, and the bot may mention all roles
      there. Nobody else is named.

### The image outputs

13. **Do**, one after another:

    ```
    /images config toggle aspect:Calendar
    /images config toggle aspect:Lineup
    /images config toggle aspect:Session results
    /images config toggle aspect:Standings
    /images config toggle aspect:Attendance sheet
    /images config toggle aspect:Check-in call
    /images config toggle aspect:Weather forecasts
    /images config toggle aspect:Verdicts
    /images config toggle aspect:Verdict banner
    ```

    **Expect**, for each, `<Label>` being the aspect named:
    - **Reply:** `✅ **<Label>** image output **enabled**.`
    - **Log:**
      ```
      <you> | /images config toggle | Success
        <Label> image output: enabled (was disabled)
      ```

### The teams

14. **Do**, once for each of the eleven teams below, in this order: `/team add`, then fill the
    form **Add a team** with the row's **Shorthand**, **Full name** and **Role**, and submit. Type the
    role's name in the **Role** field to find it: scrolling its list may not reach it.

    | Shorthand | Full name | Role |
    |---|---|---|
    | `ALP` | `Alpha Racing` | `@Alpha Racing` |
    | `BRV` | `Bravo Motorsport` | `@Bravo Motorsport` |
    | `CHL` | `Charlie GP` | `@Charlie GP` |
    | `DLT` | `Delta Racing` | `@Delta Racing` |
    | `ECH` | `Echo Racing` | `@Echo Racing` |
    | `FOX` | `Foxtrot Motorsport` | `@Foxtrot Motorsport` |
    | `GLF` | `Golf GP` | `@Golf GP` |
    | `HTL` | `Hotel Racing` | `@Hotel Racing` |
    | `IND` | `India Motorsport` | `@India Motorsport` |
    | `JLT` | `Juliett GP` | `@Juliett GP` |
    | `KLO` | `Kilo Racing` | `@Kilo Racing` |

    **Expect**, for each, `<full name>`, `<shorthand>` and `<role>` being the row's:
    - **Reply:** ``✅ Team "<full name>" added as `<shorthand>`, with role <@&<role id>>.``
    - **Log:**
      ```
      <you> | /team add | Success
        team: <full name>
        shorthand: <shorthand>
        role: <full name> (<@&<role id>>)
      ```

15. **Do:** `/team modify team:Reserve`. The autocomplete offers the Reserve team. The form,
    "Modify a team", holds the **Role** field alone, empty, with the description `Granted to every
    Reserve driver. Leave it empty to clear the role.`: no Shorthand or Full name. Choose
    `@Reserve`, and submit.

    **Expect:**
    - **Reply:** `✅ Reserve team role: no role → Reserve (<@&<Reserve role id>>).`
    - **Log:**
      ```
      <you> | /team modify | Success
        role: no role → Reserve (<@&<Reserve role id>>)
      ```

16. **Do:** `/team list`

    **Expect:**
    - **Reply:** headed `**Server team list:**`, then one line per team in the form
      ``  <full name> — `<shorthand>` → <@&<role id>>``: the eleven teams of the Fixture, alphabetically by full name (`ALP` to `KLO`), then
      ``  Reserve — `Reserve` → <@&<Reserve role id>>`` last.
    - **Log:** nothing; it is a view.

---

## Part B — The season, test mode, its signups and its calendar

### Setting up the season

17. **Do:** `/season setup game_edition:25`

    **Expect:**
    - **Reply:**
      ```
      ✅ Season setup started. **Season #1 (F1 25)** is being configured.

      Settle its team list, its modules and their settings, and test mode, then run `/season config-review` to confirm the configuration.
      Its divisions and rounds are added once it reaches placements.
      ```
    - **Log:**
      ```
      <you> | /season setup | Success
        season: Season #1 (F1 25)
      ```

18. **Do:** `/test-mode toggle`

    **Expect:**
    - **Reply:**
      ```
      ✅ Test mode **enabled**. Use `/test-mode advance` to step through phases, or `/season status` to see where each round stands.
      📌 Added default point configs: **Standard, Half Points**

      🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just changed. Reloading clears every reply only you can see, this one included.
      ```
    - **Log:**
      ```
      <you> | /test-mode toggle | Success
        test mode: enabled (was disabled)
        points configurations seeded: Standard, Half Points
      ```
    - **Then reload Discord** (Ctrl+R on desktop), once you have read the reply: the toggle swapped
      `/driver` and `/signup` for their test-mode forms, and a client loaded before it still offers
      the old ones, which Discord answers with `Unknown Integration`. Step 19 is the first to need it.

### The signup's availability slot

19. A signup window needs an availability slot. One may be added until the season's signups first
    open, after the configuration is confirmed (step 21) included; it is added now, beside the rest
    of the signup module's settings, which that confirmation fixes.

    **Do:** `/signup time-slot add day:Monday time:20:00`

    **Expect:**
    - **Reply:**
      ```
      **Availability Time Slots**
      #1 — Monday 20:00 UTC
      ```
    - **Log:**
      ```
      <you> | /signup time-slot add | Success
        day: Monday
        time: 20:00
      ```

### Confirming the configuration

20. **Do:** `/season config-review`

    **Expect:**
    - **Reply:** `✅ Configuration review posted.`
    - **Posts** (`#bot-commands`, public), one message per section; the parts that identify them:
      - the first, opening `**Configuration Review (Season #1 — F1 25)**`, then
        `  Test mode: ✅ On`, then under `**Modules**` the five lines in the order Weather, Signup,
        Results, Attendance, Images, each `✅ Enabled` and then its note on whether the choice can
        still change: Signup's `  Signup: ✅ Enabled — fixed for the season once the configuration
        is confirmed | Channel: <#<signup id>>`, and every other module's
        `  <Module>: ✅ Enabled — can be switched off later, but not back on once placements are
        confirmed`; then `**Roles**` with `  Base role: <@&<Members role id>>` and
        `  Driver role: <@&<Driver role id>>`; then `**Teams**`, one line per team of the form
        ``  <full name> — `<shorthand>` → <@&<role id>>``: the eleven teams of the Fixture,
        alphabetically by full name (`ALP` to `KLO`), then ``  Reserve — `Reserve` → <@&<Reserve role id>>``.
      - one message per module's settings, and one headed `**Image output**`;
      - no message opening `⛔ **The configuration cannot be confirmed yet.**`;
      - last, the question, with a **✅ Confirm configuration** button:
        ```
        📋 **Do you confirm this season's configuration?**
        Reviewed by <@<your id>>. Confirmation is open to them or to a league admin for the next 5 minutes. Once confirmed, the team list, the game edition, test mode and the signup module, save its time slots, are fixed for this season.
        ```
    - **Log:** `<you> | /season config-review | Review posted`

21. **Do:** within five minutes, press **✅ Confirm configuration** on the question.

    **Expect:** Discord first shows you "… is thinking…", which the reply replaces.
    - **Reply:** ``✅ Season #1's configuration is confirmed. The season now waits for its signup window — open it with `/signup open`.``
    - **Posts:** every message step 20 posted in `#bot-commands` is deleted.
    - **Log:**
      ```
      <you> | /season config-review | Confirmed
        season: Season #1
        stage: WAITING
      ```

### The signup window

22. **Do:** `/signup open`

    **Expect:**
    - **Reply:** `✅ Signups opened. Button posted in <#<signup id>>.`
    - **Posts** (`#signup`): one plain message, no embed, with a **Sign Up** button beneath it,
      pinging `@Members`, its text:
      ```
      **🏁 Driver Signups Are Open!**

      **Available time slots:**
      - Monday 20:00 UTC

      **Tracks:**
      No tracks specified

      **Time type:** Time Trial
      **Time image proof:** Required
      **Nationality:** Required

      <@&<Members role id>> — click below to sign up!
      ```
      The season moves from waiting to signups; nothing posts that.
    - **Log:** `<you> | /signup open | Success`

23. **Do:** `/test-mode roster sign-up-bulk`. In the form **Sign up fake drivers**, paste the
    following into **Paste ID,Driver name,Nationality**, and submit. The header line is
    optional. Each driver is created, signed up with the default answers and approved, left
    Unassigned with no seat; no signup channel, review panel, role or post is made for a fake
    driver (`signup/services/fake_signups.py`). The nationalities are taken because
    `/images config nationality-toggle` is on, as a fresh database has it.

    (Optional: `tools/data-generator/test-roster/generate_test_roster.py --record` writes a
    `sign_up.csv` in this shape, in `tools/data-generator/`. Its drivers are not the Fixture's:
    for the base, paste the list below.)

    ```
    ID,Driver name,Nationality
    9000000000000000001,Adam Archer,British
    9000000000000000002,Bruno Bianchi,Italian
    9000000000000000003,Carlos Cortes,Spanish
    9000000000000000004,Dirk Dekker,Dutch
    9000000000000000005,Emil Engel,German
    9000000000000000006,Felix Fournier,French
    9000000000000000007,Gabriel Gomes,Brazilian
    9000000000000000008,Hiro Hayashi,Japanese
    9000000000000000009,Ian Irwin,Australian
    9000000000000000010,Jari Jokinen,Finnish
    9000000000000000011,Kevin Keller,American
    9000000000000000012,Liam Lavoie,Canadian
    9000000000000000013,Mateo Morales,Mexican
    9000000000000000014,Niels Nygaard,Danish
    9000000000000000015,Olivier Orsini,Monegasque
    9000000000000000016,Pim Prasert,Thai
    9000000000000000017,Quinn Quayle,Austrian
    9000000000000000018,Rafael Rossi,Argentine
    9000000000000000019,Samuel Shaw,British
    9000000000000000020,Tomas Torres,Italian
    9000000000000000021,Ugo Ulivi,Spanish
    9000000000000000022,Victor Vance,Dutch
    9000000000000000023,Willem Wouters,German
    9000000000000000024,Xavier Xu,French
    9000000000000000025,Yuki Yamada,Brazilian
    9000000000000000026,Zane Zeller,Japanese
    9000000000000000027,Aaron Abbott,Australian
    9000000000000000028,Bastien Blanc,Finnish
    9000000000000000029,Conor Cole,American
    9000000000000000030,Diego Duarte,Canadian
    9000000000000000031,Elias Eriksen,Mexican
    9000000000000000032,Finn Fischer,Danish
    9000000000000000033,Gianni Galli,Monegasque
    9000000000000000034,Hugo Hartley,Thai
    9000000000000000035,Isaac Ingram,Austrian
    9000000000000000036,Jonas Janssen,Argentine
    9000000000000000037,Kai Kimura,British
    9000000000000000038,Lucas Lambert,Italian
    9000000000000000039,Marco Moretti,Spanish
    9000000000000000040,Noah Novak,Dutch
    9000000000000000041,Owen Oakley,German
    9000000000000000042,Pablo Pena,French
    9000000000000000043,Quentin Quint,Brazilian
    9000000000000000044,Rory Reid,Japanese
    9000000000000000045,Stefan Sommer,Australian
    ```

    **Expect:**
    - **Reply:** ``✅ Signed up and approved **45** fake driver(s). Close signups with `/signup close`, then seat each with `/driver assign`.``
    - **Posts:** nothing.
    - **Log:**
      ```
      <you> | /test-mode roster sign-up-bulk | Success
        drivers signed up: 45
      ```

24. **Do:** `/signup close`

    **Expect:** no confirmation is asked: no driver is part-way through a signup, the fake drivers
    being Unassigned.
    - **Reply:** `✅ Signups closed.`
    - **Posts** (`#signup`): the message step 22 posted, with its **Sign Up** button, is deleted,
      and `🔒 Signups are now closed.` is posted. The season moves from signups to placements;
      nothing posts that.
    - **Log:**
      ```
      <you> | /signup close | Success
        drivers returned to Not Signed Up: 0
      ```

### The divisions

25. **Do:** `/division add name:Division 1 role:@Division 1 tier:1`

    **Expect:**
    - **Reply:**
      ```
      ✅ Division **Division 1** (Tier 1) added.
      Role: <@&<Division 1 role id>>

      **Divisions:**
        📂 **Division 1** (Tier 1) | <@&<Division 1 role id>>
      ```
    - **Log:**
      ```
      <you> | /division add | Success
        division: Division 1, tier: 1
      ```

26. **Do:** `/division add name:Division 2 role:@Division 2 tier:2`

    **Expect:**
    - **Reply:**
      ```
      ✅ Division **Division 2** (Tier 2) added.
      Role: <@&<Division 2 role id>>

      **Divisions:**
        📂 **Division 1** (Tier 1) | <@&<Division 1 role id>>
        📂 **Division 2** (Tier 2) | <@&<Division 2 role id>>
      ```
    - **Log:**
      ```
      <you> | /division add | Success
        division: Division 2, tier: 2
      ```

### The calendar

27. **Do:** `/round add-xml`. In the form **Add rounds from XML**, paste the following into
    **XML payload**, and submit.

    ```xml
    <config>
      <division name="Division 1">
        <round>
          <datetime>2035-03-01T20:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Normal</format>
          <track>12</track>
        </round>
        <round>
          <datetime>2035-03-08T20:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Sprint</format>
          <track>14</track>
        </round>
        <round>
          <datetime>2035-03-15T20:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Mystery</format>
        </round>
      </division>
      <division name="Division 2">
        <round>
          <datetime>2035-03-01T21:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Normal</format>
          <track>16</track>
        </round>
        <round>
          <datetime>2035-03-08T21:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Sprint</format>
          <track>13</track>
        </round>
        <round>
          <datetime>2035-03-15T21:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Normal</format>
          <track>15</track>
        </round>
      </division>
    </config>
    ```

    **Expect:**
    - **Reply:**
      ```
      ✅ Added rounds to 2 division(s).
        **Division 1**: 3 round(s) in total
        **Division 2**: 3 round(s) in total
      ```
    - **Log:**
      ```
      <you> | /round add-xml | Success
        division: Division 1, now holds 3 round(s)
        division: Division 2, now holds 3 round(s)
      ```

### The division channels

28. **Do**, for **Division 1**, one after another:

    ```
    /division calendar-channel name:Division 1 channel:#d1-calendar
    /division lineup-channel name:Division 1 channel:#d1-lineup
    /weather channel name:Division 1 channel:#d1-weather
    /results channel results name:Division 1 channel:#d1-results
    /results channel standings name:Division 1 channel:#d1-standings
    /results channel verdicts name:Division 1 channel:#d1-verdicts
    /attendance channel rsvp name:Division 1 channel:#d1-rsvp
    /attendance channel attendance name:Division 1 channel:#d1-attendance
    ```

    **Expect**, for each row: the **Reply**, and a **Log** line of three lines, the first as the table gives it, then:
    ```
      division: Division 1
      channel: #<the channel's name, e.g. d1-calendar> (was not set)
    ```

    | Command | Reply | Log, first line |
    |---|---|---|
    | `/division calendar-channel name:Division 1 channel:#d1-calendar` | `✅ Calendar channel for **Division 1** set to <#<d1-calendar id>>.` | `<you> \| /division calendar-channel \| Success` |
    | `/division lineup-channel name:Division 1 channel:#d1-lineup` | `✅ Lineup channel for **Division 1** set to <#<d1-lineup id>>.` | `<you> \| /division lineup-channel \| Success` |
    | `/weather channel name:Division 1 channel:#d1-weather` | `✅ Weather forecast channel for **Division 1** set to <#<d1-weather id>>.` | `<you> \| /weather channel \| Success` |
    | `/results channel results name:Division 1 channel:#d1-results` | `✅ Results channel for **Division 1** set to <#<d1-results id>>.` | `<you> \| /results channel results \| Success` |
    | `/results channel standings name:Division 1 channel:#d1-standings` | `✅ Standings channel for **Division 1** set to <#<d1-standings id>>.` | `<you> \| /results channel standings \| Success` |
    | `/results channel verdicts name:Division 1 channel:#d1-verdicts` | `✅ Verdicts channel for **Division 1** set to <#<d1-verdicts id>>.` | `<you> \| /results channel verdicts \| Success` |
    | `/attendance channel rsvp name:Division 1 channel:#d1-rsvp` | `✅ RSVP channel for **Division 1** set to <#<d1-rsvp id>>.` | `<you> \| /attendance channel rsvp \| Success` |
    | `/attendance channel attendance name:Division 1 channel:#d1-attendance` | `✅ Attendance channel for **Division 1** set to <#<d1-attendance id>>.` | `<you> \| /attendance channel attendance \| Success` |

29. **Do**, for **Division 2**, one after another:

    ```
    /division calendar-channel name:Division 2 channel:#d2-calendar
    /division lineup-channel name:Division 2 channel:#d2-lineup
    /weather channel name:Division 2 channel:#d2-weather
    /results channel results name:Division 2 channel:#d2-results
    /results channel standings name:Division 2 channel:#d2-standings
    /results channel verdicts name:Division 2 channel:#d2-verdicts
    /attendance channel rsvp name:Division 2 channel:#d2-rsvp
    /attendance channel attendance name:Division 2 channel:#d2-attendance
    ```

    **Expect**, for each row: the **Reply**, and a **Log** line of three lines, the first as the table gives it, then:
    ```
      division: Division 2
      channel: #<the channel's name, e.g. d2-calendar> (was not set)
    ```

    | Command | Reply | Log, first line |
    |---|---|---|
    | `/division calendar-channel name:Division 2 channel:#d2-calendar` | `✅ Calendar channel for **Division 2** set to <#<d2-calendar id>>.` | `<you> \| /division calendar-channel \| Success` |
    | `/division lineup-channel name:Division 2 channel:#d2-lineup` | `✅ Lineup channel for **Division 2** set to <#<d2-lineup id>>.` | `<you> \| /division lineup-channel \| Success` |
    | `/weather channel name:Division 2 channel:#d2-weather` | `✅ Weather forecast channel for **Division 2** set to <#<d2-weather id>>.` | `<you> \| /weather channel \| Success` |
    | `/results channel results name:Division 2 channel:#d2-results` | `✅ Results channel for **Division 2** set to <#<d2-results id>>.` | `<you> \| /results channel results \| Success` |
    | `/results channel standings name:Division 2 channel:#d2-standings` | `✅ Standings channel for **Division 2** set to <#<d2-standings id>>.` | `<you> \| /results channel standings \| Success` |
    | `/results channel verdicts name:Division 2 channel:#d2-verdicts` | `✅ Verdicts channel for **Division 2** set to <#<d2-verdicts id>>.` | `<you> \| /results channel verdicts \| Success` |
    | `/attendance channel rsvp name:Division 2 channel:#d2-rsvp` | `✅ RSVP channel for **Division 2** set to <#<d2-rsvp id>>.` | `<you> \| /attendance channel rsvp \| Success` |
    | `/attendance channel attendance name:Division 2 channel:#d2-attendance` | `✅ Attendance channel for **Division 2** set to <#<d2-attendance id>>.` | `<you> \| /attendance channel attendance \| Success` |

---

## Part C — The seating, the approval and the backup

### Seating the drivers

30. Under test mode `/driver` is the test-mode group, and its `assign-bulk` takes every
    placement from one pasted list: a driver to a line, `<@id>, division, team`, the driver as a
    mention, the division by its name and the team by its shorthand. Every line is judged as a
    single `/driver assign` is, in the order of the list, and the 45 are placed together or not at
    all. (`06-signup-and-drivers.md` seats drivers one by one.)

    **Do:** `/driver assign-bulk`. In the form **Assign drivers in bulk**, paste the following
    into **<@driver>, division, team — one per line**, and submit. A team's two seats are taken
    in the order its drivers are listed, so Aaron Abbott holds `CHL`'s first seat in Division 2.
    No refusal is expected for Division 2's empty `BRV` or half-filled `CHL`: nothing requires a
    team's seats filled.

    ```
    <@9000000000000000001>, Division 1, ALP
    <@9000000000000000002>, Division 1, ALP
    <@9000000000000000003>, Division 1, BRV
    <@9000000000000000004>, Division 1, BRV
    <@9000000000000000005>, Division 1, CHL
    <@9000000000000000006>, Division 1, CHL
    <@9000000000000000007>, Division 1, DLT
    <@9000000000000000008>, Division 1, DLT
    <@9000000000000000009>, Division 1, ECH
    <@9000000000000000010>, Division 1, ECH
    <@9000000000000000011>, Division 1, FOX
    <@9000000000000000012>, Division 1, FOX
    <@9000000000000000013>, Division 1, GLF
    <@9000000000000000014>, Division 1, GLF
    <@9000000000000000015>, Division 1, HTL
    <@9000000000000000016>, Division 1, HTL
    <@9000000000000000017>, Division 1, IND
    <@9000000000000000018>, Division 1, IND
    <@9000000000000000019>, Division 1, JLT
    <@9000000000000000020>, Division 1, JLT
    <@9000000000000000021>, Division 1, KLO
    <@9000000000000000022>, Division 1, KLO
    <@9000000000000000023>, Division 1, Reserve
    <@9000000000000000024>, Division 1, Reserve
    <@9000000000000000025>, Division 2, ALP
    <@9000000000000000026>, Division 2, ALP
    <@9000000000000000027>, Division 2, CHL
    <@9000000000000000028>, Division 2, DLT
    <@9000000000000000029>, Division 2, DLT
    <@9000000000000000030>, Division 2, ECH
    <@9000000000000000031>, Division 2, ECH
    <@9000000000000000032>, Division 2, FOX
    <@9000000000000000033>, Division 2, FOX
    <@9000000000000000034>, Division 2, GLF
    <@9000000000000000035>, Division 2, GLF
    <@9000000000000000036>, Division 2, HTL
    <@9000000000000000037>, Division 2, HTL
    <@9000000000000000038>, Division 2, IND
    <@9000000000000000039>, Division 2, IND
    <@9000000000000000040>, Division 2, JLT
    <@9000000000000000041>, Division 2, JLT
    <@9000000000000000042>, Division 2, KLO
    <@9000000000000000043>, Division 2, KLO
    <@9000000000000000044>, Division 2, Reserve
    <@9000000000000000045>, Division 2, Reserve
    ```

    **Expect:**
    - **Reply:** `✅ Assigned **45** driver(s).`
    - **Log:**
      ```
      <you> | /driver assign-bulk | Success
        placed: 45
      ```
      then one line for each driver, in the order of the list, of the form
      `` `<driver>` (<@ID>) → <team's full name> in <division>``: the first
      `` `Adam Archer` (<@9000000000000000001>) → Alpha Racing in Division 1``, the last
      `` `Stefan Sommer` (<@9000000000000000045>) → Reserve in Division 2``. A long record may arrive as
      several messages.
    - No role is granted and no lineup is posted: the placement is unconfirmed until the season
      is approved.

### Approving the season

31. **Do:** `/season placements-review`

    **Expect:**
    - **Reply:** `✅ Placements review posted.` and, where any
      picture drew with notices — a fallback team badge or flag, where `resources/league/` holds
      no artwork for it — a blank line and a section headed `⚠️ **Image notices**` naming each
      picture with its notices beneath.
    - **Posts** (`#bot-commands`, public), in this order:
      - `🎨 Drawing the graphics for this review — one moment.`, deleted once the pictures are up;
      - the report, one message per section: the first opening
        `**Season Review (Season #1 — F1 25)**` and `**Modules**`, with the five modules in the
        order Weather, Signup, Results, Attendance, Images, each `✅ Enabled` and then the same note as
        the configuration review's line for it, Signup's ending ` | Channel: <#<signup id>>` (a
        note is not a fault); one per module's settings, one headed `**Image output**`; then, for each
        division in turn, a banner `# DIVISION 1 (Tier 1)` (or `# DIVISION 2 (Tier 2)`) between two
        rules of `─`, a message opening `📂 **Configuration**` with
        `  Role: <@&<Division N role id>>`, `  Calendar channel: <#<dN-calendar id>>`,
        `  Lineup channel: <#<dN-lineup id>>` and each module's channel lines, and then the
        division's two pictures, each a message with a PNG attached: `📅 **Calendar**`, then
        `🏎️ **Lineup**`. Look at each as a PNG: the calendar holds the division's three rounds on
        their dates, round 3 of Division 1 as a mystery round; each lineup holds eleven team blocks, `Alpha Racing` to
        `Kilo Racing`, and a reserve block, each driver by name with the flag of their
        nationality where `resources/league/flags/` holds it, else the packaged fallback flag,
        reported as an image notice. Division 1: every block with both seats named, and two
        reserves.
        Division 2: the `Bravo Motorsport` block drawn with both seats blank, the `Charlie GP`
        block with its first seat named and its second blank, every other block full, and two
        reserves. A blank seat is drawn with its name cleared and no flag, and raises no
        image notice (`image_lineup_service.put_seat_name`). The drawing notice above is
        deleted once Division 2's lineup is up;
      - nothing reporting a fault, and no line naming a round as already run or inside a
        window. In particular, nothing about Division 2's empty `Bravo Motorsport` or
        half-filled `Charlie GP`: no review check counts a team's empty seats. The one lineup
        check counts team blocks and the drivers in each against the template's slots
        (`lineup_review_problems`), and eleven teams fill the default template's eleven blocks
        exactly;
      - last, the question, with a **✅ Approve** button:
        ```
        📋 **Do you accept this season configuration?**
        Reviewed by <@<your id>>. Approval is open to them or to a league admin for the next 5 minutes, after which this review expires and must be run again.
        ```
    - **Log:** `<you> | /season placements-review | Review posted`, and, where a picture drew
      with notices, a line naming that picture and its notices.

32. **Do:** within five minutes, press **✅ Approve** on the question.

    **Expect:** Discord first shows you "… is thinking…", which the reply replaces.
    - **Reply**, with three buttons, **💾 Save, then approve**, **Approve without saving** and
      **❌ Cancel**:
      ```
      💾 **Save the databases before approving?**
      Approving arms the schedule, grants the roles and posts the lineups, which is a laborious thing to build again. Nothing is saved yet.
      This review expires <timestamp: five minutes after the question was posted> whichever you choose, so answer before then.
      ```
    - Nothing posted, nothing in the log yet.

33. **Do:** press **Approve without saving**.

    **Expect:**
    - **The question** is replaced by `✅ Approving without saving.`, with no buttons left.
    - **Reply:**
      ```
      ✅ **Season approved and activated!**
      Season #1 (ID: 1)
      ```
      followed, where a picture drew with notices, by a blank line and a
      `⚠️ **Image notices**` section, each picture with a *see them in the log* link and its
      notices, in the order the approval's jobs ran, division by division: Division 1's lineup
      (`lineup — Division 1`), its calendar (`calendar — Season 1 Division 1`), its opening
      standings tables and its attendance sheet, then Division 2's. No
      `⚠️ **Not everything could be done**` section.
    - **Posts:**
      - `#bot-commands`: every message of the review (step 31) is deleted. Then
        `🎨 Posting lineups, calendars and opening classifications — one moment.`, deleted once
        the posts are made.
      - `#d1-lineup`, `#d2-lineup`: the division's lineup, as a picture, as in step 31:
        Division 2's `Bravo Motorsport` with both seats blank and `Charlie GP` with one.
      - `#d1-calendar`, `#d2-calendar`: the division's calendar, as a picture.
      - `#d1-standings`, `#d2-standings`: the opening classification, two messages of one picture
        each, drivers then constructors, every driver
        and team on zero with the season's rounds drawn empty. Drivers: the racing drivers
        alone, reserves left out, ordered by team then driver — 22 in Division 1, 19 in Division 2.
        Teams: every racing team of the division, the Reserve team left out, alphabetically —
        eleven in each, Division 2's empty `Bravo Motorsport` among them on zero
        (`opening_driver_standings`, `opening_team_standings`).
      - `#d1-attendance`, `#d2-attendance`: the opening attendance sheet, as a picture, every
        racing driver on zero, reserves left out, ordered as the opening text sheet orders them:
        by team, then by driver. 22 rows
        in Division 1, 19 in Division 2.
      - Nothing in the weather, results, verdicts or RSVP channels.
      Each of these pictures is posted alone, with no message text.
    - **Roles:** none granted. Fake drivers have no Discord account, and the approval grants
      roles to real drivers only.
    - **Log:**
      ```
      <you> | /season placements-review | Placements confirmed
        season: 1
      ```
      and before it, where the pictures drew with notices, eight entries, one a job of the approval in
      the order of the reply's section, the two standings pictures of a division sharing one. Each
      opens ``<you> | the ✅ Approve button of `/season placements-review` |`` and goes on with the
      notice block of each of its pictures.

### Saving the base

34. **Do:** `/test-mode backup save`

    **Expect:**
    - **Reply:**
      ```
      ✅ Saved. The backup holds <size: the backup's size in KB> KB and replaces whatever was there before.
      Lock it with `/test-mode backup lock` if you want to keep this one.
      ```
    - **Log:**
      ```
      <you> | /test-mode backup save | Success
        size: <size: as in the reply> KB
      ```
    - `bot.bkup.db` and `scheduler.bkup.db` now exist in the bot host folder.

35. **Do:** `/test-mode backup lock`

    **Expect:**
    - **Reply:** ``🔒 Locked. `/test-mode backup save` will refuse to overwrite it until you run this again.``
    - **Log:**
      ```
      <you> | /test-mode backup lock | Success
        backup: locked
      ```
    - `backup.lock` now exists in the bot host folder.

---

## Part D — The pictures

Every image output is on (step 13), so every timed posting of a season goes out as a picture.
This part says how a picture's image notices read and what each of the season's postings draws,
and then previews each kind on demand, once, as a league setting up its first season would. The
previews change nothing, the backup included, so they run here, after it.

### Artwork and image notices

The base ships no league artwork: `resources/league/` may hold none. Where it holds none, every
picture draws the **packaged fallbacks** — `resources/defaults/<class>/fallback.svg`
for a flag, a team badge, a track or a driver portrait — and the bot's own closed-set files for
the markers, weather icons and tyres. That is no fault, and nothing posts as text for it, but each
picture **reports** what it fell back on, as image notices:

- **A timed posting** (a forecast, a check-in call, a results table, a standings picture, an
  attendance sheet, a verdict, a banner, a final classification) writes its notices to `#bot-log`
  as one line of its job, opening as every line of the log does with whoever caused it (`the bot`
  where nobody did) and the change it ran for, in one entry for the whole job, which arrives as
  several messages where it is long:
  ```
  <you or the bot> | <the change> | Image render notices — <what was drawn>:
  Artwork not supplied by the league ×<n: how many>
  - no `flag` image is supplied for “<a country>”; the directory's fallback was drawn instead. (×<n>)
  - no `team` image is supplied for “<a team's shorthand>”; the directory's fallback was drawn instead. (×<n>)
  ```
  Each kind of notice is headed in plain words and never by a code, and no line names a template
  by its key. A flag is named by the country of the driver's nationality or of the circuit
  (`United Kingdom`, not `British`). The headings: `Font substituted`, `Text set smaller`, `Artwork not supplied by the league`,
  `Packaged artwork stretched`, `Field left empty`, `Crop point off the canvas` and `Tier colours
  not applied`. A notice met once names its field (``- `<field id>` — …``) and the heading carries
  no count; one met many times is counted (`(×<n>)`), and a heading over several carries their total
  (`×<n>`). A closed-set class drawn from the bot's own file sits under the same
  `Artwork not supplied by the league` heading and reads instead
  ``the configured `<class>` directory has no image for “<datum>”; the bot's own `<slug>.svg` was drawn instead.``
  A division logo's fallback is blank by design and raises no notice.
- **A command that draws** (a review, the approval, the completion, a results approval or
  amendment, a results sync, a standings sync, an attendance sync, `/attendance post-check-in`, a
  mid-season attendance penalty change, a driver assigned, moved, released or sacked mid-season,
  `/driver assign-bulk`, the mid-season confirmation of the placements, `/round rearm` of one
  round) ends its reply with `⚠️ **Image notices**`, each picture under its name with a *see them in
  the log* link and its notices beneath, as steps 31 and 33 say.
- **A command whose pictures are drawn once it has replied** (`/test-mode advance`, `/round rearm`
  of a division, `/season rearm`, a cancellation refused at its save, `/results standings keep`, a
  results or standings channel moved, the pictures' time zone, clock or date format changed, the
  calendar output switched on, and the points-configuration button pressed for a round's last
  session) replies as its step quotes, and that reply is then edited to gain the same section once
  the pictures are up. Each change of the queue adds a section under a heading of its own: one a
  division for `/results standings keep`, one a round for a re-arming. A section the reply has no
  room left for comes as a further message only you see. A picture up more than fourteen minutes
  after the command, or after a restart, has its notices in `#bot-log` alone.
- **A preview** ends its reply with the same `⚠️ **Image notices**` section, each picture under its
  name and a link to the same block in `#bot-log`.
- **A reply too long for one message** goes on in further messages only you see. A *see them in the
  log* link leads to the first message of the entry in `#bot-log`.

No picture should post as text in this spec. A line in `#bot-log` naming a picture which was not
drawn (for example `… | ⚠️ Weather image — …`) is a failure: report it.

### What each step drew

The postings below are a season's as [`08-full-season.md`](08-full-season.md) runs it: the steps
and the Part the table names are that spec's, the approval excepted. The subject is how a
picture's notices are headed in `#bot-log`.

| Step | Picture | Channel | Message text with it | Notices headed |
|---|---|---|---|---|
| Approval (`00-base.md` step 33) | Calendar, lineup, opening standings (drivers, constructors), opening attendance sheet | `#dN-calendar`, `#dN-lineup`, `#dN-standings`, `#dN-attendance` | as `00-base.md` step 33 | the approval's reply |
| Weather Phase 1, 2, 3 | The forecast, one per phase, the last superseding the one before; a Sprint round's on the sprint templates | `#dN-weather` | `<@&<Division N role id>>` alone | `round <R> in **Division N**, phase <P>` |
| Mystery notice | The mystery notice | `#d1-weather` | none | `round 3 in **Division 1**, the mystery round notice` |
| Check-in call | The check-in picture, with the call's embed and buttons | `#dN-rsvp` | `<@&<Division N role id>>` | `check-in call of round <R> in Season 1 **Division N**` |
| Results, each session | One per session: two for a Normal or Mystery round, four for a Sprint | `#dN-results` | none: the picture draws `Provisional Results`, `Post-Race Penalty Results` or `Final Results` | `Season 1 Division N round <R> — <session>` |
| Standings, after each round | Drivers, then constructors | `#dN-standings` | none: the picture draws the label | `Season 1 Division N round <R> — drivers standings` (and `— constructors standings`) |
| Attendance, at each report approval and at `/attendance sync` | The attendance sheet; posted twice where a threshold is crossed, the second marking the driver sanctioned | `#dN-attendance` | none | `Season 1 Division N — attendance after round <R>` |
| Verdicts, where a penalty or a correction is applied | A banner over the batch, then one verdict per penalty, no further action included | `#dN-verdicts` | the verdict: `<@<driver id>>` | `Season 1 · Division N · Round <R> · <session> · <driver>`; the banner `Season 1 · Division N · Round <R> · Verdict banner` |
| A threshold crossed (Round 2 of each division) | The sanction's card, then the lineup again | `#dN-verdicts`, `#dN-lineup` | see `08-full-season.md` steps 44 and 56 | — |
| Completion (Part G) | Final standings (drivers, constructors), final attendance sheet | `#dN-standings`, `#dN-attendance` | none | `Season 1 Division N — Final Classification — drivers standings`; `Season 1 Division N — attendance, Final Classification` |

### Previews

A preview draws the league's own season and answers you alone, after a moment, with the pictures
attached. It writes no log line of its own: `#bot-log` receives only its notice block, where
there is one. Its reply, in every step below:

```
**Preview — <title>** for `<division>`, round <R> — season 1
✅ <label of the first picture>
✅ <label of the next picture>
…

⚠️ **Image notices**
**<label> — <division>, round <R>** ([see them in the log](<link to the #bot-log message>))
Artwork not supplied by the league ×<n>
- <detail> (×<n>)
```

with `, round <R>` left out for the calendar and the lineup. No line saying the season's
placements are yet to be confirmed, none saying the division has no seated driver, none about
drivers recording no nationality, and no `⚠️ **Asset directories**` section. A `❌ <label>: …`
line in place of a `✅` is a failure. Its **Log**, where it has notices, is one entry, in several
messages where it is long, opening with you and the
preview's command, named by its name alone (``<you> | `/images test <kind>` |``), then a block for
each picture that has notices, each headed by the picture's label:

```
<you> | `/images test <kind>` | Image render notices — <label> — <division>, round <R>:
Artwork not supplied by the league ×<n>
- <detail> (×<n>)
Image render notices — <label of the next picture> — <division>, round <R>:
…
```

36. **Do:** `/images test calendar division:Division 2`

    **Expect:** title `Calendar`, one picture, `✅ Calendar`: Division 2's three rounds on their
    dates. **Log:** the notice block, headed `Image render notices — Calendar — Division 2:`.

37. **Do:** `/images test lineup division:Division 2`

    **Expect:** title `Lineup`, one picture, `✅ Lineup`: eleven team blocks and a reserve block;
    `Bravo Motorsport` with both seats blank, `Charlie GP` with `Aaron Abbott` and a blank seat,
    every other racing team with both its drivers (`Hotel Racing` with `Jonas Janssen` and
    `Kai Kimura`), and `Rory Reid` and `Stefan Sommer` in the reserve block: the division as
    step 33 posted it. **Log:** headed `Image render notices — Lineup — Division 2:`.

38. **Do:** `/images test results division:Division 2 round:2`

    **Expect:** title `Results`, four pictures, in this order: `✅ Results — Sprint Qualifying`,
    `✅ Results — Sprint Race`, `✅ Results — Feature Qualifying`, `✅ Results — Feature Race`. Each
    draws Division 2's own drivers by name, reserves left out, in an invented finishing order.
    **Log:** one block per picture, headed `Image render notices — Results — Sprint Qualifying —
    Division 2, round 2:`, then the same for `Sprint Race`, `Feature Qualifying` and `Feature Race`.

39. **Do:** `/images test standings division:Division 2 round:2`

    **Expect:** title `Standings`, two pictures, `✅ Standings — drivers` and
    `✅ Standings — constructors`, each with the season's three rounds as a grid and an invented
    classification up to round 2. The drivers list Division 2's 19 racing drivers and one
    reserve driver, `Rory Reid`, the first of the reserve block, who stood in in round 2: his
    row holds results in round 2 alone, its round 1 and round 3 cells empty. One racing
    driver is drawn holding no seat, `Unseated` beside the team folder's fallback badge,
    which raises no notice. The constructors list all eleven racing teams,
    `Bravo Motorsport` among them, and one car of `Juliett GP` shows in round 2 the same
    results as `Rory Reid`'s row. **Log:** one block per picture, headed
    `Image render notices — Standings — drivers — Division 2, round 2:` and
    `Image render notices — Standings — constructors — Division 2, round 2:`.

40. **Do:** `/images test attendance division:Division 2 round:2`

    **Expect:** title `Attendance sheet`, one picture, `✅ Attendance sheet`: 20 drivers,
    Division 2's 19 racing drivers and `Rory Reid`, the first of its two reserves, drawn from
    round 2, the round he was distributed into, his round 1 cell empty; `Stefan Sommer`, never
    distributed, is not drawn. Rounds 1 and 2 are filled with points the default penalties
    give, round 3 empty. The driver marked sacked is drawn holding no seat, `Unseated` beside the team
    folder's fallback badge, which raises no notice. **Log:** headed
    `Image render notices — Attendance sheet — Division 2, round 2:`.

41. **Do:** `/images test rsvp division:Division 2 round:2`

    **Expect:** title `Check-in call`, one picture, `✅ Check-in call`, naming Circuit de
    Spa-Francorchamps and the round's date. **Log:** headed
    `Image render notices — Check-in call — Division 2, round 2:`.

42. **Do:** `/images test verdict division:Division 2 round:2`

    **Expect:** title `Verdict`, five pictures, one per sanction, in this order:
    `✅ Verdict 1 — 5 seconds added`, `✅ Verdict 2 — 10 seconds added`,
    `✅ Verdict 3 — 3 seconds removed`, `✅ Verdict 4 — Disqualified`,
    `✅ Verdict 5 — No further action`, each for the same driver of
    Division 2. Verdicts 3 and 4 carry a text far too long for the picture, the third as its
    justification and the fourth as its description. It is drawn very small, and each of the two
    reports it beneath its artwork notices, in the reply and in the log:
    ```
    Text set smaller
    - `<justification, or description>` — set to 4px to hold its value, below the 8.5px floor of the 17px it declares.
    ```
    No other verdict brings that notice.
    **Log:** one block per picture, headed `Image render notices — Verdict 1 — 5 seconds added —
    Division 2, round 2:` and so on for verdicts 2 to 5.

43. **Do:** `/images test verdict-banner division:Division 2 round:2`

    **Expect:** title `Verdict banner`, one picture, `✅ Verdict banner`: Season 1, Division 2,
    Round 2 and its grand prix. **Log:** headed
    `Image render notices — Verdict banner — Division 2, round 2:`, where it has notices.

44. **Do**, in turn: `/images test weather-p1 division:Division 2 round:2`, then
    `/images test weather-p2 division:Division 2 round:2`, then
    `/images test weather-p3 division:Division 2 round:2`.

    **Expect**, for each: titles `Weather — phase 1`, `Weather — phase 2`, `Weather — phase 3`,
    one picture each (`✅ Weather — phase <P>`); phases 2 and 3 drawn on the sprint templates, with
    the four sessions. **Log:** headed `Image render notices — Weather — phase <P> — Division 2, round 2:`.

45. **Do:** `/images test weather-mystery division:Division 1 round:3`

    **Expect:** title `Mystery notice`, one picture, `✅ Mystery notice`, naming no circuit.
    It draws nothing a league supplies, so it brings no notices. **Log:** nothing.

46. **A refusal.** **Do:** `/images test weather-mystery division:Division 2 round:2`

    **Expect:**
    - **Reply:** ``⛔ Round 2 of `Division 2` is not a mystery round, so there is no mystery notice to draw.``
    - **Log:** nothing: a preview's refusal is answered and not recorded.
