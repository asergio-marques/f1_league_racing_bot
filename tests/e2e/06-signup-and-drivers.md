# 06 — Signing fake drivers up, and the `/driver` commands

Restores the base and runs the whole of a signup mid-season, as a league would, on fake drivers:
`/signup open` while Season #1 is ongoing, with a close time armed, moved and cleared; four fake
drivers created by name with `/test-mode roster add`; each signup started with `/signup start`, one
of them cancelled, and the rest answered question by question in the driver's own channel by you, a
league admin, standing in for a driver who has no account; the review panel, with one signup
approved, one rejected and one sent back for a correction and approved once corrected;
`/test-mode roster sign-up-bulk`, the quick route; then `/signup close`, `/driver assign` and the
mid-season confirmation of the placements; and last `/driver sack`, `/driver move` and a
pasted list of further seats, `/driver assign-bulk`. Every post
and line of the signup names a fake driver by its test name, never by a mention. Read
[the README](README.md) first for the step format and how to report a failure, and run
[`00-base.md`](00-base.md) first: this spec reuses its **Fixture** throughout, every name, value and
driver, and its conventions.

Its script, `tools/e2e/specs/spec_06_signup_and_drivers.py`, runs these steps by itself, by the same numbers: change the two
together.

The base's one availability slot is `Monday 20:00 UTC` (its Fixture), and it leaves the signup
settings at their defaults, Time Trial and time image required, and the nationality switch on. All
of them are fixed until Season #1 ends.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Reply:** is the outcome of the change; `<you>` in a log line is your display name and
mention, and `<your name>` your display
name alone.

**A refusal** is answered to you alone and writes one line to `#bot-log`:
``⛔ <what> refused for <you> — <the reply's first line, without its mark>``. `<what>` is the
command in backticks, a form by its title in curly quotes, a button as the step gives it. A step
writes **Reply:** and **Log:** for it. A refusal changes nothing and posts nothing. A list pasted into
a form and refused is logged by its command, and names each of its faults on a line of its own beneath.

**Edits:** is a message the bot posted earlier, which it changes by taking its buttons off.

**Under test mode, `/signup` and `/driver` take a driver as text**, a mention of any account the
driver has held, and offer the server's drivers by name as you type (`signup_test_cog`,
`driver_test_cog`). Type the mention the step gives; picking the name from the list sends the same
mention. A bare ID names no driver.

**The fake drivers of this spec.** `/test-mode roster add` gives a fake driver the next ID after
the highest held (`test_roster_service._next_synthetic_id_on`), and the base's IDs run
to 9000000000000000045, so the four created at step 4 are given the IDs below.
`/test-mode roster sign-up-bulk` writes the IDs its list names.

| ID | Driver | Created by | Becomes |
|---|---|---|---|
| 9000000000000000046 | Wade Walsh | `roster add`, step 4 | approved (step 21); `BRV`, then moved to `CHL` |
| 9000000000000000047 | Xavi Ximenez | `roster add`, step 4 | rejected (step 23) |
| 9000000000000000048 | Yuri Yashin | `roster add`, step 4 | a correction round, then approved (step 28); `BRV`, and a further seat in Division 1's Reserve (step 37) |
| 9000000000000000049 | Zeno Zappa | `roster add`, step 4 | cancelled (step 6), then signed up by `sign-up-bulk`, step 29; `CHL`, then sacked |
| 9000000000000000050 | Vito Vargas | `sign-up-bulk`, step 29 | turned down with `/driver reject` |

Division 2 has three racing seats free (`BRV` empty, one in `CHL`) and four drivers are approved,
so one is turned down. Step 37 gives Division 1 a third reserve, its seat made on demand; the packaged
lineup template has room for ten.

**A signup channel** is made for each driver, named from its test name: lower-cased, every
character but a letter, a digit, `_` and `-` made `-`, then `-signup`
(`WizardService._create_wizard_channel`): `#wade-walsh-signup`, `#xavi-ximenez-signup`,
`#yuri-yashin-signup`, `#zeno-zappa-signup`. It is made in the category of `#signup`, seen by the bot, `@League Manager`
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
- **A wizard button, or the menu of time slots,** is answered to you alone,
  **Reply:** `✅ Your answer has been taken.` The platform,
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

