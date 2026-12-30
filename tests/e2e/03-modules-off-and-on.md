# 03 — Modules off and on

Restores the base and switches the modules off and on: `/module disable` of weather, attendance,
images and results part-way through the running Season #1, what each does to the scheduled work,
the posts and the forecasts, read through `/season status` and `/test-mode advance`; and, once the season is cancelled, `/module enable` of each again,
the dependency between attendance and results both ways, and the signup module, which a running
season fixes. What each module kept is then read back. Read [the README](README.md) first for the step format and how to report
a failure, and run [`00-base.md`](00-base.md) first: this spec reuses its **Fixture** throughout,
every name, value and driver, and its conventions.

Its script, `tools/e2e/specs/spec_03_modules_off_and_on.py`, runs these steps by itself, by the same numbers: change the two
together.

## Where this spec goes, and why

**No module may be switched on once a season's placements are confirmed**, and the signup
module may be neither switched on nor off from the confirmation of a season's configuration to
its end (`ModuleCog._refuse_module_change`). So the running base shows only the switching off, and
what switching back on restores is shown once `/season cancel` has ended the season (Part G), which
keeps the saved backup.

**Never turn test mode off with `/test-mode toggle` while this spec runs, and never
`/season complete`:** either deletes the saved backup, lock and all.

**Not covered:** the refusal of every `/module disable` while a season is in Pending completion
(`FROZEN_FOR_COMPLETION_REFUSAL`), which means running every round of the season to its end.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Reply:** is the outcome of the change; `<you>` in a log line is your display name and
mention.

**A refusal** is answered to you alone, and writes one line to `#bot-log`:

```
⛔ <what> refused for <you> — <reason>
```

`<what>` is the command in backticks (`` `/module disable` ``, without its option) and `<reason>`
the reply's first line without the mark it opens with (`❌`, `⛔`, `⚠️` or `ℹ️`). A step writes
**Log:** with the whole line.

**A view records nothing:** `/weather config view`, `/attendance config show`,
`/images config view`, `/signup config view`, `/results config list` and `/season status` write
no line, and a view refused because its module is off writes none either (`changes_nothing`,
`record=False`).

**A step of `/test-mode advance`** writes its line to `#bot-log` as `08-full-season.md` sets out,
and the step itself follows a moment later, as the change queue reaches it.

**A switch's log line** is `<you> | /module <enable or disable> <module> | Success`, one line with
nothing beneath it, as `00-base.md` steps 7 to 11 show. Weather's and attendance's switch-offs in a
running season with something standing add the withdrawal's own line after it (Parts C and D), and
results' switch-off adds lines of its own (Part F).

**The hub.** Each switch asks for the hub's panel to be refreshed. The Fixture sets no hub
channel, so nothing is posted for it.

---

## Part A — Restoring the base

1. **Restore the base**, as [the README](README.md) sets out under "Restoring the base", and
   reload Discord.

---

## Part B — The settings, before anything is switched off

The base left attendance at its packaged values. Two are changed, so that a switch which reset them
would show in Part G.

2. **Do:** `/attendance config no-rsvp-penalty points:2`, then
   `/attendance config autoreserve points:6`.

---

## Part C — Weather off

