# 01 — Calendar changes mid-season

Restores the base and changes the calendar of the running Season #1: `/round amend` of a round's date, track and format before and after its timed
work has begun, each posting its division's calendar again by itself, `/division calendar-sync`, a
division's calendar channel moved, `/round cancel`, and last `/division cancel`. After each change, `/season status` and `/test-mode advance` show
what it did to the round's scheduled work. Read [the README](README.md) first for the step
format and how to report a failure, and run [`00-base.md`](00-base.md) first: this spec reuses
its **Fixture** throughout, every name, value and driver, and its conventions.

Its script, `tools/e2e/specs/spec_01_calendar_changes.py`, runs these steps by itself, by the same numbers: change the two
together.

**It leaves the season running**, so the base's backup survives it.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Reply:** is the outcome of the change; `<you>` in a log line is your display name and
mention.

**A refusal** answers you alone and writes one line to `#bot-log`:
``⛔ <what was refused> refused for <you> — <the reply's first line, without its mark>``. A step
writes **Reply:** and **Log:** for it. A refusal changes nothing, posts nothing and asks no job of
the queue.

**`/round amend` in a running season** answers with a confirmation, seen by you alone, offering
two buttons, **✏️ Amend round <n>** and **Keep it**, for two minutes. Nothing is changed before
**✏️ Amend round <n>** is pressed.

**A step of `/test-mode advance`** writes its line to `#bot-log` as `08-full-season.md` sets out,
and the step itself follows a moment later, as the change queue reaches it. Its reply gains any
notices section once the picture is up, as that spec says.

**Pictures.** Every image output is on (`00-base.md` step 13), so a calendar, a check-in call and
a forecast are pictures. A picture drawn with packaged fallbacks writes its **image notices** to
`#bot-log`, and a command's reply ends with a `⚠️ **Image notices**` section naming it; a step
below writes "any notice block" or "any notices section" for them and does not quote them. A
calendar picture is posted with no message text (`calendar_post_service.post_division_calendar`).

**The date of a round.** The confirmation of `/round amend` shows a moment in UTC as
`YYYY-MM-DD HH:MM:SS`; its log line and the round list show it as `YYYY-MM-DDTHH:MM:SS` and as a
Discord timestamp, `<t:<unix time>:F>`, which Discord shows in your own time zone.

---

## Part A — Restoring the base

1. **Restore the base**, as [the README](README.md) sets out under "Restoring the base", and
   reload Discord.

---

## Part B — Amending a round before its work begins

Nothing has run yet: no forecast is drawn and no check-in call posted, so an amendment costs no
round anything it has already been given.

### A moment that will not do, and one that warns

2. **Into the past.** **Do:** `/round amend division_name:Division 1 round_number:1 scheduled_at:2020-03-01T20:00:00`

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

3. **A moment past the call but before the last notice.** The call goes out five days before
   the race and the last notice 24 hours before it, so a race two days from now has its call
   already due and its last notice still to come. **Do:**
   `/round amend division_name:Division 1 round_number:1 scheduled_at:<two days from now>`

   The moment is the one value that depends on the day of the run. This prints it, in UTC, on the bot
   host: `date -u -d '+2 days' +%Y-%m-%dT%H:%M:00`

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

   Then press **Keep it**, so that this question does not lapse while step 4 waits for its own.

4. **Do:** `/round amend division_name:Division 1 round_number:2 scheduled_at:2035-03-22T20:00:00`

   **Expect:**
   - **Reply**, with **✏️ Amend round 2** and **Keep it**:
     ```
     **Amend Round 2** in division **Division 1**:
     - `time` → <t:<unix time: 2035-03-22 20:00 UTC>:F>
     ```
     Nothing beneath it: no forecast is drawn, so weather notes nothing, and every check-in
     window falls in the future, so attendance warns of nothing.

   Then press neither button, and wait **more than two minutes**.

   **Expect:**
   - **The question** is replaced by
     ``⏱️ This confirmation lapsed. Nothing was done from it. Run `/round amend` again if it is still needed.``,
     with no buttons left.
   - **Log**, once the two minutes are up:
     ```
     ⌛ `/round amend` of round 2 lapsed unconfirmed (started by <you>)
       Nothing was done from this confirmation. Run `/round amend` again if it is still needed.
     ```
   - Nothing changed.