1. **Restore the base**, as [the README](README.md) sets out under "Restoring the base", and
   reload Discord.

---

## Part B — Opening signups mid-season

2. Season #1 is ongoing, so the window opens on it as it runs: the season moves from Ongoing to
   Ongoing, signups open (`season_lifecycle_service.WINDOW_OPENS_FROM`). Test mode opens a window
   as a running league does.

   **Do:** `/signup open track_ids:12`

   **Expect:** as `00-base.md` step 22, but that the message's **Tracks** list `- Silverstone Circuit`,
   and the `🔒 Signups are now closed.` notice the base's close left in `#signup` is deleted once
   the message stands. The log line carries `  tracks: Silverstone Circuit` beneath it.

3. **A close time, armed, moved and cleared.** **Do**, one after another, each once the last has
   answered: `/signup close-time add close_time:2035-01-01T20:00:00`,
   `/signup close-time modify close_time:2035-01-02T20:00:00`, `/signup close-time cancel`.

   **Expect**, in turn:
   - The close time armed:
     - **Reply:** `✅ Signups will auto-close at <timestamp: 1 January 2035, 20:00 UTC, in your Discord time zone> (<relative timestamp>).`
     - **Log:**
       ```
       <you> | /signup close-time add | Success
         close time: <timestamp: 1 January 2035, 20:00 UTC> (was not set)
       ```
   - The close time moved:
     - **Reply:** `✅ Signups will now auto-close at <timestamp: 2 January 2035, 20:00 UTC> (<relative timestamp>).`
     - **Log:**
       ```
       <you> | /signup close-time modify | Success
         close time: <timestamp: 2 January 2035, 20:00 UTC> (was <timestamp: 1 January 2035, 20:00 UTC>)
       ```
   - The close time cleared:
     - **Reply:** ``✅ Auto-close time cleared. Signups stay open until you close them with `/signup close`.``
     - **Log:**
       ```
       <you> | /signup close-time cancel | Success
         close time: not set (was <timestamp: 2 January 2035, 20:00 UTC>)
       ```

---

## Part C — The fake drivers

4. **Do**, once for each name, in this order: `/test-mode roster add driver_name:Wade Walsh`,
   `/test-mode roster add driver_name:Xavi Ximenez`, `/test-mode roster add driver_name:Yuri Yashin`,
   `/test-mode roster add driver_name:Zeno Zappa`

   **Expect**, for each, `<name>` and `<ID>` being the row's in the table of the conventions:
   - **Reply:**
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

5. **Do:** `/signup start user:<@9000000000000000046>`

   **Expect:**
   - **Reply:** `✅ **Wade Walsh**'s signup channel has been created: <#<wade-walsh-signup id>>`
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

   **Then do**, one after another:

   ```
   /signup start user:<@9000000000000000047>
   /signup start user:<@9000000000000000048>
   /signup start user:<@9000000000000000049>
   ```

   **Expect**, for each, the same, with its own name and channel: Xavi Ximenez in
   `#xavi-ximenez-signup`, Yuri Yashin in `#yuri-yashin-signup` and Zeno Zappa in
   `#zeno-zappa-signup`, each asked **Step 1 — Nationality**.

6. **A signup cancelled.** **Do:** `/signup cancel user:<@9000000000000000049>`. In the form
   **Cancel signup**, leave **Reason (told to the driver)** empty, and submit.

   **Expect:**
   - **Reply:** `✅ Signup cancelled.`
   - **Posts** (`#zeno-zappa-signup`):
     ```
     **Zeno Zappa** ❌ Your signup has been cancelled by **`<your name>`**.
     This channel will be automatically deleted in 24 hours.
     ```
   - **Edits** (`#zeno-zappa-signup`): the welcome question loses its **Cancel Signup** button, as
     the signup ends (`closing_steps._buttons_down`); no line.
   - **Log:**
     ```
     <you> | Signup | Cancelled
       driver: Zeno Zappa
     ```
   Zeno Zappa is back at Not Signed Up.

---

