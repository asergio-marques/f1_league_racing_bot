# 03 — Calendar changes mid-season

Restores the base and changes the calendar of the running Season #1: what a running season
refuses outright, `/round amend` of a round's date, track and format before and after its timed
work has begun, the division channels moved and the calendar reposted, `/round cancel`, and
last `/division cancel`. After each change, `/season status` and `/test-mode advance` show
what it did to the round's scheduled work. Read [the README](README.md) first for the step
format and how to report a failure, and run [`00-base.md`](00-base.md) first: this spec reuses
its **Fixture** throughout, every name, value and driver, and its conventions for the
acknowledgement and the log line.

**It leaves the season running**, so the base's backup survives it: restore the base again
before the next spec.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Ack:** is the `<doing>` part of the change queue's acknowledgement
(`⏳ <doing>. This message will be updated when it is done; …`), and **Then:** the outcome it is
updated to; `<you>` in a log line is your display name and mention.

**A refusal** answers you alone and writes one line to `#bot-log`:
``⛔ <what was refused> refused for <you> — <the reply's first line, without its mark>``. A step
writes **Reply:** and **Log:** for it. A refusal changes nothing, posts nothing and asks no job of
the queue.

**`/round amend` in a running season** answers with a confirmation, seen by you alone, offering
two buttons, **✏️ Amend round <n>** and **Keep it**, for two minutes. The amendment is acknowledged at once and
the amendment is carried out on the change queue; nothing is changed before it.

**A step of `/test-mode advance`** writes its line to `#bot-log` as `01-full-season.md` sets out,
and the step itself follows a moment later, as the change queue reaches it.

**Pictures.** Every image output is on (`00-base.md` step 14), so a calendar, a check-in call and
a forecast are pictures. A picture drawn with packaged fallbacks writes its **image notices** to
`#bot-log`, and a command's reply ends with a `⚠️ **Image notices**` section naming it; a step
below writes "any notice block" or "any notices section" for them and does not quote them. A
calendar picture is posted with no message text (`calendar_post_service.post_division_calendar`).

**The date of a round.** The confirmation of `/round amend` shows a moment in UTC as
`YYYY-MM-DD HH:MM:SS`; its log line and the round list show it as `YYYY-MM-DDTHH:MM:SS` and as a
Discord timestamp, `<t:<unix time>:F>`, which Discord shows in your own time zone.

---

## Part A — Restoring the base

1. **Do:** `/test-mode backup status`

   **Expect:**
   - **Reply:**
     ```
     📦 **Saved backup**
       Taken: <timestamp: the moment of 00-base.md step 38>
       Size: <size: as in 00-base.md step 38> KB
       Readable: yes
       Locked: locked by `<your display name>` at <the moment of 00-base.md step 39, ISO 8601>
     ```
     A `Readable:` other than `yes`, or the reply
     ``📭 There is no saved backup. Take one with `/test-mode backup save`.``, means the base must
     be built again: run `00-base.md`. (`01-full-season.md` deletes the backup as it completes
     the season.)
   - **Log:** nothing; it is a view.

2. **Do:** `/test-mode backup restore`

   **Expect:**
   - **Reply**, with two buttons, **♻️ Restore** and **Keep it**:
     ```
     ⚠️ **Restore the backup taken <relative timestamp: when 00-base.md step 38 ran>?**
     Everything the bot holds now — seasons, rounds, drivers, results and every scheduled job — is replaced by what that backup holds. A copy of the current database is kept beside it first.
     **The bot must be restarted afterwards** to pick it up.
     ```
   - **Log:** nothing yet.

3. **Do:** within two minutes, press **♻️ Restore**.

   **Expect:**
   - **The question** is replaced by `♻️ Staging the restore…`, with no buttons left.
   - **Reply:**
     ```
     ✅ The backup is staged. **Restart the bot** and it will come back on the restored database — under a service it will restart itself; from a terminal, stop it and run it again. Once it is back, reload Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which the restart may change.
     Until it is restarted, the bot takes nothing: every command, button and form is refused, and no timed work runs.
     The database being replaced was copied to `bot.prerestore.db` first, so this can be walked back by hand if it was not what you wanted.
     ```
   - **Log:**
     ```
     <you> | /test-mode backup restore | Success
       restore: staged; the bot must be restarted to come back on it
     ```

4. **Restart the bot.** From a terminal, stop it and run `python -m leaguebot` again; under a
   service, restart the service (`systemctl restart <unit>`). Then **reload Discord** (Ctrl+R on desktop): the restart swaps `/driver` and `/signup` to suit the
   restored state, and a client loaded before it may still offer the other forms.

   **Expect:**
   - **Host log:** `Started on a restored database.`, before `Logged in as <bot user> (id=<bot id>)`.
   - `bot.staged.db` and `scheduler.staged.db` are gone; `bot.bkup.db`, `scheduler.bkup.db` and
     `backup.lock` are still there.
   - Nothing posted on Discord.

5. **Do:** `/season status`

   **Expect:**
   - **Reply**, as `01-full-season.md` step 5 gives it, written as it does (`<t:R>` the round's
     moment as a Discord timestamp, `<t:R−5d>` five days before it, and so on): both divisions,
     each with round 1 next, and three rounds each, every step ⏳ due. Division 1 reads:
     ```
     **Division 1** — ➡️ Next round: Round 1 · Silverstone Circuit · <t:R>

     **Round 1** · Silverstone Circuit · <t:R>
       🌦️ Forecasts — ⏳ Phase 1 due <t:R−5d> · ⏳ Phase 2 due <t:R−2d> · ⏳ Phase 3 due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
       📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
       🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>

     **Round 2** · Hungaroring · <t:R>
       (the same three lines, at Round 2's moments)

     **Round 3** · Mystery · <t:R>
       🌦️ Forecasts — ⏳ Mystery notice due <t:R−5d> · ⏳ Clean-up due <t:R+24h>
       📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
       🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>
     ```
     and Division 2 its three rounds, `Autodromo Nazionale Monza`,
     `Circuit de Spa-Francorchamps` and `Circuit Zandvoort`, on `<YEAR+1>-03-01`, `-03-08` and
     `-03-15`.
   - **Log:** nothing; it is a view.

---

## Part B — What a running season refuses

Once placements are confirmed the calendar, the divisions and the weather deadlines are fixed:
rounds may be amended or cancelled, and divisions cancelled, but nothing is added, deleted or
renamed. Each refusal below comes before any other check of the command, so the values given
are never judged.

### The calendar is fixed

