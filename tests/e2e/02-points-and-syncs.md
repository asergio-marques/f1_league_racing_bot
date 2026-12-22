# 02 — Points configurations, amendments and syncs

Restores the base and works the season's points from every side a league manager reaches them:
the points configurations the server holds and the copy the season took at approval, built by
hand, by paste and by XML; one round raced and
scored, so that there are standings to change; a mid-season amendment of the season's points,
staged, reviewed, approved and reverted, with the standings recomputed; the two
reposts, `/results rounds sync` and `/results standings sync`; and the league's choice of what a
standings channel keeps, `/results standings keep`; then a round called off and a standings channel
moved, with standings up. Read [the README](README.md) first
for the step format and how to report a failure, and run [`00-base.md`](00-base.md) first: this
spec reuses its **Fixture** throughout, and the results paste of
[`08-full-season.md`](08-full-season.md) for Division 1's round 1.

**The base survives it.** This spec ends with the season still ongoing and test mode on, and never
touches the saved backup: run the next spec by restoring it again.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Reply:** is the outcome of the change; `<you>` in a log line is your display name and
mention.

**A refusal** is answered to you alone, and the bot
writes one line to `#bot-log`:

```
⛔ `<the command>` refused for <you> — <the refusal's first line, without its mark>
```

A step writes the reply as **Reply:** and the line as **Log:**.

**A view changes nothing and records nothing.** `/results config list` and `/results config view`
write no line to `#bot-log`, not even when they refuse.

**The two stores.** The server holds its points configurations (`scope: Server`); a season takes
its own copy of each one attached to it when it is approved (`scope: Season`), and scores by that
copy alone. Editing the server's configuration after approval does not change what the running
season scores by; `/results amend` is what changes that. The `scope` option's two choices read
`Season` and `Server`; a step writes them `scope:Season` and `scope:Server`.

**The points.** The base season holds the two configurations test mode seeded
(`seed_test_configs_on`), attached at setup and copied into the season at approval:

| Session | Standard | Half Points |
|---|---|---|
| Sprint Qualifying, Feature Qualifying | 3, 2, 1 | 3, 2, 1 |
| Sprint Race | 10, 9, 8, 7, 6, 5, 4, 3, 2, 1 | 5, 4, 3, 2, 1 |
| Feature Race | 30, 27, 24, 21, 18, 15, 13, 11, 9, 7, 5, 4, 3, 2, 1 | 15, 13, 11, 9, 7, 5, 4, 3, 2, 1 |
| Feature Race fastest lap | 2 points, top 15 eligible | 1 point, top 10 eligible |

A Normal round's sessions, which the results posts call `Qualifying` and `Race`, are scored as
Feature Qualifying and Feature Race.

---

## Part A — Restoring the base

1. **Restore the base**, as [the README](README.md) sets out under "Restoring the base", and
   reload Discord.

---

## Part B — The points configurations

### What the season holds

2. **Do:** `/results config view scope:Season name:Standard session:Feature Race`

   **Expect:**
   - **Reply:**
     ```
     **Standard**

     *Feature Race*
       P1: 30 pts
       P2: 27 pts
       P3: 24 pts
       P4: 21 pts
       P5: 18 pts
       P6: 15 pts
       P7: 13 pts
       P8: 11 pts
       P9: 9 pts
       P10: 7 pts
       P11: 5 pts
       P12: 4 pts
       P13: 3 pts
       P14: 2 pts
       P15: 1 pts
       FL bonus: 2 pts (top 15 eligible)
     ```
   - **Log:** nothing.

### A configuration built by hand

The server's store may be edited while the season runs: what it holds is what the next season
starts from. `Test Ladder` is built here and removed at the end of the part.

3. **Do:** `/results config add name:Test Ladder`

   **Expect:**
   - **Reply:** `✅ Config **Test Ladder** created. All positions default to 0 points.`
   - **Log:**
     ```
     <you> | /results config add | Success
       config: Test Ladder
     ```

4. **Do:** `/results config session name:Test Ladder session:Feature Race position:1 points:25`

   **Expect:**
   - **Reply:** `✅ Set **Feature Race** position 1 → 25 pts in config **Test Ladder**.`
   - **Log:**
     ```
     <you> | /results config session | Success
       config: Test Ladder
       session: Feature Race, position: 1, points: 25 (was not set)
     ```