## Part E — Wade Walsh's wizard, question by question

Every answer in this part is given in `#wade-walsh-signup`, as you.

7. **A refused answer.** **Do:** type `Martian`

   **Expect:**
   - **Posts** (`#wade-walsh-signup`):
     ``❌ Invalid nationality. Please enter your full nationality (e.g. `British`) or country name (e.g. `United Kingdom`), or type `other`.``
     The question stands; `Martian` keeps its message, its ⏳ taken off.
   - **Log:** ``⛔ the Nationality step of `Wade Walsh`'s signup wizard refused for <you> — Invalid nationality. Please enter your full nationality (e.g. `British`) or country name (e.g. `United Kingdom`), or type `other`.``

8. **Do:** type `British`

   **Expect:**
   - **Posts**, with the four platform buttons and **Cancel Signup**:
     ```
     **Step 2 — Platform**
     Select your platform using the buttons below.
     ```
   - **Log:** nothing.

9. **Do:** press **Steam**.

   **Expect:**
   - **Reply:** `✅ Your answer has been taken.`
   - **Posts**, with **Cancel Signup**:
     ```
     **Step 3 — Platform ID**
     Enter your platform username / gamertag.
     ```
   - **Edits** step 8's question: it keeps only **Cancel Signup**, the four platform buttons
     gone.
   - **Log:**
     ```
     <you> | Signup | Platform: Steam
       driver: Wade Walsh
     ```

10. **Do:** type `WadeW`

    **Expect:**
    - **Posts**, with the menu **Pick your time slots** above **Cancel Signup**:
      ```
      **Step 4 — Availability**
      Pick every time slot you can attend from the menu below.
      ```
      The text names no slot. The menu, opened, lists `Monday 20:00 UTC`, with no number, and each
      further slot the base holds, in chronological order.
    - **Log:** nothing.

11. **Do:** open the menu, pick `Monday 20:00 UTC` and close it.

    **Expect:**
    - **Reply:** `✅ Your answer has been taken.`
    - **Posts**, with two buttons **Full-Time Driver** and **Reserve Driver**, and **Cancel Signup**:
      ```
      **Step 5 — Driver Type**
      Select your driver type using the buttons below.
      ```
    - **Edits** step 10's question: it keeps only **Cancel Signup**, the menu gone.
    - **Log:**
      ```
      <you> | Signup | Availability: Monday 20:00 UTC
        driver: Wade Walsh
      ```

12. **Do:** press **Full-Time Driver**.

    **Expect:**
    - **Reply:** `✅ Your answer has been taken.`
    - **Posts**, with a button for each of the eleven racing teams by full name (no Reserve),
      **No Preference** and **Cancel Signup**:
      ```
      **Step 6 — 1st Preferred Team**
      Select your 1st preferred team, or press **No Preference** to skip.
      ```
    - **Edits** step 11's question: it keeps only **Cancel Signup**.
    - **Log:**
      ```
      <you> | Signup | Driver type: Full-Time Driver
        driver: Wade Walsh
      ```

13. **Do:** press **Bravo Motorsport**.

    **Expect:**
    - **Reply:** `✅ Your answer has been taken.`
    - **Posts**, with the ten teams left, **No Preference** and **Cancel Signup**:
      ```
      **Step 6 — 2nd Preferred Team** *(so far: Bravo Motorsport)*
      Select your 2nd preferred team, or press **No Preference** to finish.
      ```
    - **Edits** step 12's question: it keeps only **Cancel Signup**.
    - **Log:**
      ```
      <you> | Signup | Preferred team: Bravo Motorsport
        driver: Wade Walsh
      ```

14. **Do:** press **No Preference** on the question step 13 posted.

    **Expect:**
    - **Reply:** `✅ Your answer has been taken.`
    - **Posts**, with **No Preference** and **Cancel Signup**:
      ```
      **Step 7 — Preferred Teammate**
      Enter your preferred teammate's username, or press **No Preference**.
      ```
    - **Edits** step 13's question: it keeps only **Cancel Signup**.
    - **Log:** the line names the pick kept:
      ```
      <you> | Signup | Preferred teams: Bravo Motorsport
        driver: Wade Walsh
      ```