### Amendments that go through

5. **The date.** **Do** step 4's command again,
   `/round amend division_name:Division 1 round_number:2 scheduled_at:2035-03-22T20:00:00`, and within
   two minutes press **✏️ Amend round 2**.

   **Expect:**
   - **Reply:** the confirmation of step 4.
   - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
   - **Reply:**
     ```
     ✅ Round amended successfully.

     **Rounds:**
       Round 1: Normal @ Silverstone Circuit — <t:<unix time: 2035-03-01 20:00 UTC>:F>
       Round 2: Mystery @ TBD — <t:<unix time: 2035-03-15 20:00 UTC>:F>
       Round 3: Sprint @ Hungaroring — <t:<unix time: 2035-03-22 20:00 UTC>:F>
     ```
     Moving the date renumbered the division: Hungaroring is round 3 now, and the mystery round
     round 2. Any notices section for the calendar ends the reply.
   - **Log:**
     ```
     <you> | /round amend | Success
       round 2 in **Division 1**
       time: <t:<unix time: 2035-03-22 20:00 UTC>:F> (was <t:<unix time: 2035-03-08 20:00 UTC>:F>)
     ```
     The line names the round by the number it bore when the amendment was asked. Any notice
     block for the calendar.
   - **Posts** (`#d1-calendar`): a new calendar, a picture with no text, in the new order: round 1
     Silverstone Circuit on 1 March, round 2 the mystery round on 15 March, round 3 Hungaroring on
     22 March. Then the calendar posted at approval is deleted. Nothing else: no forecast was
     drawn and no call posted, so nothing is withdrawn or posted again.

6. **A moment another round holds.** **Do:**
   `/round amend division_name:Division 1 round_number:3 scheduled_at:2035-03-15T20:00:00`,
   the moment of the mystery round, now round 2.

   **Expect:** two rounds of one division are never at the same moment (core specification
   [COR-RND-005]), so a refusal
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

7. **The format.** **Do:** `/round amend division_name:Division 2 round_number:1 format:SPRINT`

   **Expect:**
   - **Reply**, with **✏️ Amend round 1** and **Keep it**:
     ```
     **Amend Round 1** in division **Division 2**:
     - `format` → `Sprint`
     ```

   Then, within two minutes, press **✏️ Amend round 1**.

   **Expect:**
   - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
   - **Reply:**
     ```
     ✅ Round amended successfully.

     **Rounds:**
       Round 1: Sprint @ Autodromo Nazionale Monza — <t:<…>:F>
       Round 2: Sprint @ Circuit de Spa-Francorchamps — <t:<…>:F>
       Round 3: Normal @ Circuit Zandvoort — <t:<…>:F>
     ```
     and any notices section for the calendar.
   - **Log:**
     ```
     <you> | /round amend | Success
       round 1 in **Division 2**
       format: Sprint (was Normal)
     ```
     and any notice block for the calendar.
   - **Posts** (`#d2-calendar`): a new calendar, a picture with no text, round 1 now a Sprint; then
     the calendar posted at approval is deleted. Nothing else.

### What it did to the scheduled work

8. **Do:** `/season status`

   **Expect:**
   - **Reply**, private to you: every round of both divisions with its moment and its three lines,
     Division 1's reading, by race time:
     ```
     **Round 1** · Silverstone Circuit · <t:R>
       (three lines, as Round 3's below)

     **Round 2** · Mystery · <t:R>
       🌦️ Forecasts — ⏳ Mystery notice due <t:R−5d> · ⏳ Clean-up due <t:R+24h>
       📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
       🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>

     **Round 3** · Hungaroring · <t:R>
       🌦️ Forecasts — ⏳ Phase 1 due <t:R−5d> · ⏳ Phase 2 due <t:R−2d> · ⏳ Phase 3 due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
       📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
       🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>
     ```
     Round 2 is the mystery round on `2035-03-15` and Round 3 Hungaroring on
     `2035-03-22`. Every step of the moved round reads ⏳ due at its new moments, none
     `no timer`: the amendment took its timed work down and armed it again for
     `2035-03-22`. Division 2's rounds are at their own
     moments still: a format leaves the moment alone.
   - **Log:** nothing; it is a view.

