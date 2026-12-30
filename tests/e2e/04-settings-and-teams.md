# 04 — The bot's settings and the teams

Restores the base and works what is the bot's own rather than a season's: the hub, the manager and
league admin roles, the interaction and log channels, the `!sync` command, the time zone and the
date and clock formats the pictures are drawn in; then the team list, a team's role and
`/team lineup`; and, once the season is cancelled, the signup module's configuration with the
league's base and driver roles. Read [the README](README.md) first for the step format and how to
report a failure, and run [`00-base.md`](00-base.md) first: this spec reuses its **Fixture**
throughout, every name, value and driver, and its conventions.

Its script, `tools/e2e/specs/spec_04_settings_and_teams.py`, runs these steps by itself, by the same numbers: change the two
together.

**Why it ends the season.** The signup module's settings, the league's base and driver roles and
the team list are fixed from the moment a season's configuration is confirmed until that season
ends, the time slots from when its signups first open. To show them
changing, the spec cancels Season #1 (Part I) and sets up a Season #2, left in configuration with test mode on. `/season cancel` keeps the saved backup; completing the season, or
switching test mode off with `/test-mode toggle`, would delete it, and neither is done here.

**There is no `/bot sync`.** The command that pushes the slash commands to Discord is the prefix
command `!sync`, for the bot application's owner alone (Part F).

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Reply:** is the outcome of the change; `<you>` in a log line is your display name and
mention.

**A refusal** answers you alone and writes one line to the log channel:

```
⛔ <what> refused for <you> — <the refusal's first line, without its mark>
```

`<what>` is the command in backticks or, for a form, its title in curly quotes. A step writes the
reply as **Reply:** and the line as **Log:**. **A view writes no line**, not even when it refuses.

**The four `/bot` settings that repair the bot** — `log-channel`, `interaction-channel`,
`manager-role` and `admin-role`, as `/bot init` — run from any channel, and accept Discord's
Administrator permission as well as the league admin role (`channel_guard.bot_setup_only`).

**Pictures.** Every image output is on (`00-base.md` step 13), so a calendar is a picture, posted
with no message text (`calendar_post_service.post_division_calendar`). A picture drawn with
packaged fallbacks writes its **image notices** to the log channel and a command's reply ends with a
`⚠️ **Image notices**` section; a step writes "any notices section" for them and does not quote
them. `/team lineup` is the exception: it writes its pictures' notices to the log channel and does
not list them in its reply.

---

## Part A — Preparing the server and restoring the base

1. **Prepare the server by hand.** In Discord, outside the bot:
   - create, where not already there, five text channels: `#bot-commands-2` and `#bot-log-2`, a spare interaction channel and
     a spare log channel; `#hub` and `#hub-2`, two channels for the hub; and `#bot-locked`, a
     channel the bot cannot fully use. Changing the interaction or the log channel needs a second
     channel ready before the command is run, as the bot refuses one it cannot use;
   - give the bot, in `#bot-commands-2` and `#bot-log-2`, View Channel, Send Messages, Embed Links,
     Attach Files, Read Message History and Manage Messages, as `00-base.md` step 1 does for every
     Fixture channel;
   - give the bot, in `#hub` and `#hub-2`, View Channel, Send Messages and Embed Links, and make
     sure its own role holds **Manage Channels**, **Manage Roles**, View Channel, Send Messages,
     Embed Links, Attach Files and Read Message History on the server itself, not
     only on the channels or their category: setting the hub or the signup channel replaces the
     channel's own permissions, the bot's included (`hub_service.apply_hub_permissions`), so a permission held
     only there is gone after the first change;
   - in `#bot-locked`, allow the bot View Channel, and **deny** it Send Messages and Attach Files;
   - create, where not already there, a role `@Stand-in`, below the bot's own role, held by nobody. It stands in for each of
     the league's roles in turn;
   - create, where not already there, a role `@Lima Racing`, below the bot's own role and held by
     nobody: the free role a team is given in Parts H and I.

   The bot's role must not hold Discord's Administrator permission: with it nothing is ever missing
   in `#bot-locked`, and the refusal of step 4 does not come.

   **Expect:** nothing from the bot.

