# 00 — The base

Builds a test league from no database file: every module on, eleven racing teams and the
Reserve team, a two-division test season of three rounds each with forty-five fake drivers
signed up through its signup window and seated, approved and ready to run. Saves that
state as a locked backup, which every later spec restores, and ends by previewing every
picture kind once, as a league setting up its first season would. Read
[the README](README.md) first for the step format and how to report a failure.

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
| 1 | `<YEAR+1>-03-01` 20:00 — Normal — Silverstone Circuit (12) | `<YEAR+1>-03-01` 21:00 — Normal — Autodromo Nazionale Monza (16) |
| 2 | `<YEAR+1>-03-08` 20:00 — Sprint — Hungaroring (14) | `<YEAR+1>-03-08` 21:00 — Sprint — Circuit de Spa-Francorchamps (13) |
| 3 | `<YEAR+1>-03-15` 20:00 — Mystery | `<YEAR+1>-03-15` 21:00 — Normal — Circuit Zandvoort (15) |

**Drivers.** Fake drivers, IDs 9000000000000000001 to 9000000000000000045, created, signed up
and approved with the nationality below by `/test-mode roster sign-up-bulk` (step 24) while
signups are open, then all seated in the team and division below by one `/driver assign-bulk` (step 32)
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

**The acknowledgement.** Almost every command here is a change on the bot's change queue. It
first answers, seen by you alone:

> `⏳ <doing>. This message will be updated when it is done; if it takes longer, the log channel will say so. It begins with job #<n: a job number>.`

and that same message is then **updated** with the outcome. A step writes this as
**Ack:** with the `<doing>` part alone, then **Then:** with the outcome the message is updated to.

**The log line** of a setting reads `<you> | <command> | Success`, with its values on the lines
beneath, indented two spaces. `<you>` is your display name and mention (see the README).

Every command is run in `#bot-commands`, as you, unless the step says otherwise.

---

## Part A — The server, the modules and the teams

### Before the bot starts

1. **Prepare the server by hand.** In Discord, outside the bot:
   - create every role and channel in the Fixture; on a re-run, clear the Fixture's posting
     channels first, since a previous run's posts remain in them;
   - give yourself `@League Admin`;
   - in `@Members`' settings, switch on **Allow anyone to @mention this role**: steps 13 and 23
     refuse a base role the bot cannot ping (`signup/services/channel_uses.py`, `ping_needs`);
   - drag the bot's own role **above** every role in the Fixture;
   - give the bot, in every Fixture channel, View Channel, Send Messages, Embed Links, Attach
     Files, Read Message History and Manage Messages;
   - give the bot's own role, **on the server itself**, not only on a category or a channel,
     Manage Channels, Manage Roles (Manage Permissions) and Manage Messages: the bot replaces
     every permission overwrite of the channels it sets up, `#signup` and the hub, its own
     included (`signup/services/channel_setting.py`, `hub_service.apply_hub_permissions`), so a
     grant held only there is gone after step 13; and it creates each round's results and
     amendment channels in the category of `#bot-commands`, sets their permissions, and deletes
     them when done.

   On the bot host: Inkscape is installed and found (see `CLAUDE.md`, "Working conventions").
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

4. `/bot init` is refused to anyone who is neither the server owner nor holds Discord's
   Administrator permission: before it runs there is no league admin role to hold.

   **Do:** `/bot init manager_role:@League Manager league_admin_role:@League Admin interaction_channel:#bot-commands log_channel:#bot-log`

   **Expect:**
   - **Ack:** `Saving the bot configuration`
   - **Then:**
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
   - **Ack:** `Setting **Base role** to <@&<Members role id>>`
   - **Then:** `✅ **Base role** set to <@&<Members role id>>.`
   - **Log:**
     ```
     <you> | /bot base-role | Success
       role: Members (<@&<Members role id>>) (was not set)
     ```

6. **Do:** `/bot driver-role role:@Driver`

   **Expect:**
   - **Ack:** `Setting **Driver role** to <@&<Driver role id>>`
   - **Then:** `✅ **Driver role** set to <@&<Driver role id>>.`
   - **Log:**
     ```
     <you> | /bot driver-role | Success
       role: Driver (<@&<Driver role id>>) (was not set)
     ```

### The modules

7. **A refusal first.** **Do:** `/module enable module_name:attendance`

   **Expect:**
   - **Reply:** `❌ The Attendance module requires the Results & Standings module to be enabled first.`
   - **Log:** ``⛔ `/module enable` refused for <you> — The Attendance module requires the Results & Standings module to be enabled first.``