9. **Do:** `/division calendar-sync name:Division 1`

   **Expect:**
   - **Reply:** `✅ Calendar for **Division 1** reposted as image.`, and any notices section.
   - **Posts** (`#d1-calendar`): the calendar posted again as step 5 left it, a picture with no
     text; then step 5's calendar is deleted.
   - **Log:**
     ```
     <you> | /division calendar-sync | Success
       division: Division 1
       posted as: image
     ```
     and any notice block for the calendar.

---

## Part C — Moving a division's channels

A division's channels may be changed while the season runs. Moving one moves where the next post
goes and posts nothing by itself; `/division calendar-sync` is what puts the calendar in the new
channel. This part needs one channel the Fixture does not hold.

10. **A channel doing another job.** **Do:** `/division calendar-channel name:Division 1 channel:#d2-calendar`

    **Expect:**
    - **Reply:** `❌ <#<d2-calendar id>> is already the calendar channel for **Division 2**. A channel does one job — pick one that is not in use, or clear the other setting first.`
    - **Log:** ``⛔ `/division calendar-channel` refused for <you> — <#<d2-calendar id>> is already the calendar channel for **Division 2**. A channel does one job — pick one that is not in use, or clear the other setting first.``

11. **Prepare a spare channel by hand.** In Discord, outside the bot, create `#d1-calendar-new`,
    and give the bot in it View Channel, Send Messages, Embed Links, Attach Files, Read Message
    History and Manage Messages, as `00-base.md` step 1 does for every Fixture channel.

    **Expect:** nothing from the bot.

12. **Do:** `/division calendar-channel name:Division 1 channel:#d1-calendar-new`

    **Expect:**
    - **Reply:** `✅ Calendar channel for **Division 1** updated to <#<d1-calendar-new id>>.` —
      *updated*, not *set*: it replaced a channel.
    - **Log:**
      ```
      <you> | /division calendar-channel | Success
        division: Division 1
        channel: #d1-calendar-new (was <#<d1-calendar id>>)
      ```
    - **Posts:** none, in either channel: `#d1-calendar` keeps step 9's calendar.

13. **Put it back by hand.** **Do:** `/division calendar-channel name:Division 1 channel:#d1-calendar`,
    then, in Discord, delete the channel `#d1-calendar-new`, which is empty.

---

## Part D — Amending a round whose work has begun

Division 1's round 1 is given its first forecast and its check-in call, three drivers answer, and
then its circuit is changed: the forecast is withdrawn and the call taken down, its answers
kept, and the calendar is posted again with the new circuit. The call is posted again only when it
is advanced: under test mode its new moment is still years off.

**What test mode cannot show here.** A track change is refused while the first forecast, drawn
for the present circuit, still stands, and a format change while the second does — "stands"
meaning that the phase would have run already were the round always at its new moment
(`forecast_amendment.judge_forecasts`). That is judged by the real clock, and every round is
years ahead, so under test mode an advanced forecast never stands: the amendment withdraws it
instead. The same holds for a round's start: the refusal of a track or format change once the
round has started cannot be reached with a round dated years ahead.

14. **Do:** `/test-mode advance` twice, waiting for each step's posts before the next: Division 1's
    Phase 1 forecast in `#d1-weather`, then its check-in call in `#d1-rsvp`, both for Silverstone
    Circuit (`08-full-season.md` steps 4 and 5).

15. **Do:** `/attendance test rsvp division:Division 1`. In the form **Bulk Set RSVP Statuses**,
    paste into **Mention, status — one entry per line**, and submit:

    ```
    <@9000000000000000001>, accept
    <@9000000000000000002>, decline
    <@9000000000000000003>, tentative
    ```

    **Expect:**
    - **Reply:**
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

16. **Do:** `/round amend division_name:Division 1 round_number:1 track:3`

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