5. **A table left out of order is saved, with a warning.** **Do:**
   `/results config session name:Test Ladder session:Feature Race position:2 points:30`

   **Expect:**
   - **Reply:**
     ```
     ✅ Set **Feature Race** position 2 → 30 pts in config **Test Ladder**.
     ⚠️ **Test Ladder**'s Feature Race table is now out of order:
       - position 1 (25 pts) < position 2 (30 pts)
     A lower position cannot be worth as much as the one above it. The change has been saved, but a season cannot be approved on this table.
     ```
   - **Log:** as step 4, with `position: 2, points: 30 (was not set)`. The warning is the reply's alone.

6. **Do:** `/results config bulk-session name:Test Ladder session:Feature Race`. In the form
   **Bulk Set Session Points**, paste into **position, points — one per line**, and submit:

   ```
   1, 26
   first, 10
   3, -2
   ```

   **Expect:**
   - **Reply:**
     ```
     ❌ Nothing was applied: 2 line(s) of the paste could not be read. Correct them and paste the whole table again.
       - Invalid position 'first' on line: 'first, 10'
       - Points must be >= 0, got -2 on line: '3, -2'
     ```
   - **Log:**
     ```
     ⛔ `/results config bulk-session` refused for <you> — 2 line(s) of the paste could not be read:
       - Invalid position 'first' on line: 'first, 10'
       - Points must be >= 0, got -2 on line: '3, -2'
     ```
   - Nothing applied: the good line, `1, 26`, is not saved either. A paste is all or nothing.

   **Then do** `/results config bulk-session name:Test Ladder session:Feature Race` again, and paste
   the table put right:

   ```
   2, 18
   3, 15
   4, 12
   4, 10
   ```

   Position 4 is given twice on purpose: the last value stands, and the override is reported.

   **Expect:**
   - **Reply:**
     ```
     ✅ Applied to config **Test Ladder** (Feature Race):
       P2 → 18 pts
       P3 → 15 pts
       P4 → 10 pts
     ⚠️ Notes:
       - Duplicate position 4: previous value 12 overridden by 10
     ```
     No ordering warning: the table now reads 25, 18, 15, 10.
   - **Log:**
     ```
     <you> | /results config bulk-session | 3 change(s)
       config: Test Ladder, session: Feature Race
       P2 → 18 pts (was 30 pts)
       P3 → 15 pts (was not set)
       P4 → 10 pts (was not set)
     ```

7. **A repeat that changes nothing.** **Do:**
   `/results config bulk-session name:Test Ladder session:Feature Race`, paste, and submit:

   ```
   1, 25
   2, 18
   ```

   **Expect:**
   - **Reply:** `ℹ️ Nothing changed: every position pasted already stands in config **Test Ladder**.`
   - **Log:**
     ```
     <you> | /results config bulk-session | Nothing changed
       config: Test Ladder, session: Feature Race
       P1 → 25 pts
       P2 → 18 pts
     ```

8. **A refusal: a configuration that does not exist.** **Do:**
   `/results config session name:Nope session:Feature Race position:1 points:25`

   **Expect:**
   - **Reply:** `❌ Config **Nope** not found.`
   - **Log:** ``⛔ `/results config session` refused for <you> — Config **Nope** not found.``

9. **Do:** `/results config fl name:Test Ladder session:Feature Race points:3`

   **Expect:**
   - **Reply:** `✅ Set fastest-lap bonus for **Feature Race** → 3 pts in config **Test Ladder**.`
   - **Log:**
     ```
     <you> | /results config fl | Success
       config: Test Ladder
       session: Feature Race, fastest-lap bonus: 3 point(s) (was 0 point(s))
     ```

10. **Do:** `/results config fl-plimit name:Test Ladder session:Feature Race limit:10`

    **Expect:**
    - **Reply:** `✅ Set fastest-lap position limit for **Feature Race** → top 10 eligible in config **Test Ladder**.`
    - **Log:**
      ```
      <you> | /results config fl-plimit | Success
        config: Test Ladder
        session: Feature Race, fastest-lap position limit: top 10 (was no limit)
      ```

### An XML import