8. **Do:** `/module enable module_name:results`

   **Expect:**
   - **Ack:** `Turning Results & Standings on`
   - **Then:** `✅ Results & Standings module enabled.`
   - **Log:** `<you> | /module enable results | Success`

9. **Do:** `/module enable module_name:attendance`

   **Expect:**
   - **Ack:** `Turning the attendance module on`
   - **Then:** `✅ Attendance module enabled.`
   - **Log:** `<you> | /module enable attendance | Success`

10. **Do:** `/module enable module_name:weather`

    **Expect:**
    - **Ack:** `Turning the weather module on`
    - **Then:** `✅ Weather module enabled.`
    - **Log:** `<you> | /module enable weather | Success`

11. **Do:** `/module enable module_name:signup`

    **Expect:**
    - **Ack:** `Turning the signup module on`
    - **Then:**
      ```
      ✅ Signup module enabled.
      Next steps — configure with:
        • `/signup channel <channel>`
      ```
      (The base and driver roles are not listed: steps 5 and 6 set them.)
    - **Log:** `<you> | /module enable signup | Success`

12. **Do:** `/module enable module_name:images`

    **Expect:**
    - **Ack:** `Turning the image module on`
    - **Then:** ``✅ Image module enabled. All output aspects start disabled — use `/images config toggle`.``
      Nothing follows it: a further paragraph here means Inkscape was not found.
    - **Log:** `<you> | /module enable images | Success`

13. **Do:** `/signup channel channel:#signup`

    **Expect:**
    - **Ack:** `Setting the signup channel to <#<signup id>>`
    - **Then:** `✅ Signup channel set to <#<signup id>>.`
    - **Log:**
      ```
      <you> | /signup channel | Success
        channel: #signup (was not set)
      ```

### The image outputs

14. **Do**, once for each of the nine `aspect` choices, in this order: `Calendar`, `Lineup`,
    `Session results`, `Standings`, `Attendance sheet`, `Check-in call`, `Weather forecasts`,
    `Verdicts`, `Verdict banner` —
    `/images config toggle aspect:<choice>`

    **Expect**, for each, `<Label>` being the choice's name as listed:
    - **Ack:** `Switching **<Label>** image output on`
    - **Then:** `✅ **<Label>** image output **enabled**.`
    - **Log:**
      ```
      <you> | /images config toggle | Success
        <Label> image output: enabled (was disabled)
      ```

### The teams

15. **Do**, once for each of the eleven teams below, in this order: `/team add`, then fill the
    form **Add a team** with the row's **Shorthand**, **Full name** and **Role**, and submit.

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
    - **Ack:** `Adding **<full name>**`
    - **Then:** ``✅ Team "<full name>" added as `<shorthand>`, with role <@&<role id>>.``
    - **Log:**
      ```
      <you> | /team add | Success
        team: <full name>
        shorthand: <shorthand>
        role: <full name> (<@&<role id>>)
      ```

16. **Do:** `/team modify team:Reserve`. The autocomplete offers the Reserve team. The form,
    "Modify a team", holds the **Role** field alone, empty, with the description `Granted to every
    Reserve driver. Leave it empty to clear the role.`: no Shorthand or Full name. Choose
    `@Reserve`, and submit.

    **Expect:**
    - **Ack:** `Setting the Reserve team's role`
    - **Then:** `✅ Reserve team role: no role → Reserve (<@&<Reserve role id>>).`
    - **Log:**
      ```
      <you> | /team modify | Success
        role: no role → Reserve (<@&<Reserve role id>>)
      ```

17. **Do:** `/team list`

    **Expect:**
    - **Reply:** headed `**Server team list:**`, then one line per team in the form
      ``  <full name> — `<shorthand>` → <@&<role id>>``: the eleven teams of the Fixture, in shorthand order (`ALP` to `KLO`), then
      ``  Reserve — `Reserve` → <@&<Reserve role id>>`` last.
    - **Log:** nothing; it is a view.

---

## Part B — The season, test mode, its signups and its calendar

### Setting up the season

18. **Do:** `/season setup game_edition:25`

    **Expect:**
    - **Ack:** `Starting the season setup`
    - **Then:**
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

19. **Do:** `/test-mode toggle`

    **Expect:**
    - **Ack:** `Turning test mode on`
    - **Then:**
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
      the old ones, which Discord answers with `Unknown Integration`. Step 20 is the first to need it.

### The signup's availability slot