6. **Do:** `/round add division_name:Division 1 format:NORMAL scheduled_at:<YEAR+1>-03-29T20:00:00 track:12`

   **Expect:**
   - **Reply:** ``❌ `/round add` can only be used while the season is in placements.``
   - **Log:** ``⛔ `/round add` refused for <you> — `/round add` can only be used while the season is in placements.``

7. **A paste the form cannot read is refused first, whatever the season.** **Do:**
   `/round add-bulk division_name:Division 1`. In the form **Add rounds in bulk**, paste into
   **datetime UTC, format, track — one per line**, and submit:

   ```
   <YEAR+1>-03-29T20:00, Rally, 12
   <YEAR+1>-04-05T20:00, Mystery, 12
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

8. **Do:** `/round add-bulk division_name:Division 1`, and paste:

   ```
   <YEAR+1>-03-29T20:00, Normal, 12
   ```

   **Expect:**
   - **Reply:** ``❌ `/round add-bulk` can only be used while the season is in placements.``
   - **Log:** ``⛔ the “Add rounds in bulk” form refused for <you> — `/round add-bulk` can only be used while the season is in placements.``

9. **Do:** `/round delete division_name:Division 1 round_number:3`

   **Expect:**
   - **Reply:** ``❌ `/round delete` can only be used while the season is in placements.``
   - **Log:** ``⛔ `/round delete` refused for <you> — `/round delete` can only be used while the season is in placements.``

### The divisions are fixed

10. **Do** each command of the table, in its order.

    | Do | Reply |
    |---|---|
    | `/division add name:Division 3 role:@Division 2 tier:3` | ``⛔ Divisions can only be added while the season is in placements — once its configuration is confirmed and its signup window has closed.`` |
    | `/division duplicate source_name:Division 2 new_name:Division 3 role:@Division 2 tier:3 day_offset:7` | ``❌ `/division duplicate` can only be used while the season is in placements.`` |
    | `/division rename current_name:Division 2 new_name:Division Two` | ``❌ `/division rename` can only be used while the season is in placements.`` |
    | `/division amend name:Division 2` | ``❌ Provide at least one of: `new_name`, `tier`, `role`.`` |
    | `/division amend name:Division 2 tier:3` | ``❌ `/division amend` is only permitted while the season is in placements.`` |
    | `/division delete name:Division 2` | ``❌ `/division delete` can only be used while the season is in placements.`` |

    **Expect**, for each row: the **Reply** the table gives, and a **Log** line
    ``⛔ `<the command, e.g. /division rename>` refused for <you> — <the reply without its ❌ or ⛔>``.
    The empty `/division amend` is refused for its missing fields before the season is looked at
    (`division_edit_changes._amend_check`).

### The weather deadlines are fixed

11. **Do** each command of the table, in its order: a new value, the value already held, and one
    out of range.

    | Do |
    |---|
    | `/weather config phase-1-deadline days:6` |
    | `/weather config phase-2-deadline days:2` |
    | `/weather config phase-3-deadline hours:0` |

    **Expect**, for each row, the same refusal: the confirmed season is judged before the value,
    so neither the unchanged value nor the zero is reached (`weather_settings.deadline_setting`).
    - **Reply:** `❌ The weather phase deadlines cannot be changed once a season's placements are confirmed.`
    - **Log:** ``⛔ `/weather config <the subcommand, e.g. phase-1-deadline>` refused for <you> — The weather phase deadlines cannot be changed once a season's placements are confirmed.``

12. **Do:** `/weather config view`

    **Expect:**
    - **Reply:**
      ```
      **Weather deadlines**
        - Phase 1 deadline: 5 day(s) before race
        - Phase 2 deadline: 2 day(s) before race
        - Phase 3 deadline: 2h before race
      ```
      the packaged defaults, which the base never changed and step 11 could not.
    - **Log:** nothing; it is a view.

### The wrong channel and the wrong role

13. **Do**, in `#d1-calendar` rather than `#bot-commands`:
    `/round amend division_name:Division 1 round_number:1 format:SPRINT`

    **Expect:**
    - **Reply:** `⛔ This command can only be used in the configured interaction channel.`
    - **Log:** ``⛔ `/round amend` refused for <you> — This command can only be used in the configured interaction channel.``
    - Nothing posted in `#d1-calendar`: the reply is seen by you alone.

14. **Take away your league admin role.** In Discord, outside the bot, remove `@League Admin` from
    yourself. You hold no `@League Manager` either (the Fixture gives you none), so you now hold
    neither tier; being the server owner, or holding Administrator, counts for neither.

    **Do:** `/round cancel division_name:Division 1 round_number:1`

    **Expect:**
    - **Reply:** `⛔ This command is a league admin's. You need **League Admin**.`
    - **Log:** ``⛔ `/round cancel` refused for <you> — This command is a league admin's. You need **League Admin**.``
    - Nothing cancelled.

15. **Do:** `/round amend division_name:Division 1 round_number:1 format:SPRINT`

    **Expect:**
    - **Reply:** `⛔ You don't have permission to use this command. You need **League Manager**, or **League Admin**.`
    - **Log:** ``⛔ `/round amend` refused for <you> — You don't have permission to use this command. You need **League Manager**, or **League Admin**.``

16. **Give the role back.** In Discord, give yourself `@League Admin` again.

    **Expect:** nothing from the bot. Every later step needs the role.

---

## Part C — Amending a round before its work begins

Nothing has run yet: no forecast is drawn and no check-in call posted, so an amendment costs no
round anything it has already been given. The refusals come first, then the confirmation's two
ways out, then the amendments: two go through, and one is refused for the moment it asks for.

### What the command refuses

17. **Do:** `/round amend division_name:Division 1 round_number:1`

    **Expect:**
    - **Reply:** ``❌ Provide at least one field to amend: `track`, `scheduled_at`, or `format`.``
    - **Log:** ``⛔ `/round amend` refused for <you> — Provide at least one field to amend: `track`, `scheduled_at`, or `format`.``

18. **Do** each command of the table, in its order. Each names something the bot does not hold,
    or a value it cannot read.

    | Do | Reply |
    |---|---|
    | `/round amend division_name:Division 9 round_number:1 format:SPRINT` | ``❌ Division `Division 9` not found.`` |
    | `/round amend division_name:Division 1 round_number:7 format:SPRINT` | ``❌ Round 7 not found in division `Division 1`.`` |
    | `/round amend division_name:Division 1 round_number:1 track:Nowhere Ring` | ``❌ Unknown track `Nowhere Ring`. Use autocomplete to pick a valid track.`` |
    | `/round amend division_name:Division 1 round_number:1 scheduled_at:next Sunday` | ``❌ Invalid datetime. Use `YYYY-MM-DDTHH:MM:SS`.`` |
    | `/round amend division_name:Division 1 round_number:1 format:RALLY` | ``❌ Invalid format `RALLY`. Use NORMAL, SPRINT, MYSTERY, or ENDURANCE.`` |

    Type `Nowhere Ring` rather than pick from the track list: the option takes free text. The
    fields are read track, then moment, then format, and the first that fails is the one named.

    **Expect**, for each row: the **Reply** the table gives, and a **Log** line
    ``⛔ `/round amend` refused for <you> — <the reply without its ❌>``.