11. **Do:** `/results config xml-import name:Test Ladder`, with no file. In the form **XML Points
    Config Import**, paste into **XML payload**, and submit:

    ```xml
    <config>
      <session>
        <type>Sprint Race</type>
        <position id="1">8</position>
        <position id="2">6</position>
        <position id="3">4</position>
        <fastest-lap limit="8">1</fastest-lap>
      </session>
      <session>
        <type>Feature Qualifying</type>
        <position id="1">2</position>
        <position id="2">1</position>
      </session>
    </config>
    ```

    **Expect:**
    - **Reply:**
      ```
      ✅ Config **Test Ladder** updated:
        **Sprint Race**: 3 position(s) updated
        **Feature Qualifying**: 2 position(s) updated
        **Sprint Race** FL: 1 pts, limit P8
      ```
    - **Log:**
      ```
      <you> | /results config xml-import | Success
        config: Test Ladder
        Sprint Race: P1 8 (was not set), P2 6 (was not set), P3 4 (was not set)
        Feature Qualifying: P1 2 (was not set), P2 1 (was not set)
        Sprint Race fastest lap: 1 pts, limit P8 (was 0 pts)
      ```
    The Feature Race table of steps 4 to 10 is untouched: an import leaves alone what it does not
    name.

12. **Do:** `/results config view scope:Server name:Test Ladder`

    **Expect:**
    - **Reply:**
      ```
      **Test Ladder**

      *Feature Qualifying*
        P1: 2 pts
        P2: 1 pts

      *Feature Race*
        P1: 25 pts
        P2: 18 pts
        P3: 15 pts
        P4: 10 pts
        FL bonus: 3 pts (top 10 eligible)

      *Sprint Race*
        P1: 8 pts
        P2: 6 pts
        P3: 4 pts
        FL bonus: 1 pts (top 8 eligible)
      ```
      Sessions by name, so `Feature` before `Sprint`; no `Sprint Qualifying`, which holds nothing.
    - **Log:** nothing.

### The season keeps its own copy

13. **The server's table changed under a running season.** **Do:**
    `/results config session name:Standard session:Feature Race position:1 points:40`

    **Expect:**
    - **Reply:** `✅ Set **Feature Race** position 1 → 40 pts in config **Standard**.`
    - **Log:**
      ```
      <you> | /results config session | Success
        config: Standard
        session: Feature Race, position: 1, points: 40 (was 30)
      ```

14. **Do:** `/results config view scope:Season name:Standard session:Feature Race`

    **Expect:**
    - **Reply:** as step 2, `P1: 30 pts`: the season scores by the copy it took at approval, and
      step 13 did not touch it. With `scope:Server`, the same command reads `P1: 40 pts`.
    - **Log:** nothing.

15. **Do:** `/results config remove name:Test Ladder`

    **Expect:** no question first: no season in setup stands on it.
    - **Reply:** `✅ Config **Test Ladder** removed.`
    - **Log:**
      ```
      <you> | /results config remove | Success
        config: Test Ladder
      ```

16. **Do:** `/results config list scope:Server`

    **Expect:**
    - **Reply:**
      ```
      **Points configurations — this server**

      **Half Points**
        Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race
      **Standard**
        Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race

      2 configurations.
      ```
      Configurations by name; under each, the session types it carries points for, in running
      order. `Test Ladder` is gone.
    - **Log:** nothing.

---

## Part C — One round raced: Division 1, round 1

An amendment of the season's points rescores the rounds already raced, so one round is raced
first. This part takes Division 1's round 1 to its final results, scored by **Standard**, with no penalty and no
appeal. Everything it posts along the way is `08-full-season.md`'s to check; here
nobody answers either division's check-in call, which changes nothing in the points: with no
reserve having accepted, the deadline places nobody and posts no reserve announcement, and a
reserve may still race for any team.

17. **Do:** `/test-mode advance`, waiting for each step's posts before the next, until the channel
    `#s1-division-1-r1-results` appears with the **Qualifying** prompt: eleven advances. Division
    2's Phase 3 and deadline are not reached.

18. **Do:** in `#s1-division-1-r1-results`, send the qualifying paste of `08-full-season.md`
    step 17 and press **Standard**; then its race paste of step 18, and press **Standard**. Wait
    for the penalty review: the pictures take a minute or so to draw.