20. `/signup open` refuses a window with no availability slot, and once the configuration is
    confirmed (step 22) the signup module's settings are fixed for the season, so the slot is
    added now, while the season is in configuration.

    **Do:** `/signup time-slot add day:Monday time:20:00`

    **Expect:**
    - **Ack:** `Adding the time slot Monday 20:00`
    - **Then:**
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

21. **Do:** `/season config-review`

    **Expect:**
    - **Ack:** `Posting the review of /season config-review`
    - **Then:** the acknowledgement is updated to `✅ Configuration review posted.`
    - **Posts** (`#bot-commands`, public), one message per section; the parts that identify them:
      - the first, opening `**Configuration Review (Season #1 — F1 25)**`, then
        `  Test mode: ✅ On`, then under `**Modules**` the five lines in the order Weather, Signup,
        Results, Attendance, Images, each `✅ Enabled` and then its note on whether the choice can
        still change: Signup's `  Signup: ✅ Enabled — fixed for the season once the configuration
        is confirmed | Channel: <#<signup id>>`, and every other module's
        `  <Module>: ✅ Enabled — can be switched off later, but not back on once placements are
        confirmed`; then `**Roles**` with `  Base role: <@&<Members role id>>` and
        `  Driver role: <@&<Driver role id>>`; then `**Teams**`, one line per team of the form
        ``  <full name> — `<shorthand>` → <@&<role id>>``: the eleven teams of the Fixture, in shorthand
        order (`ALP` to `KLO`), then ``  Reserve — `Reserve` → <@&<Reserve role id>>``. No line reading
        `⚠️ **Reserve team has no role assigned**`.
      - one message per module's settings, and one headed `**Image output**`;
      - no message opening `⛔ **The configuration cannot be confirmed yet.**`;
      - last, the question, with a **✅ Confirm configuration** button:
        ```
        📋 **Do you confirm this season's configuration?**
        Reviewed by <@<your id>>. Confirmation is open to them or to a league admin for the next 5 minutes. Once confirmed, the team list, the game edition, test mode and the signup module are fixed for this season.
        ```
    - **Log:** `<you> | /season config-review | Review posted`

22. **Do:** within five minutes, press **✅ Confirm configuration** on the question.

    **Expect:**
    - **Ack:** `Confirming season 1's configuration`
    - **Then:** ``✅ Season #1's configuration is confirmed. The season now waits for its signup window — open it with `/signup open`.``
    - **Posts:** every message step 21 posted in `#bot-commands` is deleted.
    - **Log:**
      ```
      <you> | /season config-review | Confirmed
        season: Season #1
        stage: WAITING
      ```

### The signup window

23. **Do:** `/signup open`

    **Expect:**
    - **Ack:** `Opening signups`
    - **Then:** `✅ Signups opened. Button posted in <#<signup id>>.`
    - **Posts** (`#signup`): one plain message, no embed, with a **Sign Up** button beneath it,
      pinging `@Members`, its text:
      ```
      **🏁 Driver Signups Are Open!**

      **Available time slots:**
      • Monday 20:00 UTC

      **Tracks:**
      No tracks specified

      **Time type:** Time Trial
      **Time image proof:** Required
      **Nationality:** Required

      <@&<Members role id>> — click below to sign up!
      ```
      The season moves from waiting to signups; nothing posts that.
    - **Log:** `<you> | /signup open | Success`

24. **Do:** `/test-mode roster sign-up-bulk`. In the form **Sign up fake drivers**, paste the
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
    - **Ack:** `Signing up 45 fake drivers`
    - **Then:** ``✅ Signed up and approved **45** fake driver(s). Close signups with `/signup close`, then seat each with `/driver assign`.``
    - **Posts:** nothing.
    - **Log:**
      ```
      <you> | /test-mode roster sign-up-bulk | Success
        drivers signed up: 45
      ```

25. **Do:** `/test-mode roster list`

    **Expect:**
    - **Reply:** headed `**Fake Driver Roster**`, then a code block whose first two lines are the
      column heads `Name`, `Mention`, `State`, `Nationality`, `Seats` and a rule of 110 `-`, then
      one row per driver, the 45 of the Fixture in its order: each with its mention,
      `<@9000000000000000001>` to `<@9000000000000000045>`, the state `Unassigned`, its
      nationality as the Fixture gives it and the seats `none`. A long roster may come as several
      messages, each a complete table repeating the heading. It ends:
      ```
      Copy mention strings above when submitting results in the format:
      `Position, <@user_id>, <team shorthand>, ...`
      ```
    - **Log:** nothing; it is a view.