2. **Restore the base**, as [the README](README.md) sets out under "Restoring the base", and
   reload Discord.

---

## Part B — The tracks

3. **Do:** `/track list`

   **Expect:**
   - **Reply:** headed `**Tracks (28)**`, then a code block of 28 lines in id order, each
     `<id, two digits> | <circuit> | <grand prix>`, from `01 | Albert Park Circuit | Australian Grand Prix`
     to `28 | Circuit Paul Ricard | French Grand Prix`. Among them the base's tracks:
     `12 | Silverstone Circuit | British Grand Prix`, `13 | Circuit de Spa-Francorchamps | Belgian Grand Prix`,
     `14 | Hungaroring | Hungarian Grand Prix`, `15 | Circuit Zandvoort | Dutch Grand Prix` and
     `16 | Autodromo Nazionale Monza | Italian Grand Prix`.
   - **Log:** nothing.

---

## Part C — The hub

The base sets no hub. `/bot hub-channel` is a league manager's command, given in the interaction
channel; it overtakes a stopped job on the league's lane, as every channel setting does.

4. **A channel the bot cannot use.** **Do:** `/bot hub-channel channel:#bot-locked`

   **Expect:**
   - **Reply:** `❌ The bot is missing permissions it needs in <#<bot-locked id>> as the hub channel: Send Messages, Embed Links. Give the bot them there, or pick another channel. Nothing was changed.`
     Embed Links is named because Discord withholds it wherever Send Messages is denied
     (discord.py's implicit permissions); Attach Files is not named because the hub does not ask
     for it (`HUB_NEEDS`); Manage Channel and Manage Permissions are held on the server (step 1).
   - **Log:** ``⛔ `/bot hub-channel` refused for <you> — The bot is missing permissions it needs in <#<bot-locked id>> as the hub channel: Send Messages, Embed Links. Give the bot them there, or pick another channel. Nothing was changed.``

5. **Do:** `/bot hub-channel channel:#hub`

   **Expect:**
   - **Reply:** `✅ **Hub channel** set to <#<hub id>>. Its panel follows on the change queue.`
   - **Log:**
     ```
     <you> | /bot hub-channel | Success
       channel: <#<hub id>> (was not set)
     ```
   - **Posts** (`#hub`), a moment later, as the queue reaches the panel's refresh:
     ```
     🏁 **League hub**
     Press an option below.
     ```
     with one button, **About** (core's only option; no module offers one yet).
     **Log:** nothing more for the panel: its refresh, a change the bot asks for itself, writes
     no line (`hub_refresh_change`).
   - **Permissions** on `#hub`, replaced whole (`hub_service.apply_hub_permissions`): `@everyone`
     may not view it, the base role being set; `@Members`, `@League Manager` and `@League Admin`
     may view it and may not send; the bot may view, send and embed links. Nobody but the bot can
     post there.

6. **Do:** in `#hub`, press **About**.

   **Expect:**
   - **Reply**, seen by you alone:
     ```
     **F1 League Racing Bot**
     Version: <the version the bot started on, e.g. v0.5.0, or unknown>
     Dated: <t:<unix time the version was made>:F>
     Source: <https://github.com/asergio-marques/f1_league_racing_bot>
     ```
     The `Dated:` line is left out where the date could not be told (`about_service.about_text`).
   - **Log:** nothing: a press changes nothing.

7. **Moving the hub.** **Do:** `/bot hub-channel channel:#hub-2`

   **Expect:**
   - **Reply:** `✅ **Hub channel** set to <#<hub-2 id>>. Its panel follows on the change queue.`
   - **Log:**
     ```
     <you> | /bot hub-channel | Success
       channel: <#<hub-2 id>> (was <#<hub id>>)
     ```
   - **Permissions:** `#hub` has every permission overwrite cleared, the bot's own included
     (`bot_settings._restyle_hub`), so it is open to whoever the server or its category lets see
     it; `#hub-2` takes the permissions step 5 gave `#hub`.
   - **Posts:** the panel of step 5 in `#hub-2`; then the panel in `#hub` is deleted. The new
     panel goes up first, and the old comes down after it (`hub_refresh_change`, `DELETE_OLD`).
     **Log:** nothing more for the panel: neither its refresh nor the deletion of the old one
     writes a line (`hub_refresh_change`, `standing_posts.delete_replaced_step`).

**The hub stays set until the next restore.** No command unsets it. Delete the panel in `#hub-2` by
hand once the spec is done; until then each role change below sets the hub's permissions again.

---

## Part D — The manager role and the league admin role

Each is one of the four settings that repair the bot: run from any channel, and open to Discord's
Administrator permission, which the tester holds as owner or administrator. A setting given the
role it already holds is answered "Nothing changed"; a role changed sets the hub's
permissions again (`bot_settings.REAPPLY_HUB`), silently where Discord takes them.

### The manager role

8. **Do:** `/bot manager-role role:@Stand-in`

   **Expect:**
   - **Reply:** `✅ **Manager role** set to <@&<Stand-in role id>>.`
   - **Log:**
     ```
     <you> | /bot manager-role | Success
       manager role: <@&<Stand-in role id>> (was <@&<League Manager role id>>)
     ```
   - **Permissions** on `#hub-2`: `@Stand-in` may now view it and not send; `@League Manager` has
     no overwrite there any more. `@Members` and `@League Admin` are as before.

9. **Its effect.** In Discord, take `@League Admin` off yourself, holding none of `@League Admin`,
   `@League Manager` and `@Stand-in`. **Do:** `/team list`

   **Expect:**
   - **Reply:** `⛔ You don't have permission to use this command. You need **Stand-in**, or **League Admin**.`
     The refusal names the role now set, not `League Manager`.
   - **Log:** nothing: it is a view.

10. In Discord, give yourself `@Stand-in`, still without `@League Admin`. **Do:** `/team list`

    **Expect:** as `00-base.md` step 16. No log line. `@Stand-in` is now the league manager tier.

    Then put it back: take `@Stand-in` off yourself, give yourself `@League Admin` again, and run
    `/bot manager-role role:@League Manager`.

### The league admin role

11. **Do:** `/bot admin-role role:@Stand-in`

    **Expect:**
    - **Reply:** `✅ **League admin role** set to <@&<Stand-in role id>>.`
    - **Log:**
      ```
      <you> | /bot admin-role | Success
        league admin role: <@&<Stand-in role id>> (was <@&<League Admin role id>>)
      ```
    - **Permissions** on `#hub-2`: `@Stand-in` may view and not send; `@League Admin` has no
      overwrite there any more.

12. **Its effect.** You hold `@League Admin`, which is no longer the tier. **Do:**
    `/bot pack`, then `/team list`.

    **Expect:**
    - **Reply**, for the first: `⛔ This command is a league admin's. You need **Stand-in**.`
      Nothing is packed: the tier is judged before anything else.
    - **Log**, for the first: ``⛔ `/bot pack` refused for <you> — This command is a league admin's. You need **Stand-in**.``
    - **Reply**, for the second: `⛔ You don't have permission to use this command. You need **League Manager**, or **Stand-in**.`
    - **Log**, for the second: nothing; it is a view.

13. **Putting it back.** You hold neither tier, but Discord's Administrator permission still
    reaches the four repair settings. **Do:** `/bot admin-role role:@League Admin`

    **Expect:**
    - **Reply:** `✅ **League admin role** set to <@&<League Admin role id>>.`
    - **Permissions** on `#hub-2`: as step 7 left them.

---

## Part E — The log channel and the interaction channel

Both need the spare channels of step 1.

### The log channel

14. **Do:** `/bot log-channel channel:#bot-log-2`

    **Expect:**
    - **Reply:** `✅ **Log channel** set to <#<bot-log-2 id>>.`
    - **Log**, in **`#bot-log-2`**, not `#bot-log`: a line is delivered once its save is made, to
      the log channel as it is then (`OutputRouter.deliver_queued`):
      ```
      <you> | /bot log-channel | Success
        log channel: <#<bot-log-2 id>> (was <#<bot-log id>>)
      ```

    Then put it back: `/bot log-channel channel:#bot-log`. The line is in `#bot-log`, and nothing
    more in `#bot-log-2`.

### The interaction channel

15. **Do:** `/bot interaction-channel channel:#bot-commands-2`

    **Expect:**
    - **Reply:** `✅ **Interaction channel** set to <#<bot-commands-2 id>>.`
    - **Log:**
      ```
      <you> | /bot interaction-channel | Success
        interaction channel: <#<bot-commands-2 id>> (was <#<bot-commands id>>)
      ```

16. **Its effect.** **Do**, still in `#bot-commands`: `/team list`, then `/bot pack`.

    **Expect:**
    - **Reply**, for each: `⛔ This command can only be used in the configured interaction channel.`
    - **Log:** nothing for the list, a view; for the pack,
      ``⛔ `/bot pack` refused for <you> — This command can only be used in the configured interaction channel.``

    Then, in `#bot-commands-2`, put it back: `/bot interaction-channel channel:#bot-commands`, which
    that channel answers.

---

## Part F — `!sync`

`!sync` is a prefix command, not a slash command: typed as a message, hidden from the slash menu,
and for the owner of the bot's Discord application alone (`commands.is_owner`, in
`leaguebot.__main__`), whatever their roles on the server. It is not held to the interaction
channel. One that succeeds is not recorded in the log channel; one that Discord refuses is, or in
the bot host's log alone while the bot serves no server, and the answer says which.

17. **Needs the application's owner; skip it where you are not.** **Do**, in `#bot-commands`, as
    the owner of the bot's application in the Discord Developer Portal (or a member of the team
    that owns it), send the message `!sync`.

    **Expect:**
    - Your `!sync` message is deleted.
    - **Posts** (`#bot-commands`, public), deleted by itself after 15 seconds:
      ```
      ✅ Cleared guild overrides and synced <n: the number of top-level slash commands> global command(s).

      🔄 Reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which have just changed. Reloading clears every reply only you can see, this one included.
      ```
      `<n>` is the number the host's log gave at start-up (`Synced <n> slash command(s)`).
      **Reload Discord now**, once you have read it: a client loaded before the sync may answer
      a command `Unknown Integration`.
    - **Log:** nothing.
    - Every slash command is still offered in the menu, none of them twice.