19. **Do:** press **No Penalties / Confirm** on the review and **✅ Approve** on its question; then
    **No Changes / Confirm** on the appeals review and **✅ Approve** on its question.

    Division 1's round 1 is final, on the totals of `08-full-season.md` step 18: Kevin Keller 34,
    Hiro Hayashi 30, Rafael Rossi 25, Emil Engel 21, Bruno Bianchi 18, Samuel Shaw 15, Olivier
    Orsini 13, Ian Irwin 11, Mateo Morales 9, Carlos Cortes 7, Ugo Ulivi 5, Willem Wouters 4, Liam
    Lavoie 3, Gabriel Gomes 2, Quinn Quayle 1, then eight on 0. Division 2 has no results, and
    keeps none in this spec.

---

## Part D — Amending the season's points

The amendment changes the **season's** copy of `Standard`, which round 1 was scored by. It is
staged in a working copy (the modification store), reviewed, and approved by a league admin; the
approval rescores every raced session, recomputes every division's standings and reposts them,
and turns amendment mode off. The change made here:

| Standard | Before | After |
|---|---|---|
| Feature Qualifying P1, P2 | 3, 2 | 5, 3 |
| Feature Race P1 | 30 | 35 |
| Feature Race fastest lap | 2 points, top 15 | 5 points, top 10 |

So in round 1: Kevin Keller, second in qualifying, winner with the fastest lap, goes from 2 + 30 + 2
= 34 to 3 + 35 + 5 = **43**; Hiro Hayashi, on pole and second, from 3 + 27 = 30 to 5 + 27 =
**32**; Rafael Rossi, third in both, keeps 1 + 24 = 25; nobody else scored in the first two places
of either session, so every other total stands. Foxtrot Motorsport goes from 37 to **46** (Kevin
Keller 43, Liam Lavoie 3) and Delta Racing from 32 to **34** (Hiro Hayashi 32, Gabriel Gomes 2).

### Staging the change

20. **Do:** `/results amend toggle`

    **Expect:**
    - **Reply:** `✅ Amendment mode enabled. Modification store initialised.`
    - **Log:**
      ```
      <you> | /results amend toggle | Success
        amendment mode: enabled (was disabled)
      ```

21. **Do:** `/results amend session name:Standard session:Feature Race position:1 points:35`

    **Expect:**
    - **Reply:** `✅ Updated in modification store: **Standard** Feature Race P1 → 35 pts.`
    - **Log:**
      ```
      <you> | /results amend session | Success
        config: Standard
        session: Feature Race, position: 1, points: 35 (was 30)
      ```

22. **Do:** `/results amend fl name:Standard session:Feature Race points:5`

    **Expect:**
    - **Reply:** `✅ Updated in modification store: **Standard** Feature Race FL bonus → 5 pts.`
    - **Log:**
      ```
      <you> | /results amend fl | Success
        config: Standard
        session: Feature Race, fastest-lap bonus: 5 point(s) (was 2 point(s))
      ```

23. **Do:** `/results amend fl-plimit name:Standard session:Feature Race limit:10`

    **Expect:**
    - **Reply:** `✅ Updated in modification store: **Standard** Feature Race FL position limit → top 10.`
    - **Log:**
      ```
      <you> | /results amend fl-plimit | Success
        config: Standard
        session: Feature Race, fastest-lap position limit: top 10 (was top 15)
      ```

24. **Do:** `/results amend bulk-session name:Standard session:Feature Qualifying`. In the form
    **Bulk Amend Session Points**, paste, and submit:

    ```
    1, 5
    2, 3
    3, 1
    ```

    **Expect:**
    - **Reply:**
      ```
      ✅ Amended in modification store for config **Standard** (Feature Qualifying):
        P1 → 5 pts
        P2 → 3 pts
        P3 → 1 pts
      ```
      Every position pasted is listed, P3 included, though it already stood at 1.
    - **Log:**
      ```
      <you> | /results amend bulk-session | 3 change(s)
        config: Standard, session: Feature Qualifying
        P1 → 5 pts (was 3 pts)
        P2 → 3 pts (was 2 pts)
        P3 → 1 pts
      ```
      The count is of the positions pasted, not of those that moved; P3, which did not move,
      gives no value replaced.