26. **Do:** `/signup close`

    **Expect:** no confirmation is asked: no driver is part-way through a signup, the fake drivers
    being Unassigned.
    - **Ack:** `Closing signups`
    - **Then:** `✅ Signups closed.`
    - **Posts** (`#signup`): the message step 23 posted, with its **Sign Up** button, is deleted,
      and `🔒 Signups are now closed.` is posted. The season moves from signups to placements;
      nothing posts that.
    - **Log:**
      ```
      <you> | /signup close | Success
        drivers returned to Not Signed Up: 0
      ```

### The divisions

27. **Do:** `/division add name:Division 1 role:@Division 1 tier:1`

    **Expect:**
    - **Ack:** `Adding division **Division 1** (Tier 1)`
    - **Then:**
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

28. **Do:** `/division add name:Division 2 role:@Division 2 tier:2`

    **Expect:**
    - **Ack:** `Adding division **Division 2** (Tier 2)`
    - **Then:**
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

29. **Do:** `/round add-xml`. In the form **Add rounds from XML**, paste the following into
    **XML payload**, with `<YEAR+1>` replaced by the year after the run (six places), and submit.

    ```xml
    <config>
      <division name="Division 1">
        <round>
          <datetime><YEAR+1>-03-01T20:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Normal</format>
          <track>12</track>
        </round>
        <round>
          <datetime><YEAR+1>-03-08T20:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Sprint</format>
          <track>14</track>
        </round>
        <round>
          <datetime><YEAR+1>-03-15T20:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Mystery</format>
        </round>
      </division>
      <division name="Division 2">
        <round>
          <datetime><YEAR+1>-03-01T21:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Normal</format>
          <track>16</track>
        </round>
        <round>
          <datetime><YEAR+1>-03-08T21:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Sprint</format>
          <track>13</track>
        </round>
        <round>
          <datetime><YEAR+1>-03-15T21:00</datetime>
          <timezone>Europe/London</timezone>
          <format>Normal</format>
          <track>15</track>
        </round>
      </division>
    </config>
    ```

    **Expect:**
    - **Ack:** `Adding 6 rounds to **Division 1** and **Division 2**`
    - **Then:**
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

30. **Do**, for **Division 1**, each command of the table below with `name:Division 1` and
    the `#d1-` channel it names.

    | Do | Ack | Then | Log, first line |
    |---|---|---|---|
    | `/division calendar-channel name:Division 1 channel:#d1-calendar` | `Setting the calendar channel for **Division 1** to <#<d1-calendar id>>` | `✅ Calendar channel for **Division 1** set to <#<d1-calendar id>>.` | `<you> \| /division calendar-channel \| Success` |
    | `/division lineup-channel name:Division 1 channel:#d1-lineup` | `Setting the lineup channel for **Division 1** to <#<d1-lineup id>>` | `✅ Lineup channel for **Division 1** set to <#<d1-lineup id>>.` | `<you> \| /division lineup-channel \| Success` |
    | `/weather channel name:Division 1 channel:#d1-weather` | `Setting the weather forecast channel for **Division 1** to <#<d1-weather id>>` | `✅ Weather forecast channel for **Division 1** set to <#<d1-weather id>>.` | `<you> \| /weather channel \| Success` |
    | `/results channel results name:Division 1 channel:#d1-results` | `Setting the results channel for **Division 1** to <#<d1-results id>>` | `✅ Results channel for **Division 1** set to <#<d1-results id>>.` | `<you> \| /results channel results \| Success` |
    | `/results channel standings name:Division 1 channel:#d1-standings` | `Setting the standings channel for **Division 1** to <#<d1-standings id>>` | `✅ Standings channel for **Division 1** set to <#<d1-standings id>>.` | `<you> \| /results channel standings \| Success` |
    | `/results channel verdicts name:Division 1 channel:#d1-verdicts` | `Setting the verdicts channel for **Division 1** to <#<d1-verdicts id>>` | `✅ Verdicts channel for **Division 1** set to <#<d1-verdicts id>>.` | `<you> \| /results channel verdicts \| Success` |
    | `/attendance channel rsvp name:Division 1 channel:#d1-rsvp` | `Setting the RSVP channel for **Division 1** to <#<d1-rsvp id>>` | `✅ RSVP channel for **Division 1** set to <#<d1-rsvp id>>.` | `<you> \| /attendance channel rsvp \| Success` |
    | `/attendance channel attendance name:Division 1 channel:#d1-attendance` | `Setting the attendance channel for **Division 1** to <#<d1-attendance id>>` | `✅ Attendance channel for **Division 1** set to <#<d1-attendance id>>.` | `<you> \| /attendance channel attendance \| Success` |

    **Expect**, for each row: the **Ack**, then the acknowledgement updated to **Then**, and a
    **Log** line of three lines, the first as the table gives it, then:
    ```
      division: Division 1
      channel: #<the channel's name, e.g. d1-calendar> (was not set)
    ```