19. **Into the past.** **Do:** `/round amend division_name:Division 1 round_number:1 scheduled_at:2020-03-01T20:00:00`

    **Expect:**
    - **Reply:**
      ```
      ⛔ **Round 1** in **Division 1** cannot be amended:
      - A round cannot be moved into the past. Its result submission would open late, at once, and not at the round's moment. Give it a moment still to come.
      - The check-in deadline for that moment has already passed, so the round would have no check-in at all. Move it further out, or shorten the deadline.

      **Nothing has been changed.**
      ```
      Core's rule first, then attendance's: every refusal is listed, not only the first
      (`amendment_rules_service.judge_amendment`).
    - **Log:**
      ```
      ⛔ `/round amend` of round 1 in Division 1 refused for <you> — A round cannot be moved into the past. Its result submission would open late, at once, and not at the round's moment. Give it a moment still to come.
      The check-in deadline for that moment has already passed, so the round would have no check-in at all. Move it further out, or shorten the deadline.
      ```

20. **Inside the check-in deadline.** The deadline is two hours before the race, so a race an
    hour from now has had its check-in close already. **Do:**
    `/round amend division_name:Division 1 round_number:1 scheduled_at:<now + 1 hour, in UTC, as YYYY-MM-DDTHH:MM:00>`

    **Expect:**
    - **Reply:**
      ```
      ⛔ **Round 1** in **Division 1** cannot be amended:
      - The check-in deadline for that moment has already passed, so the round would have no check-in at all. Move it further out, or shorten the deadline.

      **Nothing has been changed.**
      ```
    - **Log:** ``⛔ `/round amend` of round 1 in Division 1 refused for <you> — The check-in deadline for that moment has already passed, so the round would have no check-in at all. Move it further out, or shorten the deadline.``

    **Then do**, past the last notice but before the deadline. The last notice goes out 24 hours
    before the race, so a race three hours from now would have had it already:
    `/round amend division_name:Division 1 round_number:1 scheduled_at:<now + 3 hours, in UTC, as YYYY-MM-DDTHH:MM:00>`

    **Expect:**
    - **Reply:**
      ```
      ⛔ **Round 1** in **Division 1** cannot be amended:
      - The check-in last notice for that moment has already passed, so drivers would have no time left to answer the check-in. Move it further out, or shorten the last notice.

      **Nothing has been changed.**
      ```
    - **Log:** ``⛔ `/round amend` of round 1 in Division 1 refused for <you> — The check-in last notice for that moment has already passed, so drivers would have no time left to answer the check-in. Move it further out, or shorten the last notice.``

21. **A mystery round given a track alone.** **Do:** `/round amend division_name:Division 1 round_number:3 track:14`

    **Expect:**
    - **Reply:**
      ```
      ⛔ **Round 3** in **Division 1** cannot be amended:
      - A mystery round names no circuit. Change its format as well to give it one.

      **Nothing has been changed.**
      ```
    - **Log:** ``⛔ `/round amend` of round 3 in Division 1 refused for <you> — A mystery round names no circuit. Change its format as well to give it one.``

    **Then do**, a normal round made a mystery round and given a track with it:
    `/round amend division_name:Division 2 round_number:3 format:MYSTERY track:14`

    **Expect:**
    - **Reply:**
      ```
      ⛔ **Round 3** in **Division 2** cannot be amended:
      - A Mystery round names no track: its circuit is decided when it is run. Leave track out when changing the format to Mystery.

      **Nothing has been changed.**
      ```
    - **Log:** ``⛔ `/round amend` of round 3 in Division 2 refused for <you> — A Mystery round names no track: its circuit is decided when it is run. Leave track out when changing the format to Mystery.``

22. **The values it already holds.** **Do:**
    `/round amend division_name:Division 1 round_number:1 track:12 scheduled_at:<YEAR+1>-03-01T20:00:00 format:NORMAL`

    **Expect:**
    - **Reply:** `ℹ️ Round 1 in **Division 1** already holds those values. Nothing was changed.`
      No confirmation is offered.
    - **Log:**
      ```
      <you> | /round amend | Nothing changed
        division: Division 1
        round: 1
        reason: the values given are the ones it holds
      ```

### A warning, and the two ways out of the confirmation

23. **A moment past the call but before the last notice.** The call goes out five days before
    the race and the last notice 24 hours before it, so a race two days from now has its call
    already due and its last notice still to come. **Do:**
    `/round amend division_name:Division 1 round_number:1 scheduled_at:<now + 2 days, in UTC, as YYYY-MM-DDTHH:MM:00>`

    **Expect:**
    - **Reply**, with **✏️ Amend round 1** and **Keep it**:
      ```
      **Amend Round 1** in division **Division 1**:
        - `time` → <t:<unix time: the moment given>:F>
      ⚠️ The check-in call for that moment is already due, so it will be posted at once.
      ```
      No call has been posted for this round, so confirmed, the amendment would post one at
      once (`check_in_amendment.amendment_posts`, `_call_fell_due`).
    - **Log:** nothing yet.

24. **Do:** press **Keep it**.

    **Expect:**
    - **The question** is replaced by `↩️ Kept. Round 1 is unchanged.`, with no buttons left, and nothing is sent beside it.
    - **Log:**
      ```
      ↩️ `/round amend` of round 1 cancelled by <you>
        Nothing was changed. Run `/round amend` again to start over.
      ```
    - Nothing posted; round 1 stands on `<YEAR+1>-03-01`.

25. **Do:** `/round amend division_name:Division 1 round_number:2 scheduled_at:<YEAR+1>-03-22T20:00:00`

    **Expect:**
    - **Reply**, with **✏️ Amend round 2** and **Keep it**:
      ```
      **Amend Round 2** in division **Division 1**:
        - `time` → <t:<unix time: <YEAR+1>-03-22 20:00 UTC>:F>
      ```
      Nothing beneath it: no forecast is drawn, so weather notes nothing, and every check-in
      window falls in the future, so attendance warns of nothing.

    Then press neither button, and wait **more than two minutes**.

    **Expect:**
    - **Log**, once the two minutes are up:
      ```
      ⌛ `/round amend` of round 2 lapsed unconfirmed (started by <you>)
        Nothing was changed. Run `/round amend` again to start over.
      ```
    - Nothing changed.