15. **Do:** press **No Preference**.

    **Expect:**
    - **Reply:** `✅ Your answer has been taken.`
    - **Posts**, with **Cancel Signup**:
      ```
      **Step 8 — Time Trial (1/1: Silverstone Circuit)**
      Enter your time in `M:ss.mmm` format (e.g. `1:23.456`). **(attach screenshot)**
      ```
    - **Edits** step 14's question: it keeps only **Cancel Signup**.
    - **Log:**
      ```
      <you> | Signup | Preferred teammate: no preference
        driver: Wade Walsh
      ```

16. **A time with no screenshot.** **Do:** type `1:27.456`, attaching nothing.

    **Expect:**
    - **Posts:** `❌ A screenshot of your lap time is required. Please attach an image along with your time.`
    - **Log:** ``⛔ the Lap Times step of `Wade Walsh`'s signup wizard refused for <you> — A screenshot of your lap time is required. Please attach an image along with your time.``

17. **Do:** type `1:27.456`, attaching any image.

    **Expect:**
    - **Posts**, with **No Notes** and **Cancel Signup**:
      ```
      **Step 9 — Additional Notes**
      Press **No Notes** or type any extra notes (max 50 chars).
      ```
    - **Log:** nothing.

18. **The last answer.** **Do:** type `Prefers evening races`

    **Expect:** the signup is submitted, and the review panel is posted where the driver answered.
    Step 17's question keeps only **Cancel Signup**, its **No Notes** taken off, and writes no line.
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

19. **Do**, in `#xavi-ximenez-signup`, one answer at a time, each once the question before it has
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

20. **Do**, in `#yuri-yashin-signup`, one answer at a time, each once the question before it has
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

21. **Do:** on Wade Walsh's panel in `#wade-walsh-signup`, press **Approve**.

    **Expect:**
    - **Reply:** `✅ Signup approved.` and nothing beneath it: a fake driver is granted no role, and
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

### Rejecting

22. The reason for a rejection is typed in the driver's channel, not given in a form: the press
    waits five minutes for your next message there (`signup_views._ask_for_reason`).

    **Do:** on Xavi Ximenez's panel in `#xavi-ximenez-signup`, press **Reject**.

    **Expect:**
    - **Reply:** `Please type the reason for rejecting this signup in this channel. Your message will be automatically deleted.`
    - **Log:** ``<you> | the “Reject” button of `Xavi Ximenez`'s signup review | Asked for a reason``

23. **Do:** within five minutes, type in `#xavi-ximenez-signup`: `No free seat for a reserve this season`

    **Expect:**
    - **Reply:** `✅ Signup rejected.`
    - **Posts** (`#xavi-ximenez-signup`): your message is deleted, and then:
      ```
      **Xavi Ximenez** ❌ Your signup has been rejected by **`<your name>`**.
      **Reason:** No free seat for a reserve this season
      This channel will be automatically deleted in 24 hours.
      ```
    - **Edits** (`#xavi-ximenez-signup`): the panel and every question lose their buttons, as
      in step 21.
    - **Log:**
      ```
      <you> | Signup | Rejected
        driver: Xavi Ximenez
        reason: No free seat for a reserve this season
      ```
    Xavi Ximenez is back at Not Signed Up.

### A correction round

24. **Do:** on Yuri Yashin's panel in `#yuri-yashin-signup`, press **Request Changes**.

    **Expect:**
    - **Reply:** `Please type the reason for requesting changes in this channel. Your message will be automatically deleted.`
    - **Log:** ``<you> | the “Request Changes” button of `Yuri Yashin`'s signup review | Asked for a reason``

25. **Do:** within five minutes, type in `#yuri-yashin-signup`: `Give your in-game name`

    **Expect:**
    - **Reply:** `✅ Correction requested.`
    - **Posts** (`#yuri-yashin-signup`): your message is deleted, and then, with nine buttons
      **Nationality**, **Platform**, **Platform ID**, **Availability**, **Driver Type**,
      **Preferred Teams**, **Preferred Teammate**, **Lap Times** and **Notes**, since Yuri's
      signup was asked a nationality:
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

