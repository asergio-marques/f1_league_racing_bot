# 10 — Signing fake drivers up, and the `/driver` commands

Restores the base and runs the whole of a signup mid-season, as a league would, on fake drivers:
`/signup open` while Season #1 is ongoing; three fake drivers created by name with
`/test-mode roster add`; each signup started with `/signup start` and answered question by
question in the driver's own channel by you, a league admin, standing in for a driver who has no
account; the review panel, with one signup approved, one rejected and one sent back for a
correction and approved once corrected; `/test-mode roster sign-up-bulk`, the quick route; then
`/signup close`, `/driver assign`, a refused `/driver assign-bulk` and the mid-season confirmation of the placements; and last
`/driver sack` and `/driver move` on fake drivers, and a further seat in another division given
two seated drivers mid-season, confirmed at once, by `/driver assign` and `/driver assign-bulk`, and
`/driver nationality` refused while the signup module is on. Every post and line of the signup names a fake
driver by its test name, never by a mention. Read [the README](README.md) first for the step format and how to
report a failure, and run [`00-base.md`](00-base.md) first: this spec reuses its **Fixture**
throughout, every name, value and driver, and its conventions for the acknowledgement and the
log line.

**It ends by restoring the base**, so the next spec finds it as `00-base.md` left it.

## What this spec assumes of the base

`/signup open` is refused without at least one availability slot, and the signup settings are
fixed once a season's configuration is confirmed (`signup_settings.open_to_change`), so the slot
must already be in the base. `/test-mode roster sign-up-bulk` refuses a nationality while the
image module's nationality switch (`/images config nationality-toggle`) is off, and the switch is
fixed from a season's configuration confirmation until that season ends, so the base, which signs
its 45 drivers up with theirs, leaves it on, as a fresh database holds it. Step 5 checks the slot
and the switch; step 11 shows the switch fixed.

The base's one availability slot is `Monday 20:00 UTC` (its Fixture), and it leaves the signup
settings at their defaults, Time Trial and time image required, and the nationality switch on.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Ack:** is the `<doing>` part of the change queue's acknowledgement
(`⏳ <doing>. This message will be updated when it is done; …`), and **Then:** the outcome it is
updated to; `<you>` in a log line is your display name and mention, and `<your name>` your display
name alone.

**A refusal** is answered to you alone and writes one line to `#bot-log`:
``⛔ <what> refused for <you> — <the reply's first line, without its mark>``. `<what>` is the
command in backticks, a form by its title in curly quotes, a button as the step gives it. A step
writes **Reply:** and **Log:** for it. A refusal changes nothing and posts nothing.

**Edits:** is a message the bot posted earlier, which it changes by taking its buttons off.

**Under test mode, `/signup` and `/driver` take a driver as text**, a mention of any account the
driver has held, and offer the server's drivers by name as you type (`signup_test_cog`,
`driver_test_cog`). Type the mention the step gives; picking the name from the list sends the same
mention. A bare ID names no driver.

**The fake drivers of this spec.** `/test-mode roster add` gives a fake driver the next ID after
the highest held (`test_roster_service._next_synthetic_id_on`), and the base's IDs run
to 9000000000000000045, so the three created at step 8 are given the IDs below.
`/test-mode roster sign-up-bulk` writes the IDs its list names.

| ID | Driver | Created by | Becomes |
|---|---|---|---|
| 9000000000000000046 | Wade Walsh | `roster add`, step 8 | approved (step 29); `BRV`, then moved to `CHL`; a further seat in Division 1's `Reserve` (step 50) |
| 9000000000000000047 | Xavi Ximenez | `roster add`, step 8 | rejected (step 32) |
| 9000000000000000048 | Yuri Yashin | `roster add`, step 8 | a correction round, then approved (step 37); `BRV`; a further seat in Division 1's `Reserve` (step 51) |
| 9000000000000000049 | Zeno Zappa | `sign-up-bulk`, step 39 | `CHL`, then sacked |
| 9000000000000000050 | Vito Vargas | `sign-up-bulk`, step 39 | turned down with `/driver reject` |

Division 2 has three racing seats free (`BRV` empty, one in `CHL`) and four drivers are approved,
so one is turned down rather than seated in Reserve: a reserve seat is made on demand, but a third
reserve may outgrow the lineup template's reserve block, which would withhold the confirmation.

**A signup channel** is made for each driver, named from its test name: lower-cased, every
character but a letter, a digit, `_` and `-` made `-`, then `-signup`
(`WizardService._create_wizard_channel`): `#wade-walsh-signup`, `#xavi-ximenez-signup`,
`#yuri-yashin-signup`. It is made in the category of `#signup`, seen by the bot, `@League Manager`
and `@League Admin`; a fake driver has no member to let in.

**You answer for the fake driver** (`signup_views.may_answer`): under test mode a league admin
may press the buttons of a fake driver's wizard, pick from its menu of time slots and type its
answers in its channel. Every line names you as the one who acted, and the driver by its test name
beneath.

- **A typed answer** is marked ⏳ at once; the mark comes off as the next question is posted.
  A typed answer that is taken writes no line and gets no reply. One the wizard turns away is
  answered in the channel with the reason, and writes one line,
  ``⛔ the <step> step of `<driver>`'s signup wizard refused for <you> — <reason>``.
- **A fake driver's preferred teammate is typed.** A real driver picks theirs from a member menu
  above **No Preference** and cannot type there; a fake driver is no member of the server, so its
  wizard asks for the name to be typed (`wizard_service.build_step_view`). This spec covers the
  typed form only.
- **Availability is picked, for a fake driver as for a real one,** from one menu, **Pick your time
  slots**, which takes the pick as it is closed: there is no button to confirm it.