31. **Do** step 30 again for **Division 2**: every command with `name:Division 2` and the
    matching `#d2-` channel.

    **Expect:** as step 30, with `Division 2` and the `#d2-` channels throughout.

---

## Part C — The seating, the approval and the backup

### Seating the drivers

32. Under test mode `/driver` is the test-mode group, and its `assign-bulk` takes every
    placement from one pasted list: a driver to a line, `<@id>, division, team`, the driver as a
    mention, the division by its name and the team by its shorthand. Every line is judged as a
    single `/driver assign` is, in the order of the list, and the 45 are placed together or not at
    all. (A single placement stays covered by `02-roster-changes.md` step 76.)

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
    - **Ack:** `Assigning **45** driver(s) from a pasted list`
    - **Then:** `✅ Assigned **45** driver(s).`
    - **Log:**
      ```
      <you> | /driver assign-bulk | Success
        placed: 45
      ```
      then one line for each driver, in the order of the list, of the form
      `<driver> (<@ID>) → <team's full name> in <division>`: the first
      `Adam Archer (<@9000000000000000001>) → Alpha Racing in Division 1`, the last
      `Stefan Sommer (<@9000000000000000045>) → Reserve in Division 2`. A long record may arrive as
      several messages.
    - No role is granted and no lineup is posted: the placement is unconfirmed until the season
      is approved.

33. **Do:** `/test-mode roster list division:Division 1`

    **Expect:**
    - **Reply:** headed `**Fake Driver Roster — Division 1**`, then a code block whose first
      two lines are the column heads `Name`, `Mention`, `State`, `Nationality`, `Seats` and a
      rule of 110 `-`, then one row per driver seated in the division: the 24 Division 1 drivers
      of the Fixture, each with its mention, `<@9000000000000000001>` to
      `<@9000000000000000024>`, the state `Assigned`, its nationality as the Fixture gives it,
      and its seat as `<shorthand> = <team's full name> (Division 1)`: two in each of the eleven
      racing teams, two `Reserve = Reserve (Division 1)`. A long roster may come as several
      messages, each a complete table repeating the heading. It ends:
      ```
      Copy mention strings above when submitting results in the format:
      `Position, <@user_id>, <team shorthand>, ...`
      ```
    - **Log:** nothing; it is a view.

34. **Do:** `/test-mode roster list division:Division 2`

    **Expect:** as step 33, headed `**Fake Driver Roster — Division 2**`, with the 21
    Division 2 drivers, `<@9000000000000000025>` to `<@9000000000000000045>`, each seat ending
    `(Division 2)`: none in `Bravo Motorsport`, one (Aaron Abbott) in `Charlie GP`, two in each
    other racing team and two in `Reserve`.

### Approving the season

35. **Do:** `/season placements-review`

    **Expect:**
    - **Ack:** `Posting the review of /season placements-review`
    - **Then:** the acknowledgement is updated to `✅ Placements review posted.` and, where any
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

36. **Do:** within five minutes, press **✅ Approve** on the question.

    **Expect:**
    - **Reply**, with three buttons, **💾 Save, then approve**, **Approve without saving** and
      **❌ Cancel**:
      ```
      💾 **Save the databases before approving?**
      Approving arms the schedule, grants the roles and posts the lineups, which is a laborious thing to build again. Nothing is saved yet.
      This review expires <timestamp: five minutes after the question was posted> whichever you choose, so answer before then.
      ```
    - Nothing posted, nothing in the log yet.

37. **Do:** press **Approve without saving**.

    **Expect:**
    - **The question** is replaced by `✅ Approving without saving.`, with no buttons left.
    - **Ack** (a new message beneath the question): `Approving season 1`
    - **Then:**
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
      - `#bot-commands`: every message of the review (step 35) is deleted. Then
        `🎨 Posting lineups, calendars and opening classifications — one moment.`, deleted once
        the posts are made.
      - `#d1-lineup`, `#d2-lineup`: the division's lineup, as a picture, as in step 35:
        Division 2's `Bravo Motorsport` with both seats blank and `Charlie GP` with one.
      - `#d1-calendar`, `#d2-calendar`: the division's calendar, as a picture.
      - `#d1-standings`, `#d2-standings`: the opening classification, as pictures, every driver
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
      > UNVERIFIED: the caption, if any, posted with each of these pictures, and how many
      > messages the opening classification takes (drivers and teams).
    - **Roles:** none granted. Fake drivers have no Discord account, and the approval grants
      roles to real drivers only.
    - **Log:**
      ```
      <you> | /season placements-review | Placements confirmed
        season: 1
      ```