### Amendments that go through, and one that should not

26. **The date.** **Do** step 25's command again, and within two minutes press **✏️ Amend round 2**.

    **Expect:**
    - **Reply:** the confirmation of step 25.
    - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
    - **Ack** (a new message, on Confirm): `Amending round 2 in **Division 1**`
    - **Then:**
      ```
      ✅ Round amended successfully.

      **Rounds:**
        Round 1: Normal @ Silverstone Circuit — <t:<unix time: <YEAR+1>-03-01 20:00 UTC>:F>
        Round 2: Mystery @ TBD — <t:<unix time: <YEAR+1>-03-15 20:00 UTC>:F>
        Round 3: Sprint @ Hungaroring — <t:<unix time: <YEAR+1>-03-22 20:00 UTC>:F>
      ```
      Moving the date renumbered the division: Hungaroring is round 3 now, and the mystery round
      round 2.
    - **Log:**
      ```
      <you> | /round amend | Success
        round 2 in **Division 1**
        time: <t:<unix time: <YEAR+1>-03-22 20:00 UTC>:F> (was <t:<unix time: <YEAR+1>-03-08 20:00 UTC>:F>)
      ```
      The line names the round by the number it bore when the amendment was asked.
    - **Posts:** none. No forecast was drawn and no call posted, so nothing is withdrawn or
      reposted, and the calendar in `#d1-calendar` does not update itself (step 30 reposts it).

27. **A moment another round holds.** **Do:**
    `/round amend division_name:Division 1 round_number:3 scheduled_at:<YEAR+1>-03-15T20:00:00`,
    the moment of the mystery round, now round 2.

    **Expect:** by the core specification, *"Two rounds of one division shall not be scheduled at
    the same moment. This shall be refused by every command that would create one"*, a refusal
    naming round 2:
    - **Reply:**
      ```
      ⛔ **Round 3** in **Division 1** cannot be amended:
      - This division already holds round 2 at <t:<…>:F>. Two rounds of one division cannot share a moment.

      **Nothing has been changed.**
      ```
      The running season's amendment judges it beside the division's other rounds
      (`amendment_rules_service.judge_amendment`, handed them by `round_cog.round_amend`).
    - **Log:** ``⛔ `/round amend` of round 3 in Division 1 refused for <you> — This division already holds round 2 at <t:<…>:F>. Two rounds of one division cannot share a moment.``

28. **The format.** **Do:** `/round amend division_name:Division 2 round_number:1 format:SPRINT`

    **Expect:**
    - **Reply**, with **✏️ Amend round 1** and **Keep it**:
      ```
      **Amend Round 1** in division **Division 2**:
        - `format` → `Sprint`
      ```

29. **Do:** within two minutes, press **✏️ Amend round 1**.

    **Expect:**
    - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
    - **Ack:** `Amending round 1 in **Division 2**`
    - **Then:**
      ```
      ✅ Round amended successfully.

      **Rounds:**
        Round 1: Sprint @ Autodromo Nazionale Monza — <t:<…>:F>
        Round 2: Sprint @ Circuit de Spa-Francorchamps — <t:<…>:F>
        Round 3: Normal @ Circuit Zandvoort — <t:<…>:F>
      ```
    - **Log:**
      ```
      <you> | /round amend | Success
        round 1 in **Division 2**
        format: Sprint (was Normal)
      ```
    - **Posts:** none.

### What it did to the scheduled work

30. **Do:** `/season status`

    **Expect:**
    - **Reply:** as step 5, but Division 1's rounds now read, by race time:
      ```
      **Round 1** · Silverstone Circuit · <t:R>
        (its three lines, as at step 5)

      **Round 2** · Mystery · <t:R>
        🌦️ Forecasts — ⏳ Mystery notice due <t:R−5d> · ⏳ Clean-up due <t:R+24h>
        📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
        🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>

      **Round 3** · Hungaroring · <t:R>
        🌦️ Forecasts — ⏳ Phase 1 due <t:R−5d> · ⏳ Phase 2 due <t:R−2d> · ⏳ Phase 3 due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
        📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
        🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>
      ```
      Round 2 is the mystery round on `<YEAR+1>-03-15` and Round 3 Hungaroring on
      `<YEAR+1>-03-22`. Every step of the moved round reads ⏳ due at its new moments, none
      `no timer`: the amendment took its timed work down and armed it again for
      `<YEAR+1>-03-22`. Division 2 is as in step 5; a format leaves the moment alone.
    - **Log:** nothing; it is a view.

31. **Do:** `/division calendar-sync name:Division 1`

    **Expect:**
    - **Ack:** `Posting the calendar of **Division 1** again`
    - **Then:** `✅ Calendar for **Division 1** reposted as image.`, and any notices section.
    - **Posts** (`#d1-calendar`): the new calendar, a picture with no text: round 1 Silverstone
      Circuit on 1 March, round 2 the mystery round on 15 March, round 3 Hungaroring on 22 March.
      Then the calendar posted at approval is deleted: the new one is posted first, the old one
      deleted after it.
    - **Log:**
      ```
      <you> | /division calendar-sync | Success
        division: Division 1
        posted as: image
      ```
      and any notice block for the calendar.

---

## Part D — Moving a division's channels

A division's channels may be changed while the season runs. Moving one moves where the next post
goes and posts nothing by itself; `/division calendar-sync` is what puts the calendar in the new
channel. This part needs one channel the Fixture does not hold.

32. **The channel it already has.** **Do:** `/division lineup-channel name:Division 1 channel:#d1-lineup`

    **Expect:**
    - **Reply:** `ℹ️ <#<d1-lineup id>> is already the lineup channel for **Division 1**. Nothing was changed.`
    - **Log:** ``⛔ `/division lineup-channel` refused for <you> — <#<d1-lineup id>> is already the lineup channel for **Division 1**. Nothing was changed.``

33. **A channel doing another job.** **Do:** `/division calendar-channel name:Division 1 channel:#d2-calendar`

    **Expect:**
    - **Reply:** `❌ <#<d2-calendar id>> is already the calendar channel for **Division 2**. A channel does one job — pick one that is not in use, or clear the other setting first.`
    - **Log:** ``⛔ `/division calendar-channel` refused for <you> — <#<d2-calendar id>> is already the calendar channel for **Division 2**. A channel does one job — pick one that is not in use, or clear the other setting first.``

34. **Prepare a spare channel by hand.** In Discord, outside the bot, create `#d1-calendar-new`,
    and give the bot in it View Channel, Send Messages, Embed Links, Attach Files, Read Message
    History and Manage Messages, as `00-base.md` step 1 does for every Fixture channel.

    **Expect:** nothing from the bot.