- **A wizard button, or the menu of time slots,** is acknowledged to you alone,
  **Ack:** `Taking a signup answer`, and **Then:** `✅ Your answer has been taken.` The platform,
  driver type, team and teammate buttons and the menu write a line, `<you> | Signup | <answer>`
  with `  driver: <driver>` beneath; No Notes writes none.
- **Every question carries a Cancel Signup button**, those answered by a button or a menu beside
  or beneath their own. This spec never presses it. **A question answered keeps only Cancel
  Signup:** pressing a button takes the other buttons off the question it sat on, picking the time
  slots takes the menu off theirs, and typing a teammate or notes takes the **No Preference** or
  **No Notes** off its question, each as the next question is posted and with no line
  (`wizard_answers.take_answer_buttons`). Where Discord refuses, the answer stands and the log
  holds one line, `<you> | Signup | ⚠️ The answer buttons on
  <driver>'s <step> question in <#channel> could not be removed; a press of one is refused.`;
  this spec does not provoke it.

---

## Part A — Restoring the base

1. **Do:** `/test-mode backup status`

   **Expect:**
   - **Reply:**
     ```
     📦 **Saved backup**
       Taken: <timestamp: when 00-base.md saved the backup>
       Size: <size: as 00-base.md gave it> KB
       Readable: yes
       Locked: locked by `<your display name>` at <when 00-base.md locked it, ISO 8601>
     ```
     A `Readable:` other than `yes`, or the reply
     ``📭 There is no saved backup. Take one with `/test-mode backup save`.``, means the base must
     be built again: run `00-base.md`.
   - **Log:** nothing; it is a view.

2. **Do:** `/test-mode backup restore`

   **Expect:**
   - **Reply**, with two buttons, **♻️ Restore** and **Keep it**:
     ```
     ⚠️ **Restore the backup taken <relative timestamp: when 00-base.md saved the backup>?**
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

5. **Do:** `/signup config view`, then `/signup time-slot list`

   **Expect:**
   - **Reply** to the first, as text, not an embed:
     ```
     **Signup module configuration**

     **Channel and roles**
       Channel: <#<signup id>>
       Base role: <@&<Members role id>>
       Driver role: <@&<Driver role id>>

     **Signups**
       Open: **No**

     **Questions**
       Nationality required: **ON** — `/images config nationality-toggle`
       Time type: **Time Trial**
       Time image required: **ON**
     ```
     (`Nationality required` is the image module's nationality switch, named by the command that
     sets it; the wizard follows it, test mode or not.) The reply is private, so the two roles it
     names ping nobody.
   - **Reply** to the second:
     ```
     **Availability Time Slots**
     #1 — Monday 20:00 UTC
     ```
     and a line for each further slot the base holds. `No availability slots configured.` means
     the base cannot open signups: step 6 will be refused, and `00-base.md` must be corrected.
   - **Log:** nothing; both are views.

---

## Part B — Opening signups mid-season

6. Season #1 is ongoing, so the window opens on it as it runs: the season moves from Ongoing to
   Ongoing, signups open (`season_lifecycle_service.WINDOW_OPENS_FROM`). Test mode opens a window
   as a running league does.

   **Do:** `/signup open track_ids:12`

   **Expect:**
   - **Ack:** `Opening signups`
   - **Then:** `✅ Signups opened. Button posted in <#<signup id>>.`
   - **Posts** (`#signup`): one plain message, no embed, with a **Sign Up** button beneath it,
     pinging `@Members`, its text:
     ```
     **🏁 Driver Signups Are Open!**

     **Available time slots:**
     - Monday 20:00 UTC

     **Tracks:**
     - Silverstone Circuit

     **Time type:** Time Trial
     **Time image proof:** Required
     **Nationality:** Required

     <@&<Members role id>> — click below to sign up!
     ```
     The `🔒 Signups are now closed.` notice the base's close left in `#signup` is deleted once
     the message stands, where an earlier spec has not already taken it down
     (`02-roster-changes.md` step 57 does); a notice already gone is passed over silently.
   - **Log:**
     ```
     <you> | /signup open | Success
       tracks: Silverstone Circuit
     ```

7. **A real member is not let in.** A server under test may hold no real driver.

   **Do:** in `#signup`, press **Sign Up** yourself.

   **Expect:**
   - **Reply:** `⛔ Signups are closed while this server is in test mode. Ask an admin to turn it off.`
   - **Log:** `⛔ the “Sign Up” button refused for <you> — Signups are closed while this server is in test mode. Ask an admin to turn it off.`

---

## Part C — The fake drivers

8. **Do**, once for each name, in this order: `/test-mode roster add driver_name:Wade Walsh`,
   `/test-mode roster add driver_name:Xavi Ximenez`, `/test-mode roster add driver_name:Yuri Yashin`

   **Expect**, for each, `<name>` and `<ID>` being the row's in the table of the conventions:
   - **Ack:** `Adding fake driver **<name>**`
   - **Then:**
     ```
     ✅ Added fake driver **<name>**.
     Mention string (copy-paste into results): `<@<ID>>`
     ```
   - **Log:**
     ```
     <you> | /test-mode roster add | Success
       driver: <name>
     ```
   Each is created at Not Signed Up, with no seat and no nationality: what its signup gives it is
   all it will hold.

---

## Part D — Starting the signups

9. **Do:** `/signup start user:<@9000000000000000046>`

   **Expect:**
   - **Ack:** `Signing up`
   - **Then:** `✅ **Wade Walsh**'s signup channel has been created: <#<wade-walsh-signup id>>`
   - **Posts:** a channel `#wade-walsh-signup`, in the category of `#signup`, holding the welcome,
     with a **Cancel Signup** button:
     ```
     Welcome to the signup wizard, **Wade Walsh**!
     **Step 1 — Nationality**
     Enter your nationality (e.g. `British`) or country name (e.g. `United Kingdom`), or type `other`.
     ```
     Nobody is mentioned.
   - **Log:**
     ```
     <you> | Signup | Started
       driver: Wade Walsh
     ```