### Saving the base

38. **Do:** `/test-mode backup save`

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

39. **Do:** `/test-mode backup lock`

    **Expect:**
    - **Reply:** ``🔒 Locked. `/test-mode backup save` will refuse to overwrite it until you run this again.``
    - **Log:**
      ```
      <you> | /test-mode backup lock | Success
        backup: locked
      ```
    - `backup.lock` now exists in the bot host folder.

40. **A refusal.** **Do:** `/test-mode backup save`

    **Expect:**
    - **Reply:** ``⛔ the saved backup is locked, so it will not be overwritten. Unlock it with `/test-mode backup lock` first.``
    - **Log:** ``⛔ `/test-mode backup save` refused for <you> — the saved backup is locked, so it will not be overwritten. Unlock it with `/test-mode backup lock` first.``

41. **Do:** `/test-mode backup status`

    **Expect:**
    - **Reply:**
      ```
      📦 **Saved backup**
        Taken: <timestamp: the moment of step 38, not step 40>
        Size: <size: as in step 38> KB
        Readable: yes
        Locked: locked by <your display name> at <the moment of step 39, ISO 8601>
      ```
    - **Log:** nothing; it is a view.

---

## Part D — The pictures

Every image output is on (step 14), so every timed posting of a season goes out as a picture.
This part says how a picture's image notices read and what each of the season's postings draws,
and then previews each kind on demand, once, as a league setting up its first season would. The
previews change nothing, the backup included, so they run here, after it, and steps 38 to 41,
which every later spec cites, keep their numbers. They may be run again at any point of a later
spec.

### Artwork and image notices

The base ships no league artwork: `resources/league/` may hold none. Where it holds none, every
picture draws the **packaged fallbacks** — `resources/defaults/<class>/fallback.svg`
for a flag, a team badge, a track or a driver portrait — and the bot's own closed-set files for
the markers, weather icons and tyres. That is no fault, and nothing posts as text for it, but each
picture **reports** what it fell back on, as image notices:

- **A timed posting** (a forecast, a check-in call, a results table, a standings picture, an
  attendance sheet, a verdict, a banner, a final classification) writes its notices to `#bot-log`
  as one line of its job, opening as every line of the log does with whoever caused it (`the bot`
  where nobody did) and the change it ran for, in one message for the whole job:
  ```
  <you or the bot> | <the change> | Image render notices — <what was drawn>:
    Artwork not supplied by the league ×<n: how many>
      • no `flag` image is supplied for “<a nationality>”; the directory's fallback was drawn instead. (×<n>)
      • no `team` image is supplied for “<a team>”; the directory's fallback was drawn instead. (×<n>)
  ```
  Each kind of notice is headed in plain words and never by a code, and no line names a template
  by its key: `Font substituted`, `Text set smaller`, `Artwork not supplied by the league`,
  `Packaged artwork stretched`, `Field left empty`, `Crop point off the canvas` and `Tier colours
  not applied`. A notice met once names its field (``• `<field id>` — …``) and the heading carries
  no count; one met many times is counted (`(×<n>)`), and a heading over several carries their total
  (`×<n>`). A closed-set class drawn from the bot's own file sits under the same
  `Artwork not supplied by the league` heading and reads instead
  ``the configured `<class>` directory has no image for “<datum>”; the bot's own `<slug>.svg` was drawn instead.``
  A division logo's fallback is blank by design and raises no notice.
  > UNVERIFIED: which postings carry which change in the line's opening, each `<datum>` as drawn,
  > and any notice of another kind (`Font substituted`, `Text set smaller`), which depends on the
  > host's fonts. Record what appears.
- **A command that draws** (a review, the approval, the completion, a results approval or
  amendment, a results sync, a standings sync, an attendance sync, `/attendance post-check-in`, a
  mid-season attendance penalty change) ends its reply with `⚠️ **Image notices**`, each
  picture under its name with a *see them in the log* link and its notices beneath, as
  steps 35 and 37 say.
- **A preview** ends its reply with the same `⚠️ **Image notices**` section, each picture under its
  name and a link to the same block in `#bot-log`.

No picture should post as text in this spec. A line in `#bot-log` naming a picture which was not
drawn (for example `… | ⚠️ Weather image — …`) is a failure: report it.

### What each step drew