---

## Part G — The time zone, the clock and the date

The three are the image module's (`/images config`), and are what every picture writes a moment
in: the calendar, the check-in call and the forecasts. A picture cannot carry a Discord timestamp,
so it carries one zone for every reader and names it after the time
(`date_formatting.format_date_and_time`). A change of any of the three that alters the value posts
the calendar of every division still racing again at once, as a picture, the old one deleted after
it; a value already held posts nothing. The calendar shows them without advancing the season, so it
is what shows each change here. They are not fixed by a running season.

**The calendars posted again** are a change of the bot's own, asked after the setting is saved, so
each restyle's reply says so beneath its own words, and each division's calendar job writes its
image notices line to the log channel where its picture is drawn with packaged fallbacks. Once the
calendars are up, the reply is edited to gain any notices section, one for the restyle, naming
each division's calendar.

The clock and the date formats are chosen from a list, so no bad value can be typed for them; the
time zone is free text, autocompleted, and checked.

18. **Do:** `/images config time-zone zone:Asia/Tokyo`

    **Expect:**
    - **Reply:**
      ```
      ✅ Time zone set to `Asia/Tokyo`.
      Times are shown in the offset that zone carries **on the date displayed**, so a season spanning a daylight-saving change stays correct.
      The calendars already up are being posted again.
      ```
      then, once the calendars are up, any notices section.
    - **Log:**
      ```
      <you> | /images config time-zone | Success
        Time zone: Asia/Tokyo (was UTC)
      ```
      and any image notices line for each calendar.
    - **Posts** (`#d1-calendar`, `#d2-calendar`): a new calendar, a picture with no text, then the
      division's calendar standing before it deleted.