10. **Do:** `/signup start user:<@9000000000000000047>`

    **Expect:** as step 9, with `Xavi Ximenez` and `#xavi-ximenez-signup`: its welcome names
    **Xavi Ximenez** and asks **Step 1 — Nationality**.

11. **The nationality switch, refused.** Whether the wizard asks a nationality is the image
    module's nationality switch, test mode or not; the wizard reads it as a driver's channel is
    made, keeping it for the whole signup (`wizard_changes.start_change`, `create_channel`). It is
    fixed from Season #1's configuration confirmation until the season ends, so that every driver
    signing up in the season is asked the same questions.

    **Do:** `/images config nationality-toggle enable:False`

    **Expect:**
    - **Reply:** ``❌ The nationality switch is fixed for Season 1 now that its configuration has been confirmed. `/images config nationality-toggle` is available again once the season has ended, or while a new season is in configuration.``
    - **Log:** ``⛔ `/images config nationality-toggle` refused for <you> — The nationality switch is fixed for Season 1 now that its configuration has been confirmed. `/images config nationality-toggle` is available again once the season has ended, or while a new season is in configuration.``

12. **Do:** `/signup start user:<@9000000000000000048>`

    **Expect:** as step 9, with `Yuri Yashin` and `#yuri-yashin-signup`: its welcome names
    **Yuri Yashin** and asks **Step 1 — Nationality**, the switch having stayed on.

13. **Every wizard asks the same.** **Do:** look at the welcome in each of `#wade-walsh-signup`,
    `#xavi-ximenez-signup` and `#yuri-yashin-signup`.

    **Expect:** each asks **Step 1 — Nationality**. The switch stays fixed until Season #1 ends,
    whether or not the window is open.

14. **Refusals.** **Do**, one after another:
    1. `/signup start user:<@9000000000000000046>` — Wade Walsh, already signing up;
    2. `/signup start user:<@9000000000000000001>` — Adam Archer, seated in the base;
    3. `/signup start user:<@<your own Discord ID>>` — a real member, with no driver profile.

    **Expect:**
    1. - **Reply:** `⛔ **Wade Walsh** already has a signup in progress.`
       - **Log:** ``⛔ `/signup start` refused for <you> — **Wade Walsh** already has a signup in progress.``
    2. - **Reply:** `⛔ **Adam Archer**'s signup has already been approved.`
       - **Log:** ``⛔ `/signup start` refused for <you> — **Adam Archer**'s signup has already been approved.``
    3. - **Reply:** ``⛔ No driver found for `<@<your own Discord ID>>`. Give a mention of any account the driver has held.``
       - **Log:** ``⛔ `/signup start` refused for <you> — No driver found for `<@<your own Discord ID>>`. Give a mention of any account the driver has held.``

    A real member is never signed up this way. `/signup start` refuses a real driver by name
    (``⛔ **`<name>`** is a real driver: only a fake driver is signed up this way. …``), but a server
    in test mode holds no real driver to name, so a real member's mention finds no driver at all.

---

## Part E — Wade Walsh's wizard, question by question

Every answer in this part is given in `#wade-walsh-signup`, as you.

15. **A refused answer.** **Do:** type `Martian`

    **Expect:**
    - **Posts** (`#wade-walsh-signup`):
      ``❌ Invalid nationality. Please enter your full nationality (e.g. `British`) or country name (e.g. `United Kingdom`), or type `other`.``
      The question stands; `Martian` keeps its message, its ⏳ taken off.
    - **Log:** ``⛔ the Nationality step of `Wade Walsh`'s signup wizard refused for <you> — Invalid nationality. Please enter your full nationality (e.g. `British`) or country name (e.g. `United Kingdom`), or type `other`.``

16. **Do:** type `British`

    **Expect:**
    - **Posts**, with the four platform buttons and **Cancel Signup**:
      ```
      **Step 2 — Platform**
      Select your platform using the buttons below.
      ```
    - **Log:** nothing.

17. **Do:** press **Steam**.

    **Expect:**
    - **Ack:** `Taking a signup answer`; **Then:** `✅ Your answer has been taken.`
    - **Posts**, with **Cancel Signup**:
      ```
      **Step 3 — Platform ID**
      Enter your platform username / gamertag.
      ```
    - **Edits** step 16's question: it keeps only **Cancel Signup**, the four platform buttons
      gone.
    - **Log:**
      ```
      <you> | Signup | Platform: Steam
        driver: Wade Walsh
      ```

18. **Do:** type `WadeW`

    **Expect:**
    - **Posts**, with the menu **Pick your time slots** above **Cancel Signup**:
      ```
      **Step 4 — Availability**
      Pick every time slot you can attend from the menu below.
      ```
      The text names no slot. The menu, opened, lists `Monday 20:00 UTC`, with no number, and each
      further slot the base holds, in chronological order.
    - **Log:** nothing.

19. **Do:** open the menu, pick `Monday 20:00 UTC` and close it.

    **Expect:**
    - **Ack:** `Taking a signup answer`; **Then:** `✅ Your answer has been taken.`
    - **Posts**, with two buttons **Full-Time Driver** and **Reserve Driver**, and **Cancel Signup**:
      ```
      **Step 5 — Driver Type**
      Select your driver type using the buttons below.
      ```
    - **Edits** step 18's question: it keeps only **Cancel Signup**, the menu gone.
    - **Log:**
      ```
      <you> | Signup | Availability: Monday 20:00 UTC
        driver: Wade Walsh
      ```