25. **A staged table left out of order is staged, with a warning.** **Do:**
    `/results amend session name:Standard session:Feature Race position:2 points:40`

    **Expect:**
    - **Reply:**
      ```
      ✅ Updated in modification store: **Standard** Feature Race P2 → 40 pts.
      ⚠️ **Standard**'s Feature Race table is now out of order:
        - position 1 (35 pts) < position 2 (40 pts)
      A lower position cannot be worth as much as the one above it. The change has been staged, but this amendment cannot be approved on this table.
      ```
    - **Log:** as step 21, with `position: 2, points: 40 (was 27)`.

    **Switching off with changes waiting.** **Then do:** `/results amend toggle`

    **Expect:**
    - **Reply:** ``❌ Cannot disable amendment mode — uncommitted changes exist. Use `/results amend revert` to discard or `/results amend review` to apply.``
    - **Log:** ``⛔ `/results amend toggle` refused for <you> — Cannot disable amendment mode — uncommitted changes exist. Use `/results amend revert` to discard or `/results amend review` to apply.``

### Reviewing it

26. **Do:** `/results amend review`

    **Expect:**
    - **Reply**, seen by you alone, with two buttons, **📝 Approve the changes** and **Keep it**:
      ```
      **6 changes staged:**
      Standard, Feature Qualifying, P1: 3 → 5
      Standard, Feature Qualifying, P2: 2 → 3
      Standard, Feature Race, P1: 30 → 35
      Standard, Feature Race, P2: 27 → 40
      Standard, Feature Race, fastest lap: 2 → 5
      Standard, Feature Race, fastest lap position limit: 15 → 10

      ⚠️ **These changes cannot be approved — the points would be out of order:**
      - Config 'Standard', Feature Race: position 1 (35 pts) < position 2 (40 pts)
      A lower position cannot be worth as much as the one above it. Repair the staged table, or `/results amend revert` to start again from the season's own.

      Approve these changes? **Keep it** leaves them staged, with amendment mode still on.
      ```
      The fastest-lap bonus and limit of steps 22 and 23 are listed with the positions, as the
      approval installs them (step 30).
    - **Log:** `<you> | /results amend review | Review posted`

27. **A refusal: approving a table out of order.** **Do:** press **📝 Approve the changes** on the panel.

    **Expect:**
    - **Reply:**
      ```
      ❌ Amendment not approved — the points would be out of order:
      - Config 'Standard', Feature Race: position 1 (35 pts) < position 2 (40 pts)
      Nothing has been changed. The staged changes are still there to repair.
      ```
    - **Log:**
      ```
      ⛔ `/results amend review` refused for <you> — Amendment not approved — the points would be out of order:
      Config 'Standard', Feature Race: position 1 (35 pts) < position 2 (40 pts)
      ```
    - Nothing posted; the standings stand as step 19 left them. The panel's buttons no longer
      answer: run the review again.

28. **The table repaired.** **Do:**
    `/results amend session name:Standard session:Feature Race position:2 points:27`

    **Expect:**
    - **Reply:** `✅ Updated in modification store: **Standard** Feature Race P2 → 27 pts.` No warning.
    - **Log:** as step 21, with `position: 2, points: 27 (was 40)`.

29. **Do:** `/results amend review`

    **Expect:**
    - **Reply**, with **📝 Approve the changes** and **Keep it**:
      ```
      **5 changes staged:**
      Standard, Feature Qualifying, P1: 3 → 5
      Standard, Feature Qualifying, P2: 2 → 3
      Standard, Feature Race, P1: 30 → 35
      Standard, Feature Race, fastest lap: 2 → 5
      Standard, Feature Race, fastest lap position limit: 15 → 10

      Approve these changes? **Keep it** leaves them staged, with amendment mode still on.
      ```
      P2 is gone from the diff, staged back at the season's own 27.
    - **Log:** `<you> | /results amend review | Review posted`