19. **Do:** `/images config time-format clock:12-hour (2:30 PM)`

    **Expect:**
    - **Reply:**
      ```
      ✅ Clock format set to **12-hour (2:30 PM)**.
      The calendars already up are being posted again.
      ```
      then, once the calendars are up, any notices section.
    - **Log:**
      ```
      <you> | /images config time-format | Success
        Clock format: 12-hour (2:30 PM) (was 24-hour (14:30))
      ```
      and any image notices line for each calendar.
    - **Posts:** as step 18, step 18's calendars deleted.

20. **Do:** `/images config date-format style:2026-06-14`

    **Expect:**
    - **Reply:**
      ```
      ✅ Date format set to **2026-06-14**.
      The calendars already up are being posted again.
      ```
      then, once the calendars are up, any notices section.
    - **Log:**
      ```
      <you> | /images config date-format | Success
        Date format: 2026-06-14 (was Sun 14 Jun 2026)
      ```
      and any image notices line for each calendar.
    - **Posts:** as step 18, step 19's calendars deleted.

      Look at Division 1's as a PNG: each round is drawn in Tokyo time, nine hours ahead of UTC
      with no daylight saving, so every round falls on the next day. Its date sits top right, in
      the date format, and its time bottom right beside the flag, and both fit their boxes:
      round 1 Silverstone Circuit `2035-03-02` at `05:00 AM JST`, round 2 Hungaroring
      `2035-03-09` at `05:00 AM JST`, round 3 the mystery round `2035-03-16` at
      `05:00 AM JST`. The base drew `Thu 01 Mar 2035` and `20:00 UTC`.