20. **Do:** press **Full-Time Driver**.

    **Expect:**
    - **Ack:** `Taking a signup answer`; **Then:** `✅ Your answer has been taken.`
    - **Posts**, with a button for each of the eleven racing teams by full name (no Reserve),
      **No Preference** and **Cancel Signup**:
      ```
      **Step 6 — 1st Preferred Team**
      Select your 1st preferred team, or press **No Preference** to skip.
      ```
    - **Edits** step 19's question: it keeps only **Cancel Signup**.
    - **Log:**
      ```
      <you> | Signup | Driver type: Full-Time Driver
        driver: Wade Walsh
      ```

21. **Do:** press **Bravo Motorsport**.

    **Expect:**
    - **Ack:** `Taking a signup answer`; **Then:** `✅ Your answer has been taken.`
    - **Posts**, with the ten teams left, **No Preference** and **Cancel Signup**:
      ```
      **Step 6 — 2nd Preferred Team** *(so far: Bravo Motorsport)*
      Select your 2nd preferred team, or press **No Preference** to finish.
      ```
    - **Edits** step 20's question: it keeps only **Cancel Signup**.
    - **Log:**
      ```
      <you> | Signup | Preferred team: Bravo Motorsport
        driver: Wade Walsh
      ```

22. **Do:** press **No Preference** on the question step 21 posted.

    **Expect:**
    - **Ack:** `Taking a signup answer`; **Then:** `✅ Your answer has been taken.`
    - **Posts**, with **No Preference** and **Cancel Signup**:
      ```
      **Step 7 — Preferred Teammate**
      Enter your preferred teammate's username, or press **No Preference**.
      ```
    - **Edits** step 21's question: it keeps only **Cancel Signup**.
    - **Log:** the line names the pick kept:
      ```
      <you> | Signup | Preferred teams: Bravo Motorsport
        driver: Wade Walsh
      ```

23. **Do:** press **No Preference**.

    **Expect:**
    - **Ack:** `Taking a signup answer`; **Then:** `✅ Your answer has been taken.`
    - **Posts**, with **Cancel Signup**:
      ```
      **Step 8 — Time Trial (1/1: Silverstone Circuit)**
      Enter your time in `M:ss.mmm` format (e.g. `1:23.456`). **(attach screenshot)**
      ```
    - **Edits** step 22's question: it keeps only **Cancel Signup**.
    - **Log:**
      ```
      <you> | Signup | Preferred teammate: no preference
        driver: Wade Walsh
      ```

24. **A time with no screenshot.** **Do:** type `1:27.456`, attaching nothing.

    **Expect:**
    - **Posts:** `❌ A screenshot of your lap time is required. Please attach an image along with your time.`
    - **Log:** ``⛔ the Lap Times step of `Wade Walsh`'s signup wizard refused for <you> — A screenshot of your lap time is required. Please attach an image along with your time.``

25. **Do:** type `1:27.456`, attaching any image.

    **Expect:**
    - **Posts**, with **No Notes** and **Cancel Signup**:
      ```
      **Step 9 — Additional Notes**
      Press **No Notes** or type any extra notes (max 50 chars).
      ```
    - **Log:** nothing.

26. **The last answer.** **Do:** type `Prefers evening races`

    **Expect:** the signup is submitted, and the review panel is posted where the driver answered.
    Step 25's question keeps only **Cancel Signup**, its **No Notes** taken off, and writes no line.
    - **Posts** (`#wade-walsh-signup`), with three buttons **Approve**, **Request Changes** and
      **Reject**, mentioning nobody:
      ```
      **📋 Signup Review**
      **Driver:** `Wade Walsh`
      **Display name:** `Wade Walsh`
      **Nationality:** British
      **Platform:** Steam
      **Platform ID:** `WadeW`
      **Availability:** Monday 20:00 UTC
      **Driver type:** Full-Time Driver
      **Preferred teams:** Bravo Motorsport
      **Preferred teammate:** No Preference
      **Lap times:**
        - Silverstone Circuit: `1:27.456`
      **Notes:** Prefers evening races

      Please wait for an admin to validate your signup.
      ```
      The ⏳ comes off `Prefers evening races` once the panel stands.
    - **Log:**
      ```
      <you> | Signup | Submitted
        driver: Wade Walsh
      ```

---

## Part F — Xavi Ximenez's and Yuri Yashin's wizards