30. **Do:** within five minutes, press **📝 Approve the changes** on the panel.

    **Expect:**
    - **Panel**, replaced in place with no buttons: `✅ Confirmed. The outcome follows.`
    - **Reply:** `✅ Amendment approved. All standings recomputed and reposted.` Then, where a picture drew with notices, a blank line and the `⚠️ **Image notices**` section, as in `00-base.md` step 33.
    - **Posts**, each new message posted before the one it replaces is deleted, every division's
      attendance sheet, and any sanction it owes, going up before any results or standings:
      - `#d1-attendance`: the attendance sheet after round 1 again, unchanged: points move no
        attendance;
      - `#d1-results`: the two pictures of round 1 again, the qualifying's and the race's, with no
        message text, labelled `Final Results`, the old pair deleted. The qualifying gives Hiro
        Hayashi 5 and Kevin Keller 3; the race gives Kevin Keller 40 (35, and the fastest lap's
        5 counted in), the fastest lap marked beside him and in the fastest-lap block.
      - `#d1-standings`: drivers and teams again, `Final Results`, the old pair deleted. Drivers:
        Kevin Keller **43**, Hiro Hayashi **32**, Rafael Rossi 25, Emil Engel 21, Bruno Bianchi 18,
        Samuel Shaw 15, Olivier Orsini 13, Ian Irwin 11, Mateo Morales 9, Carlos Cortes 7, Ugo
        Ulivi 5, Willem Wouters 4, Liam Lavoie 3, Gabriel Gomes 2, Quinn Quayle 1, then the eight
        on 0 as before. Teams: Foxtrot Motorsport **46**, Delta Racing **34**, India Motorsport
        26, Alpha Racing 22, Charlie GP 21, Juliett GP 15, Hotel Racing 13, Echo Racing 11, Golf
        GP 9, Bravo Motorsport 7, Kilo Racing 5;
      - nothing in any Division 2 channel: it has no raced round to repost.
    - **Log:**
      ```
      <you> | /results amend review | Success
        season: 1
        points changed: Standard, Feature Qualifying, P1: 3 → 5; Standard, Feature Qualifying, P2: 2 → 3; Standard, Feature Race, P1: 30 → 35; Standard, Feature Race, fastest lap: 2 → 5; Standard, Feature Race, fastest lap position limit: 15 → 10
        rounds rescored and reposted: 1 across 1 division(s)
      ```
      and any notice blocks for the pictures.

31. **Do:** `/results config view scope:Season name:Standard session:Feature Race`

    **Expect:**
    - **Reply:** as step 2, but `P1: 35 pts` and, last, `FL bonus: 5 pts (top 10 eligible)`.
    - **Log:** nothing.

### Reverting a staged change

32. The approval switched amendment mode off. **Do:** `/results amend toggle`, which switches it on
    again, then `/results amend session name:Half Points session:Feature Race position:1 points:16`

    **Expect**, of the second:
    - **Reply:** `✅ Updated in modification store: **Half Points** Feature Race P1 → 16 pts.`
    - **Log:**
      ```
      <you> | /results amend session | Success
        config: Half Points
        session: Feature Race, position: 1, points: 16 (was 15)
      ```

33. **Do:** `/results amend revert`

    **Expect:**
    - **Reply:** `✅ Modification store reverted to current season points.`
    - **Log:** `<you> | /results amend revert | Success`, with nothing beneath it.

---

## Part E — The syncs

`/results rounds sync` posts a division's results again, every session of every round with
results, in round order; `/results standings sync` works each round's standings out again from
its results and posts them. Each new message is posted before the one it replaces is deleted. A
division counts as having something to post once any round of it holds results, final or not.

34. **Do:** `/results rounds sync division:Division 1`

    **Expect:**
    - **Reply:** `✅ Results for all rounds in **Division 1** synced to the results channel.`,
      followed, where a table drew with notices, by a blank line and a `⚠️ **Image notices**`
      section naming each picture, a *see them in the log* link and its notices beneath.
    - **Posts** (`#d1-results`): the two pictures of round 1 again, `Final Results`, as step 30
      left them, and the pair before them deleted. Nothing in `#d1-standings`: the standings are
      the other sync's.
    - **Log:**
      ```
      <you> | /results rounds sync | Success
        division: Division 1
      ```

35. **Do:** `/results standings sync division:division 1`, the name in lower case.

    **Expect:** the name is matched whatever its case, and given back as the season holds it.
    - **Reply:** `✅ Standings for **Division 1** synced to the standings channel.` Then, where a picture drew with notices, a blank line and the `⚠️ **Image notices**` section, as in `00-base.md` step 33.
    - **Posts** (`#d1-standings`): drivers and teams again, `Final Results`, with the amended
      totals of step 30 (Kevin Keller 43, Hiro Hayashi 32; Foxtrot Motorsport 46, Delta Racing
      34), and the pair before them deleted. Nothing in `#d1-results`.
    - **Log:**
      ```
      <you> | /results standings sync | Success
        division: Division 1
      ```