17. **Do:** within two minutes, press **✏️ Amend round 1**.

    **Expect:**
    - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
    - **Reply:**
      ```
      ✅ Round amended successfully.

      **Rounds:**
        Round 1: Normal @ Suzuka International Racing Course — <t:<…>:F>
        Round 2: Mystery @ TBD — <t:<…>:F>
        Round 3: Sprint @ Hungaroring — <t:<…>:F>
      ```
      and any notices section for the calendar; last, after a blank line:
      ```
      ✅ Saved, and the invalidation notice of round 1 in **Division 1** is posted.
      ```
    - **Posts**, the check-in's and then the calendar's each a job of the amendment's
      (`round_amend_change`, `plan_posts` and `close`), and weather's beside them, on the division's
      own queue (`weather/services/withdrawn_notice_post`):
      - `#d1-rsvp`: the call of step 14 deleted, with its picture, and **nothing posted in its
        place**. The amendment plans the call's repost, but the repost is posted only where the
        call has fallen due by the real clock (`check_in_amendment.call_still_due`,
        `_call_fell_due`), and for a round years away it has not, so the queue drops it as not
        yet due. The call's timers are armed again for the round, and the answers of step 15 are
        kept with the round.
      - `#d1-weather`: the notice, which mentions the division role, and then the Phase 1 forecast
        of step 14 deleted:
        ```
        <@&<Division 1 role id>> ⚠️ **Weather Forecast Invalidated**
        Round 1 (Suzuka International Racing Course) has been amended, and the forecasts posted for it no longer stand.
        **Track:** Silverstone Circuit → Suzuka International Racing Course
        An updated forecast will be posted automatically.
        ```
        No forecast is drawn at once: Phase 1's horizon is still five days before a race years
        away.
      - `#d1-calendar`, after the call is down: a new calendar, a picture with no text, round 1 at Suzuka
        International Racing Course; then step 9's calendar deleted.
    - **Log:**
      ```
      <you> | /round amend | Success
        round 1 in **Division 1**
        track: Suzuka International Racing Course (was Silverstone Circuit)
      ```
      and any notice block for the calendar, and no further line: the call's take-down, the
      forecast's deletion and the notice write none.

18. **Do:** `/test-mode advance`

    **Expect:** Phase 1 again, now for the new circuit.
    - **Reply:** ``⏩ **Phase 1** for **Division 1** — **Suzuka International Racing Course** is on the change queue: its forecast goes to the forecast channel and its calculation to the log channel as soon as the queue reaches it.`` Then, once the picture is up, any notices section.
    - **Posts** (`#d1-weather`): `<@&<Division 1 role id>>` with the Phase 1 picture, headed
      `Initial chance of rain`, the track `Suzuka International Racing Course`, and the flag of
      Japan where `resources/league/flags/` holds it, else the packaged fallback flag; then the
      notice of step 17 deleted, its updated forecast being up.
    - **Log:** as `08-full-season.md` step 4, with `track: Suzuka International Racing Course`; and
      `📋 **Phase 1 Calculation Log** | Round 1 in **Division 1** | Suzuka International Racing Course`
      with its JSON, the two in either order, `"track": "Suzuka International Racing Course"`, `"mu": 0.25, "sigma": 0.07`:
      the new circuit's parameters, not Silverstone's.

19. **Do:** `/test-mode advance`

    **Expect:** the call, posted afresh for the new circuit.
    - **Reply:** `📨 The **RSVP notice** for **Division 1** — **Round 1** (**Suzuka International Racing Course**) is on the change queue: it goes to the RSVP channel as soon as the queue reaches it.` Then, once the picture is up, any notices section.
    - **Log:** as `08-full-season.md` step 5.
    - **Posts** (`#d1-rsvp`): `<@&<Division 1 role id>>`, the check-in picture of the
      `Japanese Grand Prix`, the embed titled `Season 1 Round 1 — Suzuka International Racing Course`
      with `📍 Location` `Suzuka International Racing Course` and the same `📅 Date`, and the three
      buttons.
    - **The answers of step 15 are carried over:** `(✅)` beside Adam Archer, `(❌)` beside Bruno
      Bianchi, `(❓)` beside Carlos Cortes, and `()` beside every other driver, as step 15
      recorded. Step 22's record of the check-in reads the same answers.
    - **Log:** any notice block for the check-in picture.

---

## Part E — Cancelling rounds

Division 2's round 3, which nothing has touched, is cancelled first; then Division 1's round 1,
whose forecast and call are out. The bot announces nothing of its own, and the calendar is reposted
with the round covered. No round having been raced, the division's opening classification and
opening attendance sheet are posted again too, the round's heading veiled. Each enabled module tells
a round called off in its own channel, silently and mentioning nobody, at the moment its own post
would have come: the check-in notice at the call's, the forecast note at Phase 1's, or a mystery
round's notice's, and the results and standings notes at the round's own time. A post already out is
replaced at once: the call taken down and the check-in notice posted, the forecasts deleted and the
forecast note posted, and where the round's time has passed, the results and standings notes posted.
Under test mode the later notices come out through `/test-mode advance` in their turn (core
specification [COR-CAN-026]).