27. **Do**, in `#xavi-ximenez-signup`, one answer at a time, each once the question before it has
    been asked:

    | Question | Answer |
    |---|---|
    | Step 1 — Nationality | type `Spanish` |
    | Step 2 — Platform | press **EA** |
    | Step 3 — Platform ID | type `XaviX` |
    | Step 4 — Availability | pick `Monday 20:00 UTC` from the menu |
    | Step 5 — Driver Type | press **Reserve Driver** |
    | Step 6 — Preferred Teammate | type `Wade Walsh` |
    | Step 7 — Time Trial (1/1: Silverstone Circuit) | type `1:28.000`, attaching an image |
    | Step 8 — Additional Notes | press **No Notes** |

    **Expect:** the questions as in Part E, in that order, each answered one keeping only **Cancel
    Signup** (the typed teammate's **No Preference** and the **No Notes** of the last included).
    **A reserve is asked no team:** **Step 6 — Preferred Teammate** follows **Reserve Driver** at
    once, the questions numbered on without a gap (`wizard_service.is_asked`). The log lines,
    each with `  driver: Xavi Ximenez` beneath: `<you> | Signup | Platform: EA`,
    `<you> | Signup | Availability: Monday 20:00 UTC`,
    `<you> | Signup | Driver type: Reserve Driver`, and once the last answer is in,
    `<you> | Signup | Submitted`; No Notes writes none. Then the panel, in `#xavi-ximenez-signup`:
    ```
    **📋 Signup Review**
    **Driver:** `Xavi Ximenez`
    **Display name:** `Xavi Ximenez`
    **Nationality:** Spanish
    **Platform:** EA
    **Platform ID:** `XaviX`
    **Availability:** Monday 20:00 UTC
    **Driver type:** Reserve Driver
    **Preferred teams:** Not collected
    **Preferred teammate:** `Wade Walsh`
    **Lap times:**
      - Silverstone Circuit: `1:28.000`
    **Notes:** None

    Please wait for an admin to validate your signup.
    ```

28. **Do**, in `#yuri-yashin-signup`, one answer at a time, each once the question before it has
    been asked:

    | Question | Answer |
    |---|---|
    | Step 1 — Nationality | type `Japanese` |
    | Step 2 — Platform | press **PlayStation** |
    | Step 3 — Platform ID | type `YuriY` |
    | Step 4 — Availability | pick `Monday 20:00 UTC` from the menu |
    | Step 5 — Driver Type | press **Full-Time Driver** |
    | Step 6 — 1st Preferred Team | press **No Preference** |
    | Step 7 — Preferred Teammate | press **No Preference** |
    | Step 8 — Time Trial (1/1: Silverstone Circuit) | type `1:29.000`, attaching an image |
    | Step 9 — Additional Notes | press **No Notes** |

    **Expect:** the questions as in Part E, each answered one keeping only **Cancel Signup**. The
    log lines, each with `  driver: Yuri Yashin`
    beneath: `<you> | Signup | Platform: PlayStation`,
    `<you> | Signup | Availability: Monday 20:00 UTC`, `<you> | Signup | Driver type: Full-Time Driver`,
    `<you> | Signup | Preferred team: no preference`, `<you> | Signup | Preferred teammate: no preference`,
    then `<you> | Signup | Submitted`. The panel, in `#yuri-yashin-signup`:
    ```
    **📋 Signup Review**
    **Driver:** `Yuri Yashin`
    **Display name:** `Yuri Yashin`
    **Nationality:** Japanese
    **Platform:** PlayStation
    **Platform ID:** `YuriY`
    **Availability:** Monday 20:00 UTC
    **Driver type:** Full-Time Driver
    **Preferred teams:** No Preference
    **Preferred teammate:** No Preference
    **Lap times:**
      - Silverstone Circuit: `1:29.000`
    **Notes:** None

    Please wait for an admin to validate your signup.
    ```

---

## Part G — The review

### Approving

29. **Do:** on Wade Walsh's panel in `#wade-walsh-signup`, press **Approve**.

    **Expect:**
    - **Ack:** `Approving a signup`
    - **Then:** `✅ Signup approved.` and nothing beneath it: a fake driver is granted no role, and
      no note is made of it (`review_changes.approve_change`, `grant_role`).
    - **Posts** (`#wade-walsh-signup`):
      ``✅ Your signup has been approved by **`<your name>`**! You are now an Unassigned driver. This channel will be automatically deleted in 24 hours.``
    - **Roles:** none granted.
    - **Edits** (`#wade-walsh-signup`): every button the bot left in the channel is taken off, the
      panel's **Approve**, **Request Changes** and **Reject** and the **Cancel Signup** on the
      questions among them (`closing_steps._buttons_down`).
    - **Log:**
      ```
      <you> | Signup | Approved
        driver: Wade Walsh
        nationality: British (was not set)
      ```
      and no line reading `The driver role could not be granted: …`, none reading `The buttons
      in … could not all be removed` and none reading `… already gone`.

30. **A second press.** **Do:** look at the panel in `#wade-walsh-signup`, and at step 16's question
    above it.

    **Expect:** neither carries a button, so there is none to press a second time; a press on a
    button a client still shows is refused as `⛔ This signup has already been actioned.`
    (`signup_views`), which this spec cannot provoke.

### Rejecting

31. The reason for a rejection is typed in the driver's channel, not given in a form: the press
    waits five minutes for your next message there (`signup_views._ask_for_reason`).

    **Do:** on Xavi Ximenez's panel in `#xavi-ximenez-signup`, press **Reject**.

    **Expect:**
    - **Reply:** `Please type the reason for rejecting this signup in this channel. Your message will be automatically deleted.`
    - **Log:** ``<you> | the “Reject” button of `Xavi Ximenez`'s signup review | Asked for a reason``

32. **Do:** within five minutes, type in `#xavi-ximenez-signup`: `No free seat for a reserve this season`

    **Expect:**
    - **Ack** (a second private message beneath the press's): `Rejecting a signup`
    - **Then:** `✅ Signup rejected.`
    - **Posts** (`#xavi-ximenez-signup`): your message is deleted, and then:
      ```
      **Xavi Ximenez** ❌ Your signup has been rejected by **`<your name>`**.
      **Reason:** No free seat for a reserve this season
      This channel will be automatically deleted in 24 hours.
      ```
    - **Edits** (`#xavi-ximenez-signup`): the panel and every question lose their buttons, as
      in step 29.
    - **Log:**
      ```
      <you> | Signup | Rejected
        driver: Xavi Ximenez
        reason: No free seat for a reserve this season
      ```
    Xavi Ximenez is back at Not Signed Up.

### A correction round

33. **Do:** on Yuri Yashin's panel in `#yuri-yashin-signup`, press **Request Changes**.

    **Expect:**
    - **Reply:** `Please type the reason for requesting changes in this channel. Your message will be automatically deleted.`
    - **Log:** ``<you> | the “Request Changes” button of `Yuri Yashin`'s signup review | Asked for a reason``

34. **Do:** within five minutes, type in `#yuri-yashin-signup`: `Give your in-game name`

    **Expect:**
    - **Ack:** `Asking for changes to a signup`
    - **Then:** `✅ Correction requested.`
    - **Posts** (`#yuri-yashin-signup`): your message is deleted, and then, with nine buttons
      **Nationality**, **Platform**, **Platform ID**, **Availability**, **Driver Type**,
      **Preferred Teams**, **Preferred Teammate**, **Lap Times** and **Notes**, since Yuri's
      signup was asked a nationality (step 12: the switch stayed on, its flip refused at step 11):
      ```
      **Yuri Yashin** **`<your name>`** has requested a correction.
      Please select the parameter to correct (5-minute window):
      ```
    - **Log:**
      ```
      <you> | Signup | Correction requested
        driver: Yuri Yashin
        reason: Give your in-game name
      ```

35. **Do:** within five minutes of the choices appearing, press **Platform ID**.

    **Expect:**
    - **Ack:** `Choosing what a driver is to correct`
    - **Then:** `✅ Re-collecting **platform id**.`
    - **Posts** (`#yuri-yashin-signup`), with **Cancel Signup**:
      ```
      **Yuri Yashin** Please re-submit your **platform id**:
      **Reason:** Give your in-game name
      **Platform ID**
      Enter your platform username / gamertag.
      ```
    - **Edits** step 34's message: its nine buttons are taken off, as the **Then** is written
      (`review_changes.take_choices_down`); no line.
    - **Log:** ``<you> | the “Platform ID” button of `Yuri Yashin`'s signup review | Correction requested: Platform ID``

36. **Do:** type `YuriY77`

    **Expect:** the correction is the last answer: the signup is submitted again and a fresh panel
    posted.
    - **Posts** (`#yuri-yashin-signup`): the panel of step 28 again, with
      ``**Platform ID:** `YuriY77` `` and every other answer as before, and its three buttons.
    - **Edits** step 28's panel: it loses its three buttons, as the fresh one is posted
      (`wizard_answers.post_panel`). No line, nothing being refused.
    - **Log:**
      ```
      <you> | Signup | Correction submitted: Platform ID
        driver: Yuri Yashin
      ```

37. **Do:** press **Approve** on step 36's panel, the fresh one.

    **Expect:**
    - **Ack:** `Approving a signup`; **Then:** `✅ Signup approved.`
    - **Posts:** the approved notice of step 29, in `#yuri-yashin-signup`, every button in the
      channel taken off as in step 29.
    - **Log:**
      ```
      <you> | Signup | Approved
        driver: Yuri Yashin
        nationality: Japanese (was not set)
      ```

38. **The first panel.** **Do:** look at step 28's panel, the one posted before the correction.

    **Expect:** it carries no button since step 36, so there is none to press. A press on one a
    client still shows is refused, and this spec cannot provoke either refusal: made before step
    37's approval, as
    `⛔ This review panel has been replaced by a newer one below. Nothing was changed.`
    (`signup_views`); made after it, as in step 30, the signup having been actioned.

    Wade Walsh and Yuri Yashin are approved and Unassigned; Xavi Ximenez is Not Signed Up.

---

## Part H — The quick route: `/test-mode roster sign-up-bulk`

39. `sign-up-bulk` creates each driver, records the signup the wizard would have with default
    answers (Steam, its name as platform ID, every slot, Full-Time Driver, no teams, teammate,
    times or notes) and approves it, all in one save, with no channel, panel, role or post
    (`signup/services/fake_signups.py`). It runs only while signups are open.

    **Do:** `/test-mode roster sign-up-bulk`. In the form **Sign up fake drivers**, paste the
    following into **Paste ID,Driver name,Nationality**, and submit.

    ```
    ID,Driver name,Nationality
    9000000000000000049,Zeno Zappa,Italian
    9000000000000000050,Vito Vargas,Brazilian
    ```

    **Expect:**
    - **Ack:** `Signing up 2 fake drivers`
    - **Then:** ``✅ Signed up and approved **2** fake driver(s). Close signups with `/signup close`, then seat each with `/driver assign`.``
    - **Posts:** nothing; no channel is made.
    - **Log:**
      ```
      <you> | /test-mode roster sign-up-bulk | Success
        drivers signed up: 2
      ```

---

## Part I — Closing the window, and placing the drivers

40. Nobody is mid-signup, so the close asks no confirmation. Four approved drivers are not yet
    placed, so the season moves to Ongoing, placements rather than back to Ongoing
    (`season_lifecycle_service.advance_on_window_close_on`).

    **Do:** `/signup close`

    **Expect:**
    - **Ack:** `Closing signups`
    - **Then:** `✅ Signups closed.`
    - **Posts** (`#signup`): the message of step 6 is deleted, with its **Sign Up** button, and
      `🔒 Signups are now closed.` is posted.
    - **Log:**
      ```
      <you> | /signup close | Success
        drivers returned to Not Signed Up: 0
      ```

41. **`sign-up-bulk` refused, signups closed.** **Do:** `/test-mode roster sign-up-bulk`, and
    submit the form with:

    ```
    ID,Driver name,Nationality
    9000000000000000051,Tobias Thorne,German
    ```

    **Expect:**
    - **Reply:**
      ```
      ⛔ The list was not signed up — 1 problem(s). **No drivers were added.**
      - Signups are not open: fake drivers are signed up only while the window is open.
      ```
    - **Log:** `⛔ the “Sign up fake drivers” form refused for <you> — The list was not signed up — 1 problem(s). **No drivers were added.**`

42. **Do**, one after another:
    - `/driver assign user:<@9000000000000000046> division:Division 2 team:BRV`
    - `/driver assign user:<@9000000000000000048> division:Division 2 team:BRV`
    - `/driver assign user:<@9000000000000000049> division:Division 2 team:CHL`

    **Expect**, for each, `<name>`, `<ID>` and `<team>` being the driver's and the team's full
    name (`Bravo Motorsport`, `Bravo Motorsport`, `Charlie GP`):
    - **Ack:** ``Assigning **`<name>`** to **<team>** in **Division 2**``
    - **Then:** ``✅ Assigned **`<name>`** to **<team>** in **Division 2**.``
    - **Posts:** nothing: an unconfirmed placement posts no lineup and grants no role.
    - **Log:**
      ```
      <you> | /driver assign | Success
        user: `<name>` (<@<ID>>)
        team: <team>
        division: Division 2
      ```

43. **`assign-bulk` refused, nothing placed.** Wade Walsh and Yuri Yashin already hold a seat in
    Division 2, so a list placing either there again is refused, each such line named, and no
    driver of the list is placed (`PlacementService.judge_assign_paste_on`).

    **Do:** `/driver assign-bulk`, and submit the form with:

    ```
    <@9000000000000000046>, Division 2, CHL
    <@9000000000000000048>, Division 2, CHL
    ```

    **Expect:**
    - **Reply:**
      ```
      ⛔ The list was not placed — 2 problem(s). **No drivers were placed.**
      - Line 1: Driver is already assigned to a team in **Division 2**.
      - Line 2: Driver is already assigned to a team in **Division 2**.
      ```
    - **Log:**
      ```
      ⛔ `/driver assign-bulk` refused for <you> — The list was not placed — 2 problem(s). **No drivers were placed.**
      Line 1: Driver is already assigned to a team in **Division 2**.
      Line 2: Driver is already assigned to a team in **Division 2**.
      ```
    - **Posts:** nothing. Both drivers keep the seats of step 42.

44. **Do:** `/driver reject user:<@9000000000000000050>`

    **Expect:**
    - **Ack:** ``Turning down **`Vito Vargas`**``
    - **Then:** ``✅ Turned down **`Vito Vargas`**. They are no longer signed up.``
    - **Log:**
      ```
      <you> | /driver reject | Success
        user: `Vito Vargas` (<@9000000000000000050>)
      ```
    Every signup is now settled: three placed, two turned down.

45. **Do:** `/season placements-review`

    **Expect:** the mid-season review, of the placements alone (`SeasonCog._review_mid_season_placements`).
    - **Ack:** `Posting the review of /season placements-review`
    - **Then:** as `00-base.md` step 35: the acknowledgement updated to
      `✅ Placements review posted.`, with an image notices section beneath where a lineup drew
      with notices.
    - **Posts** (`#bot-commands`, public), in this order:
      - `🎨 Drawing the graphics for this review — one moment.`, deleted once the last picture is
        up;
      - the report's title, alone: `**Placements Review (Season #1) — mid-season**`;
      - Division 1's heading alone, `📂 **Division 1** — lineup once confirmed`, and directly under
        it `🏎️ **Lineup**` with a PNG: Division 1's lineup as it stands, which no new driver
        touches, `ALP` holding Adam Archer and Bruno Bianchi, each by name;
      - Division 2's heading alone, `📂 **Division 2** — lineup once confirmed`, and directly under
        it `🏎️ **Lineup**` with a PNG: Division 2's lineup as it will stand, `Bravo Motorsport`
        holding Wade Walsh and Yuri Yashin and `Charlie GP` Aaron Abbott and Zeno Zappa, each by
        name;
      - neither division's lineup as text: no line `  **<shorthand>**: <@<ID>> (<driver>), …`;
      - the drivers to confirm:
        ```
        **Drivers to confirm**
          Wade Walsh → **Bravo Motorsport** in **Division 2**
          Yuri Yashin → **Bravo Motorsport** in **Division 2**
          Zeno Zappa → **Charlie GP** in **Division 2**
        ```
      - last, the question, with a **✅ Confirm placements** button:
        ```
        📋 **Do you confirm these placements?**
        Reviewed by <@<your id>>. Confirmation is open to them or to a league admin for the next 5 minutes. Confirming grants the new drivers their roles and posts each affected lineup.
        ```
    - No line headed `⚠️ **Unsettled signups**`, and no private reply opening
      `⛔ **Every signup must be settled before placements are confirmed.**`.
    - **Log:** `<you> | /season placements-review | Review posted`

46. **Do:** within five minutes, press **✅ Confirm placements**.

    **Expect:**
    - **Ack:** `Confirming season 1's placements`
    - **Then:** `✅ 3 placement(s) confirmed. The season is ongoing again.`
    - **Posts:** every message of step 45 is deleted. `#d2-lineup`: Division 2's lineup as a
      picture, as step 45 drew it, and the lineup the base posted there is deleted. Nothing in
      `#d1-lineup`.
    - **Roles:** none granted: the drivers are fake.
    - **Log:**
      ```
      <you> | /season placements-review | Confirmed
        season: Season #1
        placements: 3
      ```
    Season #1 is ongoing again, and every Division 2 racing seat is taken: `Bravo Motorsport` by
    Wade Walsh and Yuri Yashin, `Charlie GP` by Aaron Abbott and Zeno Zappa.

---

## Part J — The `/driver` commands on fake drivers

47. **A real member's mention.** Under test mode `/driver` takes text, and a real member with no
    driver profile names no driver.

    **Do:** `/driver move user:<@<your own Discord ID>> from_division:Division 2 team:CHL`

    **Expect:**
    - **Reply:** ``⛔ No driver found for `<@<your own Discord ID>>`. Give a mention of any account the driver has held.``
    - **Log:** ``⛔ `/driver move` refused for <you> — No driver found for `<@<your own Discord ID>>`. Give a mention of any account the driver has held.``

48. **Do:** `/driver sack user:<@9000000000000000049>`

    **Expect:**
    - **Ack:** ``Sacking **`Zeno Zappa`**``
    - **Then:** ``✅ **`Zeno Zappa`** has been sacked. All roles and season assignments removed.``
    - **Posts** (`#d2-lineup`): Division 2's lineup again, `Charlie GP` with Aaron Abbott alone,
      and step 46's deleted.
    - **Log:**
      ```
      <you> | /driver sack | Success
        user: `Zeno Zappa` (<@9000000000000000049>)
      ```
    Zeno Zappa is back at Not Signed Up.

49. **Do:** `/driver move user:<@9000000000000000046> from_division:Division 2 team:CHL`

    **Expect:**
    - **Ack:** ``Moving **`Wade Walsh`** to **Charlie GP** in **Division 2**``
    - **Then:** ``✅ Moved **`Wade Walsh`** from **Bravo Motorsport** in **Division 2** to **Charlie GP** in **Division 2**.``
    - **Posts** (`#d2-lineup`): Division 2's lineup once, `Bravo Motorsport` with Yuri Yashin
      alone and `Charlie GP` with Aaron Abbott and Wade Walsh, and step 48's deleted.
    - **Log:**
      ```
      <you> | /driver move | Success
        user: `Wade Walsh` (<@9000000000000000046>)
        from: Bravo Motorsport, Division 2
        to: Charlie GP, Division 2
      ```

50. **A further seat, confirmed at once.** Wade Walsh holds a confirmed seat in Division 2, so
    mid-season he may be given a seat in a division where he holds none, confirmed at once, as a
    move is (`driver_changes.driver_assign_change`). Every racing team of Division 1 is full; the
    Reserve team always has a seat.

    **Do:** `/driver assign user:<@9000000000000000046> division:Division 1 team:Reserve`

    **Expect:**
    - **Ack:** ``Assigning **`Wade Walsh`** to **Reserve** in **Division 1**``
    - **Then:** ``✅ Assigned **`Wade Walsh`** to **Reserve** in **Division 1**, confirmed at once.``
    - **Posts** (`#d1-lineup`): Division 1's lineup, as a picture, Wade Walsh among the reserves
      with Willem Wouters and Xavier Xu, and the lineup the base posted there deleted. Nothing in
      `#d2-lineup`: Wade Walsh keeps his seat at `Charlie GP` in Division 2.
    - **Roles:** none granted: the driver is fake.
    - **Log:**
      ```
      <you> | /driver assign | Success
        user: `Wade Walsh` (<@9000000000000000046>)
        team: Reserve
        division: Division 1
        confirmed at once
      ```

51. **The same from a pasted list.** Yuri Yashin holds a confirmed seat in Division 2, so his line
    is placed as step 50 is, confirmed at once (`driver_assign_bulk_change`).

    **Do:** `/driver assign-bulk`, and submit the form with:

    ```
    <@9000000000000000048>, Division 1, Reserve
    ```

    **Expect:**
    - **Ack:** `Assigning **1** driver(s) from a pasted list`
    - **Then:** `✅ Assigned **1** driver(s), **1** confirmed at once.`
    - **Posts** (`#d1-lineup`): Division 1's lineup once, Yuri Yashin among the reserves with
      Willem Wouters, Xavier Xu and Wade Walsh, and step 50's deleted. Nothing in `#d2-lineup`.
    - **Roles:** none granted: the driver is fake.
    - **Log:**
      ```
      <you> | /driver assign-bulk | Success
        placed: 1
        `Yuri Yashin` (<@9000000000000000048>) → Reserve in Division 1 (confirmed at once)
      ```

52. **A nationality while the signup module is on.** With the signup module on, a driver's
    nationality is the one their approved signup gives: Yuri Yashin's is Japanese, from step 37.
    `/driver nationality` sets one only while the module is off, so it is refused here, a value
    and a clear alike.

    **Do:** `/driver nationality user:<@9000000000000000048> nationality:Italian`

    **Expect:**
    - **Reply:** ``⛔ The signup module is on, so a driver's nationality is the one their approved signup gives. `/driver nationality` sets one only while the signup module is off.``
    - **Log:** ``⛔ `/driver nationality` refused for <you> — The signup module is on, so a driver's nationality is the one their approved signup gives. `/driver nationality` sets one only while the signup module is off.``
    - Nothing is asked of the change queue, and Yuri Yashin still holds Japanese.

---

## Part K — Restoring the base

53. **Do:** steps 1 to 4 again: `/test-mode backup status`, `/test-mode backup restore` and
    **♻️ Restore**, restart the bot and reload Discord.

    **Expect:** as steps 1 to 4: still `Readable: yes` and locked; `Started on a restored
    database.` in the host's log.

54. **Do:** `/signup config view`

    **Expect:** as step 5: `Open: **No**`. The window, the five fake drivers and their
    signups, and every placement of Parts I and J are gone from the bot.

Discord is not restored with the database. Left behind by this spec, for you to delete by hand if
you wish: the channels `#wade-walsh-signup`, `#xavi-ximenez-signup` and `#yuri-yashin-signup`,
whose deletion a day on the restore has taken away with the scheduler's store; the
`🔒 Signups are now closed.` notice of step 40 in `#signup`, which the base does not record; and
the Division 2 lineup of step 49 in `#d2-lineup`, the base's own having been deleted at step 46;
and the Division 1 lineup of step 51 in `#d1-lineup`, the base's own having been deleted at step 50.
A later spec that opens signups, or posts either division's lineup, finds the message the base recorded
gone and carries on (`standing_posts` passes over a message already deleted).

The base is as `00-base.md` left it, its backup still saved and locked.