### What a standings channel keeps

`/results standings keep` is the league's choice of what each standings channel keeps: every
round's standings with the opening classification above them, as the base was built, or only the
latest raced round's. Switching it puts every division's standings channel right at once, one job
on the change queue for each division of the season; a division with nothing raced is left as it
stands.

36. **Do:** `/results standings keep rounds:Only the latest`

    **Expect:**
    - **Reply:** `✅ The standings channels now keep **only the latest** standings. Each division's standings channel is being changed to match.`
    - **Posts** (`#d1-standings`): drivers and teams again, `Final Results`, with the totals of
      step 35; then the pair step 35 posted, and the opening classification above it, drivers'
      and teams', deleted. The channel holds round 1's standings alone. Nothing in
      `#d1-results`, and nothing new in `#d2-standings`: Division 2 has nothing raced. Its
      opening classification is left alone, where it was not cleared from the channel between runs.
    - **Log:** the setting's line, then one for each division:
      ```
      <you> | /results standings keep | Success
        standings kept: only the latest (was every round)
      ```
      ```
      <you> | putting Division 1's standings channel right | Success
        division: Division 1
        kept: only the latest
      ```
      followed, where a picture drew with notices, by the `⚠️ **Image notices**` section, as in
      step 35; and
      ```
      ℹ️ The standings channel of **Division 2** was not changed to keep only the latest: no round of it has been raced yet.
      ```

    **Then do**, the league having changed its mind: `/results standings keep rounds:Every round`

    **Expect:**
    - **Reply:** `✅ The standings channels now keep **every round's** standings. Each division's standings channel is being changed to match.`
    - **Posts** (`#d1-standings`): drivers and teams again, `Final Results`, with the same totals,
      and the pair before them deleted. The opening classification is not brought back. Nothing in
      `#d2-standings`.
    - **Log:** as above, with `standings kept: every round (was only the latest)`,
      `kept: every round`, and `was not changed to keep every round` for Division 2.

---

## Part F — A round called off, and a standings channel moved

Both post the division's latest standings again, so they come once a round has been raced.

37. **Do:** `/round cancel division_name:Division 1 round_number:2`, then press
    `🗑️ Cancel round 2` on its panel.

    **Expect:**
    - **Reply:** `✅ Round **2** in **Division 1** cancelled.`, and any notices section for the
      pictures.
    - **Posts**, each new message posted before the one it replaces is deleted:
      - `#d1-attendance`: the attendance sheet after round 1 again, its figures unchanged, the
        **heading of round 2 veiled**: a dark panel with a red cross over its number and flag;
      - `#d1-standings`: drivers and teams again, `Final Results`, with the totals of step
        36, the heading of round 2 veiled in both in the same way;
      - `#d1-calendar`: a new calendar, round 2 covered by its cancellation overlay.

      Nothing in `#d1-rsvp`, `#d1-weather` or `#d1-results`: nothing was out for round 2, and its
      notices wait for the moments its own posts would have come.
    - **Log:**
      ```
      <you> | /round cancel | Success
        division: Division 1
        round: 2
      ```
      and any notice blocks for the pictures.

38. **Do:** in Discord, outside the bot, create `#d1-standings-new`, a text channel, giving the
    bot in it the permissions it has in `#d1-standings`. Then
    `/results channel standings name:Division 1 channel:#d1-standings-new`

    **Expect:**
    - **Reply:** `✅ Standings channel for **Division 1** updated to <#<d1-standings-new id>>. The standings already up are being moved across.`
    - **Posts:** drivers and teams again in `#d1-standings-new`, as step 37 left them, then that
      step's pair deleted from `#d1-standings`.
    - **Log:** the setting's line, then the move's:
      ```
      <you> | /results channel standings | Success
        division: Division 1
        channel: #d1-standings-new (was <#<d1-standings id>>)
      ```
      ```
      <you> | Carrying the standings of **Division 1** from <#<d1-standings id>> to <#<d1-standings-new id>> | Success
        division: Division 1
        from: <#<d1-standings id>>
        to: <#<d1-standings-new id>>
      ```
      followed, where a picture drew with notices, by the `⚠️ **Image notices**` section.

    Delete `#d1-standings-new` by hand: the next spec's restore gives the division its own
    channel back.