35. **Do:** `/division calendar-channel name:Division 1 channel:#d1-calendar-new`

    **Expect:**
    - **Ack:** `Setting the calendar channel for **Division 1** to <#<d1-calendar-new id>>`
    - **Then:** `✅ Calendar channel for **Division 1** updated to <#<d1-calendar-new id>>.` —
      *updated*, not *set*: it replaced a channel.
    - **Log:**
      ```
      <you> | /division calendar-channel | Success
        division: Division 1
        channel: #d1-calendar-new (was <#<d1-calendar id>>)
      ```
    - **Posts:** none, in either channel.

36. **Do:** `/division calendar-sync name:Division 1`

    **Expect:**
    - **Ack:** `Posting the calendar of **Division 1** again`
    - **Then:** `✅ Calendar for **Division 1** reposted as image.`, and any notices section.
    - **Posts** (`#d1-calendar-new`): the calendar of step 31, a picture with no text.
    - **Log:** as step 31.
    - **Deleted:** step 31's calendar, from `#d1-calendar`, the channel it was posted in, once
      the new one is up.

37. **Do:** `/division calendar-channel name:Division 1 channel:#d1-calendar`

    **Expect:**
    - **Ack:** `Setting the calendar channel for **Division 1** to <#<d1-calendar id>>`
    - **Then:** `✅ Calendar channel for **Division 1** updated to <#<d1-calendar id>>.`
    - **Log:** as step 35, with `channel: #d1-calendar`.

38. **Do:** `/division calendar-sync name:Division 1`

    **Expect:**
    - **Ack:** `Posting the calendar of **Division 1** again`
    - **Then:** `✅ Calendar for **Division 1** reposted as image.`, and any notices section.
    - **Posts** (`#d1-calendar`): the calendar again.
    - **Deleted:** step 36's calendar, from `#d1-calendar-new`, the channel it was posted in.
      `#d1-calendar` holds one calendar.
    - **Log:** as step 31.

39. **Tidy up by hand.** In Discord, delete the channel `#d1-calendar-new`, which is empty.

    **Expect:** nothing from the bot. `#d1-calendar` holds one calendar, the one the bot
    records, which the cancellation of Part F replaces.

---

## Part E — Amending a round whose work has begun

Division 1's round 1 is given its first forecast and its check-in call, three drivers answer, and
then its circuit is changed: the forecast is withdrawn and the call taken down, its answers
kept. The call is posted again only when it is advanced: under test mode its new moment is still
a year off.

**What test mode cannot show here.** A track change is refused while the first forecast, drawn
for the present circuit, still stands, and a format change while the second does — "stands"
meaning that the phase would have run already were the round always at its new moment
(`forecast_amendment.judge_forecasts`). That is judged by the real clock, and every round is a
year ahead, so under test mode an advanced forecast never stands: the amendment withdraws it
instead. The same holds for a round's start: the refusal of a track or format change once the
round has started cannot be reached with a round dated a year ahead.

40. **Do:** `/test-mode advance`

    **Expect:** as `01-full-season.md` step 12:
    - **Reply:** ``⏩ **Phase 1** for **Division 1** — **Silverstone Circuit** is on the change queue: its forecast goes to the forecast channel and its calculation to the log channel as soon as the queue reaches it.``
    - **Posts** (`#d1-weather`): `<@&<Division 1 role id>>` with the Phase 1 picture, headed
      `Initial chance of rain`, the track `Silverstone Circuit`.
    - **Log:**
      ```
      <you> | /test-mode advance | Success
        phase: 1
        division: Division 1
        track: Silverstone Circuit
        round: 1
      ```
      then `📋 **Phase 1 Calculation Log** | Round 1 in **Division 1** | Silverstone Circuit`
      with its JSON, `"mu": 0.3, "sigma": 0.05`, and any notice block.

41. **Do:** `/test-mode advance`

    **Expect:** as `01-full-season.md` step 13:
    - **Reply:** `📨 The **RSVP notice** for **Division 1** — **Round 1** (**Silverstone Circuit**) is on the change queue: it goes to the RSVP channel as soon as the queue reaches it.`
    - **Log:**
      ```
      <you> | /test-mode advance | Success
        phase: rsvp_notice
        division: Division 1
        round: 1
      ```
    - **Posts** (`#d1-rsvp`): `<@&<Division 1 role id>>`, the check-in picture of the
      `British Grand Prix`, the embed titled `Season 1 Round 1 — Silverstone Circuit` with
      `📍 Location` `Silverstone Circuit`, every driver `()`, and the three buttons.

42. **Do:** `/attendance test rsvp division:Division 1`. In the form **Bulk Set RSVP Statuses**,
    paste into **Mention, status — one entry per line**, and submit:

    ```
    <@9000000000000000001>, accept
    <@9000000000000000002>, decline
    <@9000000000000000003>, tentative
    ```

    **Expect:**
    - **Ack:** `Setting 3 test RSVP answer(s) on the check-in call of **Division 1**`
    - **Then:**
      ```
      ✅ Applied 3 update(s) in **Division 1**:
        `<@9000000000000000001>` → accepted
        `<@9000000000000000002>` → declined
        `<@9000000000000000003>` → tentative
      🔄 The check-in call is redrawn on the change queue.
      ```
    - **Posts** (`#d1-rsvp`): the call edited: `(✅)` beside Adam Archer, `(❌)` beside Bruno
      Bianchi, `(❓)` beside Carlos Cortes, `()` beside every other driver.
    - **Log:**
      ```
      <you> | /attendance test rsvp | Success
        division: Division 1
        round: 1
        updates: 3
        changes: `<@9000000000000000001>` → accepted, `<@9000000000000000002>` → declined, `<@9000000000000000003>` → tentative
      ```

43. **Do:** `/round amend division_name:Division 1 round_number:1 track:3`

    **Expect:**
    - **Reply**, with **✏️ Amend round 1** and **Keep it**:
      ```
      **Amend Round 1** in division **Division 1**:
        - `track` → `Suzuka International Racing Course`

      ⚠️ This will withdraw and redraw Phase 1 for this round.
      ```
      Weather names the one forecast drawn; Phases 2 and 3, not drawn, are not named. Nothing
      from attendance: every check-in window is still ahead.
    - **Log:** nothing yet.