26. **Do:** within five minutes of the choices appearing, press **Platform ID**.

    **Expect:**
    - **Reply:** `✅ Re-collecting **platform id**.`
    - **Posts** (`#yuri-yashin-signup`), with **Cancel Signup**:
      ```
      **Yuri Yashin** Please re-submit your **platform id**:
      **Reason:** Give your in-game name
      **Platform ID**
      Enter your platform username / gamertag.
      ```
    - **Edits** step 25's message: its nine buttons are taken off, as the reply is written
      (`review_changes.take_choices_down`); no line.
    - **Log:** ``<you> | the “Platform ID” button of `Yuri Yashin`'s signup review | Correction requested: Platform ID``

27. **Do:** type `YuriY77`

    **Expect:** the correction is the last answer: the signup is submitted again and a fresh panel
    posted.
    - **Posts** (`#yuri-yashin-signup`): the panel of step 20 again, with
      ``**Platform ID:** `YuriY77` `` and every other answer as before, and its three buttons.
    - **Edits** step 20's panel: it loses its three buttons, as the fresh one is posted
      (`wizard_answers.post_panel`). No line, nothing being refused.
    - **Log:**
      ```
      <you> | Signup | Correction submitted: Platform ID
        driver: Yuri Yashin
      ```

28. **Do:** press **Approve** on step 27's panel, the fresh one.

    **Expect:**
    - **Reply:** `✅ Signup approved.`
    - **Posts:** the approved notice of step 21, in `#yuri-yashin-signup`, every button in the
      channel taken off as in step 21.
    - **Log:**
      ```
      <you> | Signup | Approved
        driver: Yuri Yashin
        nationality: Japanese (was not set)
      ```

---

## Part H — The quick route: `/test-mode roster sign-up-bulk`

29. `sign-up-bulk` creates each driver the server does not hold, records the signup the wizard would have with default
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

    **Expect:** Zeno Zappa is taken as it stands, keeping its ID and name; Vito Vargas is created.
    - **Reply:** ``✅ Signed up and approved **2** fake driver(s). Close signups with `/signup close`, then seat each with `/driver assign`.``
    - **Posts:** nothing; no channel is made.
    - **Log:**
      ```
      <you> | /test-mode roster sign-up-bulk | Success
        drivers signed up: 2
      ```

---

## Part I — Closing the window, and placing the drivers

30. **Do:** `/signup close`. Four approved drivers are not yet placed, so the season moves to Ongoing,
    placements rather than back to Ongoing (`season_lifecycle_service.advance_on_window_close_on`).

31. **Do**, one after another:
    - `/driver assign user:<@9000000000000000046> division:Division 2 team:BRV`
    - `/driver assign user:<@9000000000000000048> division:Division 2 team:BRV`
    - `/driver assign user:<@9000000000000000049> division:Division 2 team:CHL`

    **Expect**, for each, `<name>`, `<ID>` and `<team>` being the driver's and the team's full
    name (`Bravo Motorsport`, `Bravo Motorsport`, `Charlie GP`):
    - **Reply:** ``✅ Assigned **`<name>`** to **<team>** in **Division 2**.``
    - **Posts:** nothing: an unconfirmed placement posts no lineup and grants no role.
    - **Log:**
      ```
      <you> | /driver assign | Success
        user: `<name>` (<@<ID>>)
        team: <team>
        division: Division 2
      ```

32. **Do:** `/driver reject user:<@9000000000000000050>`. Every signup is now settled: three placed, one
    rejected, one turned down.

33. **Do:** `/season placements-review`

    **Expect:** the mid-season review, of the placements alone (`season_review_report.mid_season_review`).
    - **Reply:** as `00-base.md` step 31: `✅ Placements review posted.`, with an image notices section beneath where a lineup drew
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
      - neither division's lineup as text: no line `  **<full name>**: <@<ID>> (<driver>), …`;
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