Switching weather off lowers its flag, then removes the season's four kinds of weather job —
the three phases (a mystery round's notice among them) and the clean-up — and no other: the
round's start and the check-in's jobs belong to modules still on
(`weather/services/module_switch_settings.cancel_all_weather`). Then it withdraws what weather left
standing in the season: each division holding a forecast gets one note in its forecast channel,
posted silently and mentioning nobody, and then every forecast of the season is deleted, each from
the channel it was posted in (`weather/services/forecasts_withdrawn`). Weather cannot be switched
back on while the season runs, so nothing withdrawn comes back.

3. **A forecast first.** **Do:** `/test-mode advance`, and wait for Division 1's Phase 1 picture in
   `#d1-weather`.

4. **Do:** `/module disable module_name:weather`

   **Expect:**
   - **Reply:**
     ```
     ✅ Weather module disabled. All scheduled weather jobs have been cancelled.
     The forecasts still posted will be replaced by a note that they are no longer valid.
     ```
     The second line is there because the Phase 1 forecast of step 3 still stands.
   - **Log**, two lines, the second once the queue has run the withdrawal:
     ```
     <you> | /module disable weather | Success
     ```
     ```
     <you> | /module disable weather | Forecasts withdrawn
     ```
   - **Posts:**
     - `#d1-weather`: the note, silently, mentioning nobody:
       ```
       📢 **Weather Forecasts Withdrawn: Division 1**
       The weather module has been switched off. The forecasts posted here are no longer valid, and no further forecasts will be posted this season.
       ```
       then the Phase 1 forecast of step 3 deleted, with its picture.
     - Nothing in `#d2-weather`: Division 2 had no forecast standing.

5. **Do:** `/season status`

   **Expect:**
   - **Reply:** no `🌦️ Forecasts` line anywhere: weather hands the status nothing
     while it is off. Division 1 reads:
     ```
     **Division 1** — ➡️ Next round: Round 1 · Silverstone Circuit · <t:R>

     **Round 1** · Silverstone Circuit · <t:R>
       📋 Check-in — 💤 not called yet: ⏳ Call due <t:R−5d> · ⏳ Last notice due <t:R−24h> · ⏳ Deadline due <t:R−2h> · ⏳ Clean-up due <t:R+24h>
       🏁 Results — 🔒 not open yet: ⏳ Submission due <t:R>

     **Round 2** · Hungaroring · <t:R>
       (the same two lines, at Round 2's moments)

     **Round 3** · Mystery · <t:R>
       (the same two lines, at Round 3's moments)
     ```
     and Division 2's three rounds likewise, each with the same two lines. No `Phase`,
     `Mystery notice` or forecast `Clean-up` anywhere, Round 1's Phase 1 of step 3 included.
     Each submission still reads ⏳ due at its round's moment: the restore brought its job back,
     and switching weather off removed only weather's.
   - **Log:** nothing; it is a view.

6. **Do:** `/weather channel name:Division 1 channel:#d1-weather`

   **Expect:**
   - **Reply:** `❌ The Weather module is not enabled.`
   - **Log:** ``⛔ `/weather channel` refused for <you> — The Weather module is not enabled.``
     A command that would change something records its refusal.

7. **The advance passes weather by.** **Do:** `/test-mode advance`

   **Expect:** as `08-full-season.md` step 5: the check-in call of Division 1's Round 1, not
   its Phase 2, which is no longer anyone's to post.
   - **Reply:** `📨 The **RSVP notice** for **Division 1** — **Round 1** (**Silverstone Circuit**) is on the change queue: it goes to the RSVP channel as soon as the queue reaches it.` Then, once the picture is up, where it drew with notices, a blank line and the `⚠️ **Image notices**` section, as in `00-base.md` step 33.
   - **Log:**
     ```
     <you> | /test-mode advance | Success
       phase: rsvp_notice
       division: Division 1
       round: 1
     ```
   - **Posts** (`#d1-rsvp`): the call, as `08-full-season.md` step 5 describes it — the role
     mention, the check-in picture, the embed with every driver `()`, and the three buttons.
     Nothing in `#d1-weather`.

---

## Part D — Attendance off

Switching attendance off lowers its flag and keeps its settings and every division's check-in
and attendance channels for when it comes back; it clears only each division's record of its
attendance sheet, which is a message and not a setting (`AttendanceService.switch_off_on`). It
removes no job: the check-in's jobs stay in the scheduler and do nothing when they fire, each
reading the flag first. Then it withdraws the check-in calls left standing in the season: each
division with a call standing gets one note in its check-in channel, posted silently and
mentioning nobody, and then each call is deleted with its last notice and its reserve
announcement, each from the channel it was posted in, its check-in written to the log
(`attendance/services/check_in/check_in_withdrawn`). The answers recorded and each division's
attendance sheet stay. Attendance cannot be switched back on while the season runs, so no call
comes back.

8. **Do:** `/module disable module_name:attendance`

   **Expect:**
   - **Reply:**
     ```
     ✅ Attendance module disabled.
     The check-in calls still posted will be replaced by a note that they are no longer valid.
     ```
     The second line is there because the call of step 7 still stands.
   - **Log**, two lines, the second once the queue has run the withdrawal, with the check-in of
     the call it took down beneath it, read before the call came down:
     ```
     <you> | /module disable attendance | Success
     ```
     ```
     <you> | /module disable attendance | Check-in calls withdrawn
       check-in, Division 1, Round 1 (Silverstone Circuit):
         accepted: none
         tentative: none
         declined: none
         no answer: <@9000000000000000001> (Adam Archer), <@9000000000000000002> (Bruno Bianchi), … , <@9000000000000000024> (Xavier Xu)
     ```
     `no answer` names all twenty-four drivers of Division 1, both reserves included, by ID:
     nobody answered. No `reserves:` line: the deadline never ran.
   - **Posts:**
     - `#d1-rsvp`: the note, silently, mentioning nobody:
       ```
       📢 **Check-in Closed: Division 1**
       The attendance module has been switched off. The check-in calls posted here are no longer valid: there is nothing further to answer this season, and no further attendance points will be charged.
       ```
       then the call of step 7 deleted, with its picture. It had no last notice and no reserve
       announcement to take down with it.
     - Nothing in `#d2-rsvp`: Division 2 had no call standing.
     - Each division's attendance sheet stays in its `#dN-attendance`.

---

## Part E — Images off

Switching the image module off lowers its flag and deletes nothing: every output keeps its toggle,
and each posting is made as text until the module is back. No picture already posted is touched.

9. **Do:** `/module disable module_name:images`

   **Expect:**
   - **Reply:**
     ```
     ✅ Image module disabled. Every aspect reverts to text output.
     Your configuration is kept — re-enabling restores it exactly.
     ```
   - **Log:** `<you> | /module disable images | Success`
   - **Posts:** none.

10. **A calendar, as text.** **Do:** `/division calendar-sync name:Division 1`

    **Expect:**
    - **Reply:** `✅ Calendar for **Division 1** reposted as text.` No notices section: nothing was
      drawn.
    - **Posts** (`#d1-calendar`): a text message, no picture:
      ```
      📅 **Division 1 — Race Calendar**
      Round 1: Silverstone Circuit — <t:<unix time: 2035-03-01 20:00 UTC>:F>
      Round 2: Hungaroring — <t:<unix time: 2035-03-08 20:00 UTC>:F>
      Round 3: Mystery — <t:<unix time: 2035-03-15 20:00 UTC>:F>
      ```
      Discord shows each timestamp in your own time zone. Then the calendar picture posted at the
      base's approval is deleted: the new posting goes up first, the old one comes down after it.
    - **Log:**
      ```
      <you> | /division calendar-sync | Success
        division: Division 1
        posted as: text
      ```

---

## Part F — Results off

Switching Results & Standings off part-way through a season is more than a flag: in one save it
erases the season's results, lowers the flag and closes as final, with no results, every round
waiting on them; then it takes down each result, standings and verdict message and each open
submission channel, one job each (`results_off_change`). None of it can be undone, so it is
confirmed first. The confirmation names what is at stake and only that: a running season's
results, and attendance where attendance is still on. Here it is off (Part D), so only the first
is named, and attendance's cascade is shown in Part G instead. Weather's forecast and attendance's
call are already gone, withdrawn when each module was switched off (Parts C and D).

11. **A round waiting on its results.** **Do:** `/test-mode advance`, and wait for the channel
    `#s1-division-1-r1-results`: nothing of weather or the check-in is left to come before it.
    Paste nothing into it.

12. **Do:** `/module disable module_name:results`

    **Expect:**
    - **Reply**, with two buttons, **🔌 Disable and delete the results** and **Keep it**:
      ```
      ⚠️ **Disabling Results & Standings destroys this season's results.**
      The season is running, and switching the module off does not pause it. If you continue:
      - every classification recorded this season is deleted, and every standing computed from them;
      - every results and standings message already posted is removed from its channel;
      - every penalty and appeal verdict already announced is removed from the verdicts channel, with the banner heading it;
      - every round still waiting on results, report verdicts or appeal verdicts is closed as final with no results;
      - no further results are collected for the rest of the season.
      **None of this can be undone**, and the module cannot be switched back on until the season ends.
      Your points configurations, the season's copy of them, and every division's channels are kept, and so are any auto-sack and auto-reserve announcements in the verdicts channel.
      ```
      No paragraph headed `⚠️ **Attendance goes with it.**`: attendance is already off.
    - **Log:** nothing yet. Nothing is written until the confirmation.

    Then, within two minutes, press **🔌 Disable and delete the results**.

    **Expect:**
    - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
    - **Reply:**
      ```
      ✅ Results & Standings module disabled.
      🗑️ This season's results are gone: 0 session result(s) and 0 standings row(s) deleted, 4 results and standings message(s) and 0 verdict(s) removed, 1 round(s) closed with no results.
      Points configurations, division channels and the standings setting are kept.
      ```
      The four messages are the opening classifications the base's approval posted, drivers' and
      teams' in each division; the round closed is Division 1's Round 1, waiting on the results
      step 11 asked for.
    - **Posts:**
      - `#s1-division-1-r1-results` is deleted.
      - `#d1-standings`, `#d2-standings`: the opening classification, drivers' and teams', deleted.
      - Nothing else. The calendars, lineups and attendance sheets stay, and so do the notes of
        Parts C and D.
    - **Log**, two lines, the second once the take-downs are done:
      ```
      <you> | /module disable results | Success
        season results deleted: 0 session results, 0 standings rows
        rounds closed with no results: 1
        messages to remove: 4 results and standings, 0 verdicts
      ```
      ```
      <you> | /module disable results | Messages removed
        results and standings messages removed: 4
        verdicts removed: 0
      ```

13. **A round's start, with results off.** **Do:** `/test-mode advance`

    **Expect:** the start of Division 2's Round 1, the first round still to run by its race time.
    A round's start is still armed with results off, its one way off Not run, and the advance
    offers it as it would with results on.
    - **Reply:** `⏩ The start of **Division 2** — **Round 1** (**Autodromo Nazionale Monza**) is on the change queue: with results off, the round closes as final as soon as the queue reaches it.`
    - **Log:**
      ```
      <you> | /test-mode advance | Success
        phase: round start (on the change queue)
        division: Division 2
        round: Round 1
      ```
    - **Posts:** none. No submission channel is made, and nothing goes to `#d2-results` or
      `#d2-standings`: results is off. Division 2's Round 1 is final, and `/season status` now
      reads its `🏁 Round start — ✅ Start done` and names Round 2 as Division 2's next round.

---

## Part G — Ending the season, and back on

14. **Do:** `/season cancel`, press `🗑️ Cancel the season` on its panel, and **reload Discord** once
    you have read the reply.

    **Expect**, the modules being off, less than `07-endings-and-a-new-league.md` step 2 shows:
    - **Posts:** no `📢 **Season Cancelled**` notice in any `#dN-rsvp`, `#dN-weather` or
      `#dN-results`, each being its module's; and each `#dN-calendar` holds its calendar as text,
      Round 1 not struck through, being final, and Rounds 2 and 3 struck through and marked
      `— Cancelled`.

### Back on, with no season live

No season is live, so every module may be switched on and off. Each switch-on first checks the
channels its module kept for the live season's divisions, naming one gone or taken by another
setting; with no season live there are none to check, so none is named. Signup's switch-on
checks its one channel, `#signup`, whatever the season (`signup/services/channel_uses.py`); it
is still on the server and no other setting took it, so it is not named either.

15. **Attendance needs results.** **Do:** `/module enable module_name:attendance`

    **Expect:**
    - **Reply:** `❌ The Attendance module requires the Results & Standings module to be enabled first.`
    - **Log:** ``⛔ `/module enable` refused for <you> — The Attendance module requires the Results & Standings module to be enabled first.``

16. **Do**, one after another:

    ```
    /module enable module_name:results
    /module enable module_name:attendance
    /module enable module_name:weather
    /module enable module_name:images
    ```

    **Expect:**
    - **Reply**, for the first three, `✅ <Module> module enabled.`; for images:
      ``✅ Image module enabled. Your configuration is kept as it stood, each output aspect on or off as you left it — `/images config view` shows which are on.``
    - **Log**, for each: `<you> | /module enable <module> | Success`

17. **What was kept.** **Do:** `/attendance config show`, then `/images config view`, then
    `/results config list scope:Server`.

    **Expect:**
    - the first: No-RSVP **2**, Absent penalty **1**, No-show **1**, Auto-reserve threshold **6**,
      as step 2 set them. The packaged values (No-RSVP **1**, auto-reserve **disabled**) mean the
      switch reset them: a failure;
    - the second: the nine outputs each `✅`, none with a reason, as `00-base.md` step 13 left them;
    - the third: `Half Points` and `Standard`, `2 configurations.`

### Attendance goes down with results

18. **Do:** `/module disable module_name:results`

    **Expect:**
    - **Reply**, with two buttons, **🔌 Disable both** and **Keep it**:
      ```
      ⚠️ **Attendance goes with it.** Attendance depends on Results & Standings and cannot run alone. If you continue:
      - every check-in call, last notice and deadline still to come will stop;
      - every check-in call still posted is replaced by a note that it is no longer valid;
      - Attendance cannot be switched back on once a season's placements are confirmed.
      Its settings and every division's check-in and attendance channels are kept for when it is switched back on; any channel deleted or put to another use meanwhile will be named, for you to set again.
      ```
      No paragraph about destroying the season's results: no season is running.
    - **Log:** nothing yet.

    Then, within two minutes, press **🔌 Disable both**.

    **Expect:**
    - **The question** is replaced by `✅ Confirmed. The outcome follows.`, with no buttons left.
    - **Reply:**
      ```
      ✅ Results & Standings module disabled.
      ✅ Attendance module disabled with it. Its settings and its per-division check-in and attendance channels are kept.
      ```
      No `🗑️` line: with no season live there are no results to erase.
    - **Log:** two lines, results' and then attendance's:
      ```
      <you> | /module disable results | Success
      ```
      ```
      <you> | /module disable attendance | Success
      ```
      No `Messages removed` line: there was nothing to take down.
    - **Posts:** none.

19. **Do:** `/module enable module_name:results`, then `/module enable module_name:attendance`, for the
    review of Part H.

### The signup module

20. **A setting to tell by.** **Do:** `/signup time-type`, which makes the time type
    **Short Qualification**.

21. **Do:** `/module disable module_name:signup`

    **Expect:**
    - **Reply:** `✅ Signup module disabled. Its channel, time slots and question settings are kept, and so are the league's base role and driver role. The channel stays hidden as it was; the manager role and the league admin role are no longer given Send Messages there, which switching the module on again gives back.`
    - **Log:** `<you> | /module disable signup | Success`
    - **`#signup`:** the channel stays hidden. Look at the channel's permissions in Discord.
      `@everyone` is still denied View Channel; the bot and `@Members` keep what `/signup channel`
      set (`00-base.md` step 12), `@Members` still unable to send. `@League Manager` and
      `@League Admin` keep View Channel and hold Use Application Commands, and Send Messages is no
      longer allowed to them, neither allowed nor denied.
      Where Discord refuses that, the reply carries a second line,
      ``⚠️ Send Messages could not be taken off the manager role or the league admin role on the signup channel <#<signup id>>: remove it by hand.``
      and the log a second line,
      `<you> | /module disable signup | Send Messages left on the signup channel <#<signup id>>: remove it by hand.`
      The module is off all the same: remove Send Messages from those two roles by hand, and
      step 22 still comes on.

22. **Do:** `/module enable module_name:signup`

    **Expect:**
    - **Reply:** `✅ Signup module enabled.`
    - **Log:** `<you> | /module enable signup | Success`
    - **`#signup`:** the overwrites are back as `/signup channel` set them, `@League Manager` and
      `@League Admin` allowed to send again, but for one thing: those two roles keep the Use
      Application Commands allow step 21 gave them, which `/signup channel` does not set. The bot
      kept its own view through step 21, so the switch-on comes on at the first attempt.

23. **Do:** `/signup config view`

    **Expect:** `Time type` still `**Short Qualification**`, `Channel` <#<signup id>>.

---

## Part H — A configuration review with images off

The nationality switch is not the image module's to govern by its own switch: with the module off,
the review still states it, under its image heading and alone. Season #2 has no points
configuration attached, so the review withholds its question.

24. **Do:** `/season setup game_edition:25`, then `/test-mode toggle`, and **reload Discord** once you
    have read its reply, then `/module disable module_name:images`.

25. **Do:** `/season config-review`

    **Expect:**
    - **Reply:** `✅ Configuration review posted.`
    - **Posts** (`#bot-commands`, public), one message per section, as `00-base.md` step 20 except
      that:
      - the first message is headed `**Configuration Review (Season #2 — F1 25)**`, and under
        `**Modules**` reads
        `  Images: ❌ Disabled — can be switched on only until placements are confirmed`, with no
        note, the other four modules `✅ Enabled` with their usual notes;
      - no message carries the image configuration; in its place, one message reads, whole:
        ```
        **Image output**
          ✅ Nationality switch: on
        ```
        the switch the base left on. A `❌ Nationality switch: off`, or no such message, is a
        failure;
      - then a message reads:
        ```
        ⛔ **The configuration cannot be confirmed yet.**
        - No points configuration is attached to this season — `/results config append`.
        Put these right, then run `/season config-review` again.
        ```
      - no question, and no **✅ Confirm configuration** button. Do not attach a configuration to
        put it right: the review is left unconfirmed.
    - **Log:** nothing: the question is withheld, and only a posted question records
      `<you> | /season config-review | Review posted`.