44. **Do:** within two minutes, press **✏️ Amend round 1**.

    **Expect:**
    - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
    - **Ack:** `Amending round 1 in **Division 1**`
    - **Then:**
      ```
      ✅ Round amended successfully.

      **Rounds:**
        Round 1: Normal @ Suzuka International Racing Course — <t:<…>:F>
        Round 2: Mystery @ TBD — <t:<…>:F>
        Round 3: Sprint @ Hungaroring — <t:<…>:F>
      ```
    - **Posts**, each a job of the amendment's, the check-in's before the forecasts'
      (`round_amend_change`, `plan_posts`):
      - `#d1-rsvp`: the call of step 41 deleted, with its picture, and **nothing posted in its
        place**. The amendment plans the call's repost, but the repost is posted only where the
        call has fallen due by the real clock (`check_in_amendment.call_still_due`,
        `_call_fell_due`), and for a round a year away it has not, so the queue drops it as not
        yet due. The call's timers are armed again for the round, and the answers of step 42 are
        kept with the round.
      - `#d1-weather`: the Phase 1 forecast of step 40 deleted, then the notice, which mentions
        the division role:
        ```
        <@&<Division 1 role id>> ⚠️ **Weather Forecast Invalidated**
        The configuration for **Suzuka International Racing Course** has been amended by an admin. All previously published forecasts for this round have been invalidated. An updated forecast will be posted automatically.
        ```
        No forecast is drawn at once: Phase 1's horizon is still five days before a race a year
        away.
    - **Log:**
      ```
      <you> | /round amend | Success
        round 1 in **Division 1**
        track: Suzuka International Racing Course (was Silverstone Circuit)
      ```
      and no further line: the call's take-down, the forecast's deletion and the notice write none.

45. **Do:** `/season status`

    **Expect:**
    - **Reply:** as step 30, but Division 1's line names
      `Round 1 · Suzuka International Racing Course · <t:R>` as its next round, and its round 1
      reads:
      ```
      **Round 1** · Suzuka International Racing Course · <t:R>
        🌦️ Forecasts — ⏳ Phase 1 due <t:R−5d> · ⏳ Phase 2 due <t:R−2d> · ⏳ Phase 3 due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
        📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
        🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>
      ```
      `Phase 1` back to ⏳ due: the forecast was withdrawn and its timer armed again. The check-in
      back to `💤 not called yet`, its `Call` ⏳ due: the call was taken down and no call is
      recorded for the round, its timer armed again.
    - **Log:** nothing; it is a view.

46. **Do:** `/test-mode advance`

    **Expect:** Phase 1 again, now for the new circuit.
    - **Reply:** ``⏩ **Phase 1** for **Division 1** — **Suzuka International Racing Course** is on the change queue: its forecast goes to the forecast channel and its calculation to the log channel as soon as the queue reaches it.``
    - **Posts** (`#d1-weather`): `<@&<Division 1 role id>>` with the Phase 1 picture, headed
      `Initial chance of rain`, the track `Suzuka International Racing Course`, and the flag of
      Japan where `resources/league/flags/` holds it, else the packaged fallback flag. The
      notice of step 44 stays.
    - **Log:** as step 40, with `track: Suzuka International Racing Course`; then
      `📋 **Phase 1 Calculation Log** | Round 1 in **Division 1** | Suzuka International Racing Course`
      with its JSON, `"track": "Suzuka International Racing Course"`, `"mu": 0.25, "sigma": 0.07`:
      the new circuit's parameters, not Silverstone's.

47. **Do:** `/test-mode advance`

    **Expect:** the call, posted afresh for the new circuit.
    - **Reply:** `📨 The **RSVP notice** for **Division 1** — **Round 1** (**Suzuka International Racing Course**) is on the change queue: it goes to the RSVP channel as soon as the queue reaches it.`
    - **Log:** as step 41.
    - **Posts** (`#d1-rsvp`): `<@&<Division 1 role id>>`, the check-in picture of the
      `Japanese Grand Prix`, the embed titled `Season 1 Round 1 — Suzuka International Racing Course`
      with `📍 Location` `Suzuka International Racing Course` and the same `📅 Date`, and the three
      buttons.
    - **The answers of step 42 are carried over:** `(✅)` beside Adam Archer, `(❌)` beside Bruno
      Bianchi, `(❓)` beside Carlos Cortes, and `()` beside every other driver, as step 42
      recorded. Step 53's record of the check-in reads the same answers.
    - **Log:** any notice block for the check-in picture.

---

## Part F — Cancelling rounds

Division 2's round 3, which nothing has touched, is cancelled first; then Division 1's round 1,
whose forecast and call are out. The bot announces nothing of its own, and the calendar is reposted
with the round covered. Each enabled module tells a round called off in its own channel, silently
and mentioning nobody, at the moment its own post would have come: the check-in notice at the
call's, the forecast note at Phase 1's, or a mystery round's notice's, and the results and standings
notes at the round's own time. A post already out is replaced at once: the call taken down and the
check-in notice posted, the forecasts deleted and the forecast note posted, and where the round's
time has passed, the results and standings notes posted. Under test mode the later notices come
out through `/test-mode advance` in their turn (core specification, "Announcing a cancellation").

48. **Keep it.** **Do:** `/round cancel division_name:Division 2 round_number:3`

    **Expect:**
    - **Panel**, to you alone: a question naming round 3 of **Division 2**, ending
      `**This cannot be undone.**`, with the buttons `🗑️ Cancel round 3` and `Keep it`; it lapses after two
      minutes. Nothing is changed yet, and nothing logged.

    **Then press** `Keep it`.

    **Expect:**
    - **The panel** closes, its buttons gone, reading `↩️ Kept. Round 3 still stands.`
    - **Log:** a line beginning ``↩️ `/round cancel` cancelled by <you>``.
    - Nothing cancelled: round 3 stands as it did.

49. **Do:** `/round cancel division_name:Division 2 round_number:9`

    **Expect:**
    - **Reply:** ``❌ Round 9 not found in division `Division 2`.``
    - **Log:** ``⛔ `/round cancel` refused for <you> — Round 9 not found in division `Division 2`.``

### A round nothing has touched

50. **Do:** `/round cancel division_name:Division 2 round_number:3`, then press
    `🗑️ Cancel round 3` on its panel.

    **Expect:**
    - **Panel:** as step 48.
    - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
    - **Ack:** `Cancelling round 3 in **Division 2**`
    - **Then:** `✅ Round **3** in **Division 2** cancelled.`, and any notices section for the
      calendar.
    - **Posts:**
      - `#d2-calendar`: a new calendar, a picture with no text, round 3 covered by its
        cancellation overlay; then the calendar posted at approval is deleted.
      - Nothing in `#d2-rsvp`, `#d2-weather`, `#d2-results`, `#d2-standings` or
        `#d2-attendance`: no call, forecast or result was out for the round, and its start is a
        year away. No round of Division 2 has been raced, so neither its standings nor its
        attendance sheet is posted again. Its check-in call, Phase 1
        and start keep their timers to carry the three notices at their own moments; Division 2
        is cancelled in Part G before any of them comes up, and they are removed with it.
    - **Log:**
      ```
      <you> | /round cancel | Success
        division: Division 2
        round: 3
      ```
      with nothing beneath: no call was posted, so there is no check-in to record. Any notice
      block for the calendar.