### A round nothing has touched

20. **Do:** `/round cancel division_name:Division 2 round_number:3`, then press
    `🗑️ Cancel round 3` on its panel.

    **Expect:**
    - **Panel:** a question, seen by you alone, naming round 3 of **Division 2**, ending `**This cannot be undone.**`,
      with the buttons `🗑️ Cancel round 3` and `Keep it`; it lapses after two minutes.
    - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
    - **Reply:** `✅ Round **3** in **Division 2** cancelled.`, and any notices section for the
      sheet, the two standings tables and the calendar.
    - **Posts:**
      - `#d2-calendar`: a new calendar, a picture with no text, round 3 drawn dimmed
        under its cancellation overlay, `CANCELLED` across it in red; then step 7's calendar deleted.
      - `#d2-attendance`: the opening attendance sheet again, no round of Division 2 having been
        scored: every racing driver on zero as at the base's approval, the **heading of round 3
        veiled**, a dark panel with a red cross over its number and flag; then the approval's sheet
        deleted.
      - `#d2-standings`: the opening classification again, no round of Division 2 having been
        raced: drivers then teams, all on zero as at the base's approval, the heading of round 3
        veiled in both in the same way; then the approval's two pictures deleted.
      - Nothing in `#d2-rsvp`, `#d2-weather` or `#d2-results`, and no notice in `#d2-standings`: no
        call, forecast or result was out for the round, and its start is years away. Its check-in
        call, Phase 1 and start keep their timers to carry the three notices at their own moments;
        Division 2 is cancelled in Part F before any of them comes up, and they are removed with it.
    - **Log:**
      ```
      <you> | /round cancel | Success
        division: Division 2
        round: 3
      ```
      with nothing beneath: no call was posted, so there is no check-in to record. Any notice
      blocks for the pictures.

21. **A repeat.** **Do** step 20's command again: `/round cancel division_name:Division 2 round_number:3`

    **Expect:**
    - **Reply:** `❌ Round 3 in **Division 2** is already cancelled.`
    - **Log:** ``⛔ `/round cancel` refused for <you> — Round 3 in **Division 2** is already cancelled.``
    - Nothing posted.

### A round whose forecast and call are out

22. **Do:** `/round cancel division_name:Division 1 round_number:1`, then press
    `🗑️ Cancel round 1` on its panel.

    **Expect:**
    - **Panel:** as step 20, naming round 1 of **Division 1**.
    - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
    - **Reply:** `✅ Round **1** in **Division 1** cancelled.`, and any notices section for the
      sheet, the two standings tables and the calendar; last, after a blank line, or in a message of
      its own where the reply is too long for one:
      `✅ Saved, and the cancellation note of round 1 in **Division 1** is posted.`
    - **Posts:**
      - `#d1-rsvp`: the notice, silently, mentioning nobody, the call standing:
        ```
        📢 **Round 1 Cancelled: Division 1**
        Round 1 (Suzuka International Racing Course) has been cancelled. There is no check-in to answer for it, and nobody is charged for it.
        ```
        then the call of step 19 deleted, with its picture.
      - `#d1-weather`: the note, silently, mentioning nobody, the Phase 1 forecast standing:
        ```
        📢 **Round 1 Cancelled: Division 1**
        Round 1 (Suzuka International Racing Course) has been cancelled. No weather forecast will be posted for it.
        ```
        then the Phase 1 forecast of step 18 deleted, with its picture. No invalidation notice is
        left in the channel: step 18 deleted it.
      - `#d1-attendance`: the opening attendance sheet again, every racing driver on zero, the
        heading of round 1 veiled as step 20 describes; then the sheet of the base's approval
        deleted.
      - `#d1-standings`: the opening classification again, drivers then teams, all on zero, the
        heading of round 1 veiled in both; then the approval's two pictures deleted.
      - No notice in `#d1-results` or `#d1-standings` yet: the round's start is years away, and
        its notes wait for it (step 23).
      - `#d1-calendar`: a new calendar, round 1 covered by its cancellation overlay; then step
        17's calendar deleted.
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
      No `reserves:` line: the deadline never ran. Any notice blocks for the pictures.