---

## Part H — The teams while the season runs

The team list is fixed, but a team's role is not.

21. **Do:** `/team add`

    **Expect:**
    - **Reply:** ``⛔ The team list is fixed for Season 1 now that its configuration has been confirmed. `/team add` is available again once the season has ended, or while a new season is in configuration.``
      No form opens.
    - **Log:** ``⛔ `/team add` refused for <you> — The team list is fixed for Season 1 now that its configuration has been confirmed. `/team add` is available again once the season has ended, or while a new season is in configuration.``

22. **Do:** `/team modify team:ALP`

    **Expect:** the form **Modify a team** opens holding **one field only**, **Role**, filled
    with `@Alpha Racing`. The **Shorthand** and **Full name** fields are not offered: the team
    list is fixed.

    **Then do:** choose `@Lima Racing` in **Role**, typing its name to find it, and submit.

    **Expect:**
    - **Reply:**
      ```
      ✅ Team "Alpha Racing" updated.
        Role: Alpha Racing (<@&<Alpha Racing role id>>) → Lima Racing (<@&<Lima Racing role id>>)
      ```
      No line of drivers moved: a fake driver holds no roles and is left out of the move
      (`TeamRoleService.seated_user_ids_on`).
    - **Log:**
      ```
      <you> | /team modify | Success
        team: Alpha Racing
        shorthand: ALP
        role: Alpha Racing (<@&<Alpha Racing role id>>) → Lima Racing (<@&<Lima Racing role id>>)
        seated drivers moved: 0
      ```
      `team:` and `shorthand:` stand as they are: neither changed, so neither carries an arrow.
    - **Posts:** nothing. `#d1-lineup` and `#d2-lineup` keep their pictures: a lineup draws a
      team by its full name, never its role, and a change of role reposts no lineup.

23. **A role another team holds.** **Do:** `/team modify team:ALP`, choose `@Bravo Motorsport` in
    **Role**, and submit.

    **Expect:**
    - **Reply:** `⛔ <@&<Bravo Motorsport role id>> is already the role of "Bravo Motorsport". A role belongs to one team only. Nothing was written.`
    - **Log:** `⛔ the “Modify a team” form refused for <you> — <@&<Bravo Motorsport role id>> is already the role of "Bravo Motorsport". A role belongs to one team only. Nothing was written.`

24. **Do:** `/team modify team:ALP`. The form opens with **Role** filled with `@Lima Racing`, as
    step 22 left it. Choose `@Alpha Racing`, and submit.

    **Expect:**
    - **Reply:**
      ```
      ✅ Team "Alpha Racing" updated.
        Role: Lima Racing (<@&<Lima Racing role id>>) → Alpha Racing (<@&<Alpha Racing role id>>)
      ```
    - **Log:** as step 22, with `role: Lima Racing (<@&<Lima Racing role id>>) → Alpha Racing (<@&<Alpha Racing role id>>)`.
    - `@Lima Racing` is free again, for Part I.

### The lineups