51. **A repeat.** **Do** step 50's command again.

    **Expect:**
    - **Reply:** `❌ Round 3 in **Division 2** is already cancelled.`
    - **Log:** ``⛔ `/round cancel` refused for <you> — Round 3 in **Division 2** is already cancelled.``
    - Nothing posted.

52. **Do:** `/round amend division_name:Division 2 round_number:3 format:SPRINT`

    **Expect:**
    - **Reply:**
      ```
      ⛔ **Round 3** in **Division 2** cannot be amended:
      - This round has been cancelled and can no longer be amended.

      **Nothing has been changed.**
      ```
    - **Log:** ``⛔ `/round amend` of round 3 in Division 2 refused for <you> — This round has been cancelled and can no longer be amended.``

### A round whose forecast and call are out

53. **Do:** `/round cancel division_name:Division 1 round_number:1`, then press
    `🗑️ Cancel round 1` on its panel.

    **Expect:**
    - **Panel:** as step 48, naming round 1 of **Division 1**.
    - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
    - **Ack:** `Cancelling round 1 in **Division 1**`
    - **Then:** `✅ Round **1** in **Division 1** cancelled.`, and any notices section for the
      calendar.
    - **Posts:**
      - `#d1-rsvp`: the notice, silently, mentioning nobody, the call standing:
        ```
        📢 **Round 1 Cancelled: Division 1**
        Round 1 (Suzuka International Racing Course) has been cancelled. There is no check-in to answer for it, and nobody is charged for it.
        ```
        then the call of step 47 deleted, with its picture.
      - `#d1-weather`: the note, silently, mentioning nobody, the Phase 1 forecast standing:
        ```
        📢 **Round 1 Cancelled: Division 1**
        Round 1 (Suzuka International Racing Course) has been cancelled. No weather forecast will be posted for it.
        ```
        then the Phase 1 forecast of step 46 deleted, with its picture. The notice of step 44
        stays: it is no forecast.
      - Nothing in `#d1-results` or `#d1-standings` yet: the round's start is a year away, and
        its notes wait for it (step 55).
      - Nothing in `#d1-attendance`, and no standings posted again in `#d1-standings`: no round
        of Division 1 has been raced, so the opening classification and the opening sheet
        stand.
      - `#d1-calendar`: a new calendar, round 1 covered by its cancellation overlay; then step
        38's calendar deleted.
    - **Log:** the round's line, with the check-in it held beneath, read before the call came
      down:
      ```
      <you> | /round cancel | Success
        division: Division 1
        round: 1
        check-in, Division 1, Round 1 (Suzuka International Racing Course):
          accepted: <@9000000000000000001> (Adam Archer)
          tentative: <@9000000000000000003> (Carlos Cortes)
          declined: <@9000000000000000002> (Bruno Bianchi)
          no answer: <@9000000000000000004> (Dirk Dekker), <@9000000000000000005> (Emil Engel), … , <@9000000000000000024> (Xavier Xu)
      ```
      `no answer` names the other twenty-one drivers of Division 1, both reserves included, by ID.
      No `reserves:` line: the deadline never ran. Any notice block for the calendar.

54. **Do:** `/season status`

    **Expect:**
    - **Reply:** each of the two cancelled rounds is one line, `🚫 called off`, in its place by
      race time:
      ```
      **Division 1** — ➡️ Next round: Round 2 · Mystery · <t:R>

      **Round 1** · Suzuka International Racing Course · 🚫 called off

      **Round 2** · Mystery · <t:R>
        (its three lines, as at step 30)

      **Round 3** · Hungaroring · <t:R>
        (its three lines, as at step 30)

      **Division 2** — ➡️ Next round: Round 1 · Autodromo Nazionale Monza · <t:R>

      **Round 1** · Autodromo Nazionale Monza · <t:R>
        (its three lines, as at step 5)

      **Round 2** · Circuit de Spa-Francorchamps · <t:R>
        (its three lines, as at step 5)

      **Round 3** · Circuit Zandvoort · 🚫 called off
      ```
      The rounds keep their numbers: a cancellation renumbers nothing. A round called off is no
      division's next round, and nothing reads `no timer`.
    - **Log:** nothing; it is a view.

55. **Do:** `/test-mode advance`

    **Expect:** Division 1's round 1, called off at step 53, comes first: its check-in notice and
    forecast note were given at its cancellation, and its start still owes the results and
    standings notes. Advance offers a step no timer stands for, as the round start's is, ahead of
    a later round's timer.
    - **Reply:** `📢 The **cancellation notes** for **Division 1** — **Round 1** are on the change queue: they go to the results and standings channels as soon as the queue reaches them.`
    - **Log:**
      ```
      <you> | /test-mode advance | Success
        phase: cancellation notes
        division: Division 1
        round: 1
      ```
    - **Posts**, each silently, mentioning nobody:
      - `#d1-results`:
        ```
        📢 **Round 1 Cancelled: Division 1**
        Round 1 (Suzuka International Racing Course) has been cancelled. No results will be posted for it.
        ```
      - `#d1-standings`:
        ```
        📢 **Round 1 Cancelled: Division 1**
        Round 1 (Suzuka International Racing Course) has been cancelled. The standings do not change for it.
        ```

56. **Do:** `/test-mode advance`

    **Expect:** the next step is Division 2's round 1, nothing of Division 1's round 1 being
    owed any longer.
    - **Reply:** ``⏩ **Phase 1** for **Division 2** — **Autodromo Nazionale Monza** is on the change queue: its forecast goes to the forecast channel and its calculation to the log channel as soon as the queue reaches it.``
    - **Posts** (`#d2-weather`): `<@&<Division 2 role id>>` with the Phase 1 picture, headed
      `Initial chance of rain`, the track `Autodromo Nazionale Monza`.
    - **Log:**
      ```
      <you> | /test-mode advance | Success
        phase: 1
        division: Division 2
        track: Autodromo Nazionale Monza
        round: 1
      ```
      then `📋 **Phase 1 Calculation Log** | Round 1 in **Division 2** | Autodromo Nazionale Monza`
      with its JSON, `"mu": 0.15, "sigma": 0.03`, and any notice block.