23. **Do:** `/test-mode advance`

    **Expect:** Division 1's round 1, called off at step 22, comes first: its check-in notice and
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

24. **Do:** `/test-mode advance` twice, waiting for each step's posts before the next: Division 2's
    Phase 1 forecast in `#d2-weather`, then its check-in call in `#d2-rsvp`, for Autodromo
    Nazionale Monza. The next step is Division 2's: nothing of Division 1's round 1 is owed any
    longer.

---

## Part F — Cancelling a division

Division 2 is cancelled last, with its round 1's forecast and call out and its round 3 already
called off, its three notices still waiting on their timers. Division 1 runs on, so the season
stays ongoing.

25. **Do:** `/division cancel name:Division 2`, then press `🗑️ Cancel the division` on its
    panel.

    **Expect:**
    - **Panel:** a question, seen by you alone, naming **Division 2** and what its cancellation does, ending `**This cannot be undone.**`,
      with the buttons `🗑️ Cancel the division` and `Keep it`; it lapses after two minutes.
    - **The panel**, once pressed, closes reading `✅ Confirmed. The outcome follows.`
    - **Reply:** `✅ Division **Division 2** cancelled.`, and any notices section for the sheet,
      the two standings tables and the calendar; last, after a blank line, or in a message of its own
      where the reply is too long for one:
      `✅ Saved, and the division cancellation note of **Division 2** is posted.`
    - **Posts:**
      - `#d2-rsvp`: the notice, mentioning the division role:
        ```
        <@&<Division 2 role id>>
        📢 **Division Cancelled: Division 2**
        This division has been cancelled. There are no further check-ins to answer.
        ```
        then the call of step 24 deleted, with its picture.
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
        then the Phase 1 forecast of step 24 deleted, with its picture.
      - `#d2-calendar`: a new calendar with rounds 1 and 2 covered by the cancellation overlay as
        well as round 3; then step 20's calendar deleted.
      - `#d2-attendance`: the opening attendance sheet again, the headings of rounds 1 and 2 veiled
        as well as round 3's; then step 20's sheet deleted.
      - `#d2-standings`: the opening classification again, drivers then teams, the headings of all
        three rounds veiled in both; then step 20's two pictures deleted. No notice.
      - One notice per channel: the division is told once, and round 3, called off at step 20,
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
      records nothing. Any notice blocks for the pictures.
    - Nothing else: Division 1 is still running, so the season is not wound down and stays
      ongoing.

26. **Do:** `/season status`

    **Expect:**
    - **Reply:** Division 1's round 1 is one line, `🚫 called off`, its number kept and its next
      round the mystery round; Division 2 is marked cancelled, every round of it called off:
      ```
      **Division 1** — ➡️ Next round: Round 2 · Mystery · <t:R>

      **Round 1** · Suzuka International Racing Course · 🚫 called off
        (Rounds 2 and 3 as at step 8)

      **Division 2** ~~[CANCELLED]~~ — ➡️ Next round: None remaining

      **Round 1** · Autodromo Nazionale Monza · 🚫 called off

      **Round 2** · Circuit de Spa-Francorchamps · 🚫 called off

      **Round 3** · Circuit Zandvoort · 🚫 called off
      ```
      The division's cancellation cancelled each of its rounds, and nothing reads `no timer`.
    - **Log:** nothing; it is a view.

27. **Do:** `/test-mode advance`

    **Expect:** Division 1's mystery round, round 2 since step 5; nothing of Division 2, nor of
    Division 1's round 1, whose notes went out at step 23.
    - **Reply:** ``🔮 The **Mystery Round notice** for **Division 1** — **Round 2** is on the change queue: it goes to the division forecast channel as soon as the queue reaches it.`` Then, once the picture is up, any notices section.
    - **Posts** (`#d1-weather`): the mystery notice, silently, a picture with no text, as
      `08-full-season.md` step 62.
    - **Log:**
      ```
      <you> | /test-mode advance | Success
        phase: Mystery Round notice
        division: Division 1
        round: 2
      ```

Season #1 is still ongoing in test mode: Division 1 holds rounds 2 and 3, Division 2 is
cancelled.