The postings below are a season's as [`01-full-season.md`](01-full-season.md) runs it: the steps
and the Part the table names are that spec's, the approval excepted. The subject is how a
picture's notices are headed in `#bot-log`.

| Step | Picture | Channel | Message text with it | Notices headed |
|---|---|---|---|---|
| Approval (`00-base.md` step 37) | Calendar, lineup, opening standings (drivers, constructors), opening attendance sheet | `#dN-calendar`, `#dN-lineup`, `#dN-standings`, `#dN-attendance` | as `00-base.md` step 37 | the approval's reply |
| Weather Phase 1, 2, 3 | The forecast, one per phase, the last superseding the one before; a Sprint round's on the sprint templates | `#dN-weather` | `<@&<Division N role id>>` alone | `round <R> in **Division N**, phase <P>` |
| Mystery notice | The mystery notice | `#d1-weather` | none | `round 3 in **Division 1**, the mystery round notice` |
| Check-in call | The check-in picture, with the call's embed and buttons | `#dN-rsvp` | `<@&<Division N role id>>` | `check-in call of round <R> in Season 1 **Division N**` |
| Results, each session | One per session: two for a Normal or Mystery round, four for a Sprint | `#dN-results` | none: the picture draws `Provisional Results`, `Post-Race Penalty Results` or `Final Results` | `Season 1 Division N round <R> — <session>` |
| Standings, after each round | Drivers, then constructors | `#dN-standings` | none: the picture draws the label | `Season 1 Division N round <R> — drivers standings` (and `— constructors standings`) |
| Attendance, at each report approval and at `/attendance sync` | The attendance sheet; posted twice where a threshold is crossed, the second marking the driver sanctioned | `#dN-attendance` | none | `Season 1 Division N — attendance after round <R>` |
| Verdicts, where a penalty or a correction is applied | A banner over the batch, then one verdict per penalty, no further action included | `#dN-verdicts` | the verdict: `<@<driver id>>` | `Season 1 · Division N · Round <R> · <session> · <driver>`; the banner `Season 1 · Division N · Round <R> · Verdict banner` |
| A threshold crossed (Division 1 Round 2, Division 2 Round 2) | The sanction's card, then the lineup again | `#dN-verdicts`, `#dN-lineup` | see `01-full-season.md` steps 78 and 98 | not settled from `src/`: record it |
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
      • <detail> (×<n>)
```

with `, round <R>` left out for the calendar and the lineup. No line saying the season's
placements are yet to be confirmed, none saying the division has no seated driver, none about
drivers recording no nationality, and no `⚠️ **Asset directories**` section. A `❌ <label>: …`
line in place of a `✅` is a failure. Its **Log**, where it has notices, is one message opening with you and the
preview's command, named by its name alone (``<you> | `/images test <kind>` |``), then a block for
each picture that has notices, each headed by the picture's label:

```
<you> | `/images test <kind>` | Image render notices — <label> — <division>, round <R>:
  Artwork not supplied by the league ×<n>
    • <detail> (×<n>)
Image render notices — <label of the next picture> — <division>, round <R>:
  …