25. **Do:** `/team lineup`

    **Expect:**
    - **Reply**, seen by you alone: two PNG pictures and no text, Division 1's lineup then
      Division 2's, each headed with its division's name and as `00-base.md` describes
      them at its approval: Division 2's `Bravo Motorsport` with both seats blank and `Charlie GP`
      with one. No second reply follows, and none headed `⚠️ **Image notices**`, even where a
      picture drew with notices.
    - **Posts:** nothing in `#d1-lineup` or `#d2-lineup`.
    - **Log:** nothing, it being a view, save each picture's image notices where it drew with any.

26. **A division by its tier, shown to the channel.** **Do:** `/team lineup division:2 public:True`

    **Expect:**
    - **Posts** (`#bot-commands`, public): Division 2's lineup, a picture with no text.
      No `⚠️ **Image notices**` reply follows, in the channel or to you alone, even where the
      picture drew with notices.
    - **Log:** nothing, save the picture's image notices where it drew with any.

---

## Part I — No season live: the team list, open

27. **Keep it, then not.** **Do:** `/season cancel`

    **Expect:**
    - **Panel**, to you alone: a question naming season 1 and what its cancellation does, ending
      `**This cannot be undone.**`, with the buttons `🗑️ Cancel the season` and `Keep it`; it lapses
      after two minutes. Nothing is changed yet, and nothing logged.

    **Then press** `Keep it`.

    **Expect:**
    - **The panel** closes, its buttons gone, reading `↩️ Kept. Nothing was done from this confirmation.`
    - **Log:** a line beginning ``↩️ `/season cancel` cancelled by <you>``.
    - Nothing cancelled: season 1 runs on as it did.

    Then run `/season cancel` again and press `🗑️ Cancel the season`. What a cancellation posts is
    `07-endings-and-a-new-league.md` step 2's to check.

28. **Do:** `/team add`, and in the form **Add a team** fill **Shorthand** `LMA`, **Full name**
    `Lima Racing`, **Role** `@Lima Racing`, and submit.

29. **Do:** `/team modify team:LMA`

    **Expect:** the form **Modify a team** opens with all three fields, filled: **Shorthand**
    `LMA`, **Full name** `Lima Racing`, **Role** `@Lima Racing`. The names are offered: the
    team list is open.

    **Then do:** set **Shorthand** to `LIM` and **Full name** to `Lima Motorsport`, leave
    **Role**, and submit.

    **Expect:**
    - **Reply:**
      ```
      ✅ Team "Lima Motorsport" updated.
        Full name: "Lima Racing" → "Lima Motorsport"
        Shorthand: `LMA` → `LIM`
        Its artwork is now looked for as `lim`, not `lma` — rename the file in the team image directory.
      ```
    - **Log:**
      ```
      <you> | /team modify | Success
        team: Lima Racing → Lima Motorsport
        shorthand: LMA → LIM
        seated drivers moved: 0
      ```
      No `role:` line: the role was not changed.

30. **Do:** `/team remove team:LIM`

    **Expect:**
    - **Reply:** `✅ Team "Lima Motorsport" removed from the server list.`
    - **Log:**
      ```
      <you> | /team remove | Success
        team: Lima Motorsport
        shorthand: LIM
      ```
    - `/team list` now shows the Fixture's eleven teams and `Reserve`, and no `Lima Motorsport`.

---

## Part J — Season #2 in configuration: the signup settings and the league's roles

31. **Do:** `/season setup game_edition:25`, then `/test-mode toggle`, which switches test mode **on**:
    never run it again in this spec. **Reload Discord** once you have read its reply: step 32 is
    the first to use `/signup`.

### The three toggles

32. **Do**, one after another: `/images config nationality-toggle enable:False`,
    `/signup time-type`, `/signup time-image`, then `/signup config view`.

    **Expect**, in turn:
    - **Reply:** `✅ The nationality switch is now **off**. The signup wizard asks no driver their nationality, and the graphics draw no driver's flag.`
      **Log:**
      ```
      <you> | /images config nationality-toggle | Success
        Nationality switch: off (was on)
      ```
    - **Reply:** `✅ Time type: **Short Qualification**.` **Log:**
      ```
      <you> | /signup time-type | Success
        time type: Short Qualification (was Time Trial)
      ```
    - **Reply:** `✅ Time image requirement: **OFF**.` **Log:**
      ```
      <you> | /signup time-image | Success
        time image requirement: off (was on)
      ```
    - **Reply**, to the view:
      ```
      **Signup module configuration**

      **Channel and roles**
        Channel: <#<signup id>>
        Base role: <@&<Members role id>>
        Driver role: <@&<Driver role id>>

      **Signups**
        Open: **No**

      **Questions**
        Nationality required: **OFF** — `/images config nationality-toggle`
        Time type: **Short Qualification**
        Time image required: **OFF**
      ```