57. **Do:** `/test-mode advance`

    **Expect:**
    - **Reply:** `📨 The **RSVP notice** for **Division 2** — **Round 1** (**Autodromo Nazionale Monza**) is on the change queue: it goes to the RSVP channel as soon as the queue reaches it.`
    - **Log:** as step 41, with `division: Division 2`.
    - **Posts** (`#d2-rsvp`): `<@&<Division 2 role id>>`, the check-in picture of the
      `Italian Grand Prix`, the embed titled `Season 1 Round 1 — Autodromo Nazionale Monza` with
      `🏁 Event Type` `Sprint`, as step 29 made it, every Division 2 driver `()`, and the three
      buttons.

---

## Part G — Cancelling a division

Division 2 is cancelled last, with its round 1's forecast and call out and its round 3 already
called off, its three notices still waiting on their timers. Division 1 runs on, so the season
stays ongoing.

58. **Keep it.** **Do:** `/division cancel name:Division 2`

    **Expect:**
    - **Panel**, to you alone: a question naming **Division 2** and what its cancellation does, ending
      `**This cannot be undone.**`, with the buttons `🗑️ Cancel the division` and `Keep it`; it lapses after two
      minutes. Nothing is changed yet, and nothing logged.

    **Then press** `Keep it`.

    **Expect:**
    - **The panel** closes, its buttons gone, reading `↩️ Kept. **Division 2** still stands.`
    - **Log:** a line beginning ``↩️ `/division cancel` cancelled by <you>``.
    - Nothing cancelled: **Division 2** stands as it did.

59. **Do:** `/division cancel name:Division 9`

    **Expect:**
    - **Reply:** ``❌ Division `Division 9` not found.``
    - **Log:** ``⛔ `/division cancel` refused for <you> — Division `Division 9` not found.``

60. **Do:** `/division cancel name:Division 2`, then press `🗑️ Cancel the division` on its
    panel.

    **Expect:**
    - **Panel:** as step 58.
    - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
    - **Ack:** `Cancelling **Division 2**`
    - **Then:** `✅ Division **Division 2** cancelled.`, and any notices section for the calendar.
    - **Posts:**
      - `#d2-rsvp`: the notice, mentioning the division role:
        ```
        <@&<Division 2 role id>>
        📢 **Division Cancelled: Division 2**
        This division has been cancelled. There are no further check-ins to answer.
        ```
        then the call of step 57 deleted, with its picture.
      - `#d2-results`, silently:
        ```
        📢 **Division Cancelled: Division 2**
        No further results will be posted for this division.
        ```
      - `#d2-weather`, silently:
        ```
        📢 **Division Cancelled: Division 2**
        No further weather forecasts will be posted for this division.
        ```
        The Phase 1 forecast of step 56 stays.
      - `#d2-calendar`: a new calendar with rounds 1 and 2 covered by the cancellation overlay as
        well as round 3; then step 50's calendar deleted.
      - Nothing in `#d2-standings` or `#d2-attendance`: no round of Division 2 has been raced,
        so neither its standings nor its attendance sheet is posted again.
      - One notice per channel: the division is told once, and round 3, called off at step 50,
        is not told on its own. Its kept timers are removed after the save, so none of its
        notices comes later either.
    - **Log:**
      ```
      <you> | /division cancel | Success
        division: Division 2
        check-in, Division 2, Round 1 (Autodromo Nazionale Monza):
          accepted: none
          tentative: none
          declined: none
          no answer: <@9000000000000000025> (Yuki Yamada), <@9000000000000000026> (Zane Zeller), … , <@9000000000000000045> (Stefan Sommer)
      ```
      `no answer` names all twenty-one Division 2 drivers, by ID. Round 2 had no call, so it
      records nothing. Any notice block for the calendar.
    - Nothing else: Division 1 is still running, so the season is not wound down and stays
      ongoing.

61. **A repeat.** **Do** step 60's command again.

    **Expect:**
    - **Reply:** `❌ Division **Division 2** is already cancelled.`
    - **Log:** ``⛔ `/division cancel` refused for <you> — Division **Division 2** is already cancelled.``

62. **Do:** `/round amend division_name:Division 2 round_number:1 format:NORMAL`

    **Expect:**
    - **Reply:**
      ```
      ⛔ **Round 1** in **Division 2** cannot be amended:
      - This round has been cancelled and can no longer be amended.

      **Nothing has been changed.**
      ```
      The division's cancellation cancelled each of its rounds.
    - **Log:** ``⛔ `/round amend` of round 1 in Division 2 refused for <you> — This round has been cancelled and can no longer be amended.``

63. **Do:** `/round cancel division_name:Division 2 round_number:2`

    **Expect:**
    - **Reply:** `❌ Round 2 in **Division 2** is already cancelled.`
    - **Log:** ``⛔ `/round cancel` refused for <you> — Round 2 in **Division 2** is already cancelled.``

64. **Do:** `/division calendar-sync name:Division 2`

    **Expect:**
    - **Ack:** `Posting the calendar of **Division 2** again`
    - **Then:** `✅ Calendar for **Division 2** reposted as image.`
    - **Posts** (`#d2-calendar`): the calendar of step 60 again, every round covered; then step
      60's deleted.
    - **Log:** as step 31, with `division: Division 2`.
    The calendar of a cancelled division is reposted, as the core specification provides: a
    division's calendar may be reposted on demand whether or not the division is cancelled.

65. **Do:** `/season status`

    **Expect:**
    - **Reply:** Division 1 is as in step 54, and Division 2 is marked cancelled, every round of it
      called off:
      ```
      **Division 2** ~~[CANCELLED]~~ — ➡️ Next round: None remaining

      **Round 1** · Autodromo Nazionale Monza · 🚫 called off

      **Round 2** · Circuit de Spa-Francorchamps · 🚫 called off

      **Round 3** · Circuit Zandvoort · 🚫 called off
      ```
      The division's cancellation cancelled each of its rounds, and nothing reads `no timer`.
    - **Log:** nothing; it is a view.

66. **Do:** `/test-mode advance`

    **Expect:** Division 1's mystery round, round 2 since step 26; nothing of Division 2, nor of
    Division 1's round 1, whose notes went out at step 55.
    - **Reply:** ``🔮 The **Mystery Round notice** for **Division 1** — **Round 2** is on the change queue: it goes to the division forecast channel as soon as the queue reaches it.``
    - **Posts** (`#d1-weather`): the mystery notice, a picture with no text, as
      `01-full-season.md` step 99.
    - **Log:**
      ```
      <you> | /test-mode advance | Success
        phase: Mystery Round notice
        division: Division 1
        round: 2
      ```

Season #1 is still ongoing in test mode: Division 1 holds rounds 2 and 3, Division 2 is
cancelled. Restore the base before the next spec.