```

42. **Do:** `/images test calendar division:Division 2`

    **Expect:** title `Calendar`, one picture, `✅ Calendar`: Division 2's three rounds on their
    dates. **Log:** the notice block, headed `Image render notices — Calendar — Division 2:`.

43. **Do:** `/images test lineup division:Division 2`

    **Expect:** title `Lineup`, one picture, `✅ Lineup`: eleven team blocks and a reserve block;
    `Bravo Motorsport` with both seats blank, `Charlie GP` with `Aaron Abbott` and a blank seat,
    every other racing team with both its drivers (`Hotel Racing` with `Jonas Janssen` and
    `Kai Kimura`), and `Rory Reid` and `Stefan Sommer` in the reserve block: the division as
    step 37 posted it. **Log:** headed `Image render notices — Lineup — Division 2:`.

44. **Do:** `/images test results division:Division 2 round:2`

    **Expect:** title `Results`, four pictures, in this order: `✅ Results — Sprint Qualifying`,
    `✅ Results — Sprint Race`, `✅ Results — Feature Qualifying`, `✅ Results — Feature Race`. Each
    draws Division 2's own drivers by name, reserves left out, in an invented finishing order.
    **Log:** one block per picture, headed `Image render notices — Results — Sprint Qualifying —
    Division 2, round 2:`, then the same for `Sprint Race`, `Feature Qualifying` and `Feature Race`.

45. **Do:** `/images test standings division:Division 2 round:2`

    **Expect:** title `Standings`, two pictures, `✅ Standings — drivers` and
    `✅ Standings — constructors`, each with the season's three rounds as a grid and an invented
    classification up to round 2. The drivers list Division 2's 19 racing drivers and one
    reserve driver, the first of the reserve block, who stood in for a race; one racing
    driver is drawn holding no seat, `Unseated` beside the team folder's fallback badge,
    which raises no notice. The constructors list all eleven racing teams,
    `Bravo Motorsport` among them. **Log:** one block per picture, headed
    `Image render notices — Standings — drivers — Division 2, round 2:` and
    `Image render notices — Standings — constructors — Division 2, round 2:`.

46. **Do:** `/images test attendance division:Division 2 round:2`

    **Expect:** title `Attendance sheet`, one picture, `✅ Attendance sheet`: 20 drivers,
    Division 2's 19 racing drivers and `Rory Reid`, the first of its two reserves, drawn from
    round 2, the round he was distributed into, his round 1 cell empty; `Stefan Sommer`, never
    distributed, is not drawn. Rounds 1 and 2 are filled with points the default penalties
    give, round 3 empty. The driver marked sacked is drawn holding no seat, `Unseated` beside the team
    folder's fallback badge, which raises no notice. **Log:** headed
    `Image render notices — Attendance sheet — Division 2, round 2:`.

47. **Do:** `/images test rsvp division:Division 2 round:2`

    **Expect:** title `Check-in call`, one picture, `✅ Check-in call`, naming Circuit de
    Spa-Francorchamps and the round's date. **Log:** headed
    `Image render notices — Check-in call — Division 2, round 2:`.

48. **Do:** `/images test verdict division:Division 2 round:2`

    **Expect:** title `Verdict`, five pictures, one per sanction, in this order:
    `✅ Verdict 1 — 5 seconds added`, `✅ Verdict 2 — 10 seconds added`,
    `✅ Verdict 3 — 3 seconds removed`, `✅ Verdict 4 — Disqualified`,
    `✅ Verdict 5 — No further action`, each for the same driver: Yuki Yamada of `Alpha Racing`,
    the division's first seat.
    **Log:** one block per picture, headed `Image render notices — Verdict 1 — 5 seconds added —
    Division 2, round 2:` and so on for verdicts 2 to 5.
    > UNVERIFIED: the driver, read from `src/` (`context.drivers[0]`, the teams in the order they
    > were made, the seats by number). Confirm it on the PNG.

49. **Do:** `/images test verdict-banner division:Division 2 round:2`

    **Expect:** title `Verdict banner`, one picture, `✅ Verdict banner`: Season 1, Division 2,
    Round 2 and its grand prix. **Log:** headed
    `Image render notices — Verdict banner — Division 2, round 2:`, where it has notices.

50. **Do**, in turn: `/images test weather-p1 division:Division 2 round:2`, then
    `/images test weather-p2 division:Division 2 round:2`, then
    `/images test weather-p3 division:Division 2 round:2`.

    **Expect**, for each: titles `Weather — phase 1`, `Weather — phase 2`, `Weather — phase 3`,
    one picture each (`✅ Weather — phase <P>`); phases 2 and 3 drawn on the sprint templates, with
    the four sessions. **Log:** headed `Image render notices — Weather — phase <P> — Division 2, round 2:`.

51. **Do:** `/images test weather-mystery division:Division 1 round:3`

    **Expect:** title `Mystery notice`, one picture, `✅ Mystery notice`, naming no circuit.
    **Log:** headed `Image render notices — Mystery notice — Division 1, round 3:`, where it has
    notices.

52. **A refusal.** **Do:** `/images test weather-mystery division:Division 2 round:2`

    **Expect:**
    - **Reply:** ``⛔ Round 2 of `Division 2` is not a mystery round, so there is no mystery notice to draw.``
    - **Log:** nothing: a preview's refusal is answered and not recorded.

53. **A refusal.** **Do:** `/images test weather-p1 division:Division 1 round:3`

    **Expect:**
    - **Reply:** ``⛔ Round 3 of `Division 1` is a mystery round, which carries no forecast. Use `/images test weather-mystery` for its notice.``
    - **Log:** nothing.

54. **A refusal.** **Do:** `/images test results division:Division 2 round:4`

    **Expect:**
    - **Reply:** ``⛔ `Division 2` has no round 4. It holds rounds: 1, 2, 3.``
    - **Log:** nothing.

Nothing posts in any league channel during these steps.

The base is built. Season #1 is ongoing in test mode, its signup window closed, nothing has been
advanced, and the locked backup holds this moment for every later spec to restore.