### The time slots

The base's slot outlived Season #1: the cancellation keeps the signup module's settings.

33. **Do:** `/signup time-slot remove slot_id:1`, the base's Monday 20:00 slot, then
    `/signup time-slot add day:Wednesday time:8pm`

    **Expect:**
    - **The removal:**
      - **Reply:** `No availability slots configured.`
      - **Log:**
        ```
        <you> | /signup time-slot remove | Success
          slot: Monday 20:00 UTC (#1 in the list)
        ```
    - **The addition:**
      - **Reply:**
        ```
        **Availability Time Slots**
        #1 — Wednesday 20:00 UTC
        ```
        `8pm` is read as `20:00` (`time_parsing.parse_time_of_day`).
      - **Log:**
        ```
        <you> | /signup time-slot add | Success
          day: Wednesday
          time: 20:00
        ```

34. **Do:** `/signup time-slot add day:Monday time:19:30`

    **Expect:**
    - **Reply:**
      ```
      **Availability Time Slots**
      #1 — Monday 19:30 UTC
      #2 — Wednesday 20:00 UTC
      ```
      The list is chronological, Monday first, so the Wednesday slot is now `#2`: a slot's number
      is its place, recomputed on every read.
    - **Log:** as step 33, with `day: Monday` and `time: 19:30`.

### The signup channel

35. **Moving the channel while signups are closed.** **Do:** `/signup channel channel:#bot-commands-2`,
    the spare interaction channel, free again since step 16.

    **Expect:**
    - **Reply:** `✅ Signup channel set to <#<bot-commands-2 id>>.` and nothing beneath it.
    - **Posts:** `🔒 Signups are now closed.` in `#bot-commands-2`; then the notice the base's close left in
      `#signup` is deleted. The signup channel always shows the one or the other.
    - **Permissions:** `#bot-commands-2` is seen by `@Members`, who may not send there; `#signup` has every
      overwrite cleared.
    - **Log:**
      ```
      <you> | /signup channel | Success
        channel: #bot-commands-2 (was <#<signup id>>)
      ```

    Then put it back: `/signup channel channel:#signup`. The notice moves back with it.
    Once the spec is done, delete it from `#signup` by hand: the restored base does not know this
    copy of it, and would leave it standing.

### The driver role

36. **Do:** `/bot driver-role role:@Stand-in`

    **Expect:**
    - **Reply:** `✅ **Driver role** set to <@&<Stand-in role id>>.`
    - **Log:**
      ```
      <you> | /bot driver-role | Success
        role: Stand-in (<@&<Stand-in role id>>) (was <@&<Driver role id>>)
      ```
    - No channel's permissions change: the driver role is given to people, not applied to places.
      `/signup config view` now shows `Driver role: <@&<Stand-in role id>>`.

### The base role

37. **Do:** `/bot base-role role:@Stand-in`

    **Expect:**
    - **Reply:** `✅ **Base role** set to <@&<Stand-in role id>>.`
    - **Log:**
      ```
      <you> | /bot base-role | Success
        role: Stand-in (<@&<Stand-in role id>>) (was <@&<Members role id>>)
      ```
    - **Permissions:** on `#signup`, `@Stand-in` may now view and not send, and `@Members` has lost
      its overwrite, the signup module being on (`bot_settings.BASE_ROLE_CHANGED`); on `#hub-2`,
      likewise, `@Stand-in` in `@Members`'s place (`REAPPLY_HUB`).

    Then put it back: `/bot base-role role:@Members`. Restoring the base brings back the bot's
    settings, not Discord's permissions, so `@Members` would still not see `#signup` in the
    specs run after this one.

---

Season #2 is left in configuration, test mode on, and the base's backup still saved and locked.