34. **Do:** within five minutes, press **✅ Confirm placements**.

    **Expect:**
    - **Reply:** `✅ 3 placement(s) confirmed, and the updated lineups posted in the lineup channel of each division that gained a driver.` Then, where a picture drew with notices, a blank line and the `⚠️ **Image notices**` section, as in `00-base.md` step 33.
    - **Posts:** every message of step 33 is deleted. `#d2-lineup`: Division 2's lineup as a
      picture, as step 33 drew it, and the lineup the base posted there is deleted. Nothing in
      `#d1-lineup`.
    - **Roles:** none granted: the drivers are fake.
    - **Log:**
      ```
      <you> | /season placements-review | Confirmed
        season: Season #1
        placements: 3
      ```
    Season #1 is in Ongoing, and every Division 2 racing seat is taken: `Bravo Motorsport` by
    Wade Walsh and Yuri Yashin, `Charlie GP` by Aaron Abbott and Zeno Zappa.

---

## Part J — The `/driver` commands on fake drivers

35. **Do:** `/driver sack user:<@9000000000000000049>`

    **Expect:**
    - **Reply:** ``✅ **`Zeno Zappa`** has been sacked. All roles and season assignments removed.`` Then, where a picture drew with notices, a blank line and the `⚠️ **Image notices**` section, as in `00-base.md` step 33.
    - **Posts** (`#d2-lineup`): Division 2's lineup again, `Charlie GP` with Aaron Abbott alone,
      and step 34's deleted.
    - **Log:**
      ```
      <you> | /driver sack | Success
        user: `Zeno Zappa` (<@9000000000000000049>)
      ```
    Zeno Zappa is back at Not Signed Up.

36. **Do:** `/driver move user:<@9000000000000000046> from_division:Division 2 team:CHL`

    **Expect:**
    - **Reply:** ``✅ Moved **`Wade Walsh`** from **Bravo Motorsport** in **Division 2** to **Charlie GP** in **Division 2**.`` Then, where a picture drew with notices, a blank line and the `⚠️ **Image notices**` section, as in `00-base.md` step 33.
    - **Posts** (`#d2-lineup`): Division 2's lineup once, `Bravo Motorsport` with Yuri Yashin
      alone and `Charlie GP` with Aaron Abbott and Wade Walsh, and step 35's deleted.
    - **Log:**
      ```
      <you> | /driver move | Success
        user: `Wade Walsh` (<@9000000000000000046>)
        from: Bravo Motorsport, Division 2
        to: Charlie GP, Division 2
      ```

37. **A pasted list with one line wrong places nobody.** Season #1 is ongoing, so a driver with a
    confirmed seat may be given another in a division where they hold none, but not a second in the
    same one. Here Yuri Yashin's line is sound and Wade Walsh's is not.

    **Do:** `/driver assign-bulk`, and submit the form with:

    ```
    <@9000000000000000048>, Division 1, Reserve
    <@9000000000000000046>, Division 2, BRV
    ```

    **Expect:**
    - **Reply:**
      ```
      ⛔ The list was not placed — 1 problem(s). **No drivers were placed.**
      - Line 2: Driver is already assigned to a team in **Division 2**.
      ```
    - **Log:**
      ```
      ⛔ `/driver assign-bulk` refused for <you> — The list was not placed — 1 problem(s). **No drivers were placed.**
      Line 2: Driver is already assigned to a team in **Division 2**.
      ```
    - **Posts:** nothing: Yuri Yashin is not placed either.

    **Then do** `/driver assign-bulk` again, and submit the form with the sound line alone:

    ```
    <@9000000000000000048>, Division 1, Reserve
    ```

    **Expect:**
    - **Reply:** `✅ Assigned **1** driver(s), **1** confirmed at once.` Then, where a picture drew with notices, a blank line and the `⚠️ **Image notices**` section, as in `00-base.md` step 33.
    - **Posts** (`#d1-lineup`): Division 1's lineup once, Yuri Yashin among the reserves with
      Willem Wouters and Xavier Xu, and the lineup the base posted there deleted. Nothing in
      `#d2-lineup`: he keeps his seat at `Bravo Motorsport`.
    - **Log:**
      ```
      <you> | /driver assign-bulk | Success
        placed: 1
        `Yuri Yashin` (<@9000000000000000048>) → Reserve in Division 1 (confirmed at once)
      ```
