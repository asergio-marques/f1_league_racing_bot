# Setting up the results & standings module

Turn the results & standings module on and the bot runs your championship. At the moment each round is due to start it opens a private channel and asks you for the classification of every session, one at a time. It scores them against a points table you designed, publishes the results and the two championship tables to your drivers, walks you through your stewarding decisions, announces each verdict, and then does the whole lot again for the next round with every later standing brought up to date.

This guide is the **order to do things in**, from switching the module on to a settled, published round. Every command is listed at the end, under [Commands](#commands), with its options and who may run it. The exact layout of a results paste is under [How to write the results](#how-to-write-the-results). The settings that turn results, standings and verdicts into pictures are in [Setting up the image module](configuring-the-image-module.md).

This guide covers the results & standings module only. Setting the bot up, creating a season, adding divisions, seating drivers in teams and adding rounds are a job of their own — follow **[Setting up the bot for your league](configuring-the-core-bot.md)** for those. Where results depends on one of them, it is named and linked, not explained.

---

## A note on five words

**Points configuration** — a named table saying what each finishing position is worth, kept separately for each of the four kinds of session. `100%` and `Half Points` are the sort of names leagues use. A server can hold as many as it likes, and a season can carry several so that a race cut short can be scored differently from a full one.

**Submission channel** — a channel the bot creates by itself when a round is due to start, visible only to your league managers, in which you paste each session's classification. It is where the whole round is handled, and the bot deletes it when the round is finished with.

**The three stages of a result** — every round's results are published three times, under a label saying which stage they are at. **Provisional Results** once you finish submitting and every earlier round of the division is final or cancelled, **Post-Race Penalty Results** once your stewarding decisions are applied, and **Final Results** once appeals are closed. The tables are replaced in place, so your drivers see one post per session that changes label as the round is settled.

**Verdict** — the announcement of one stewarding decision: who, which session, what sanction, and why. It goes to the division's verdicts channel, where your league can read it.

**Settled** — shorthand in this guide for a round that has been through both review stages and reached Final Results. Several things wait for it: attendance points, the deletion of the submission channel, and the ability to amend the round at all.

---

## Before you start

**The bot must already be set up, and you need a season with divisions, teams and seated drivers.** Results are submitted round by round and scored driver by driver, so there must be rounds to score and people to score. If you have not got that far, follow [Setting up the bot for your league](configuring-the-core-bot.md) first; this guide picks up from there.

**Set the Reserve team's role, if you run with reserves.** `/team modify team:Reserve` is easy to skip and this module is where it bites: a reserve standing in for a team is only accepted in a submission because the bot can recognise them as a reserve. Without the role, the line is rejected and you cannot submit the session at all. A league with no Reserve role runs without reserves, and has nothing to do here.

**Who is allowed to run what.** Every command below also has to be run in the bot's usual command channel.

| Commands | You need |
|---|---|
| `/module enable results` and `/module disable results` | The **league admin role** |
| `/results config remove`, `/results amend review` and `/results rounds amend` | The **league admin role** |
| Everything else under `/results` — configurations, amendments, syncs, reserves | The **manager role** |
| `/results channel results`, `/results channel standings` and `/results channel verdicts` | The **manager role** |
| Reading the submission channel, pasting results into it, and every button in it | The **manager role** |
| Anything under `/images` | See the image guide |

> **Three of these cannot be undone, and they ask for more.** Deleting a points configuration removes it outright, and detaches it from a season whose placements are not yet confirmed — the bot names that season and asks first, and the season then needs another configuration before it can be approved. A season already approved and still running refuses the removal: the bot names it, and the configuration can be removed once that season has ended. Approving a mid-season points amendment overwrites the season's points entire. Amending a round that has already gone final overwrites the classification your drivers raced — it does not keep the old one. Those three ask for the league admin role; the rest of `/results` asks for the manager role, which is the role that actually runs your race weekends.
>
> The submission channel is opened to both roles, and every button in it — including the one that applies your penalties and the one that closes the round — accepts either. Pick the manager role accordingly.

---

## Step 1 — Switch it on

```
/module enable results
```

It is refused once a season's **placements are confirmed**, so this belongs alongside your other setup — with no season, or before you confirm placements. It answers at once that it is turning the module on, and updates that reply once it has. Switching it on again after it has been off first checks each results, standings and verdicts channel it kept: one deleted from the server, or given to another setting while results was off, is named under *"⚠️ Set these again"* with the command that sets it (the second is cleared from the module), and one the bot cannot use as the module needs keeps results off, the reply naming what is missing and saying to give the bot the permission, delete the channel, or give it to another setting, then run `/module enable results` again. While results is off, other settings may take its channels.

> **Switching it off is not guarded the same way — it is worse than that.** Enabling is refused mid-season; disabling is not, and deliberately so: a league whose results have become unworkable must be able to stop running them. But **disabling mid-season deletes that season's results.** Every classification you have recorded goes, every standing computed from them goes, and every results and standings message already posted is removed from its channel. Every round still waiting on results, report verdicts or appeal verdicts is closed as having run without results — which is what lets you complete the season afterwards instead of being stuck with it for ever. The opening classification posted in each standings channel when placements were confirmed is removed too. Every penalty and appeal verdict you have already announced is removed from the verdicts channel too, with the header above it: the decisions go with the results they were made on. An auto-sack or auto-reserve announcement stays, being the attendance module's, and so does a header standing over one. The "called off" note this module posted in a results channel for a round or a division you cancelled is removed as well. An amendment still open is ended and its channel deleted. Your points configurations, your division channels and your standings setting (step 5) are kept (checked when results is switched on again), and a round whose date has not yet come is left alone until it passes.
>
> **Anything the bot cannot remove, it tells you about.** A message it fails to delete — usually because it has lost a permission in that channel — stops the queue like any failed job. The bot tries it again on its schedule, and you can put the permission right and press **Retry** on the log channel's notice; see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue). Where a league admin presses **Discard** instead, the message is not counted as removed: the reply and the log channel list it with a link, and you delete it by hand. The flag, the season's rows and the closing of its waiting rounds are saved together, so a stop at any moment leaves the season completable, and the messages come down after; a stop in the middle of that is finished when the bot starts again. If something fails after the switch-off and is discarded, the reply says the season can still be completed and that some of its results, standings and verdicts may still be posted, for you to remove.
>
> The bot warns you and writes nothing until you confirm, whether or not attendance is on. The warning closes where it stands once you answer it: "✅ Confirmed. The outcome follows.", "↩️ Kept. Nothing was done from this confirmation." (**Keep it**), or, after two minutes unanswered, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/module disable results` again if it is still needed.", with no buttons left. Once you have, it tells you at once that it is turning Results & Standings off, and updates that message with what went; if it takes longer, the log channel says so. A second request before the first has started is refused. **None of it can be undone**, you will not get either module back until the season ends, and the championship your drivers raced is simply gone. Treat the decision as one you make once per season.

Nothing happens immediately. The module needs channels to post to, a points table to score with, and an approved season to work through, which are the next three steps.

> **Turning results & standings off turns attendance off with it.** Where attendance is on, the bot stops and warns you before it does anything: it names what the cascade will take — every check-in still to come, and every check-in call still posted, which is replaced by a note that it is no longer valid — and says that attendance's settings and its division channels are kept, and switches nothing off until you confirm. The reply that follows names both modules, and the log channel records the cascade as well. Where attendance was off when you asked but is switched on before the switch-off's turn comes, the switch-off is refused and nothing is changed: run `/module disable results` again, to be warned about attendance this time. Attendance also cannot be switched on until results is on, because it works out who turned up by reading your classifications. See [Setting up the attendance module](configuring-the-attendance-module.md).

---

## Step 2 — Give every division three channels

```
/results channel results   name: Division One  channel: #div1-results
/results channel standings name: Division One  channel: #div1-standings
/results channel verdicts  name: Division One  channel: #div1-verdicts
```

All three are set **per division**, so a league with three divisions sets nine channels. The first carries each session's classification, the second the two championship tables, the third your stewarding verdicts. **Each needs a channel of its own.** The bot refuses a channel already doing another job (one of the other two, the same kind of channel in another division, or anything else it posts to) and names what holds it; see [Setting up the bot for your league](configuring-the-core-bot.md#step-9--point-each-division-at-its-channels). That suits these three anyway: the standings post is replaced after every round while the results posts accumulate, and the two would read badly in one channel.

Each answers at once ("⏳ Setting the results channel for **Division One** to #div1-results. …") and updates that reply once it has run. The same request asked again while the first is still waiting is refused as a repeat. It is judged again as it starts: the module switched off, the division deleted, the season ended or the channel taken for another job meanwhile refuses it then. All three run even while the change queue is stopped at a job, which stays stopped — so a results or standings post, or a verdict, stopped for want of its channel is put right by setting the channel and then pressing Retry on its notice (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)).

**Moving the results or standings channel carries what it already holds.** The new channel is saved at once, and the reply says the tables (or standings) already up are being moved across; no sync is needed afterwards. The carry is a job of its own, behind any job stopped on the queue, and it posts as a sync does: each table or standings message goes up in the new channel first, then the old one is deleted from the channel it stood in. Standings kept as text are posted afresh in the new channel, not edited where they stand. Only the kind you moved is carried, and the verdicts channel carries nothing. Where the bot has lost its permissions in the old channel by then, Discord refuses the deletion and the queue stops until you give them back and press Retry, or a league admin discards it and each old message it left is named, with a link, for you to delete by hand. A table a league admin discards is named in the log channel under an `Incomplete` entry, with the sync that posts it. Once the tables are across, the reply gains **⚠️ Image notices** for those drawn with notices.

**Know when a move is refused, and when it carries nothing.**
- A channel that is still there is not moved away from while one of the division's rounds is being amended, nor while the season is pending completion. The reply names the amendment and its round, or the season, and what lifts it; nothing is changed. Wait for the amendment to be approved or cancelled, then move it. In pending completion the refusal holds until the season is completed: a channel that still stands keeps its posts, since the next season's divisions set their own.
- A channel that has been deleted, or that the bot can no longer post in, can always be replaced, even in either of those states, and carries nothing where its posts stood in it: they went with it. Where they still stand in an earlier channel, because a move into the one now gone is still waiting to carry them, they are carried from there into the replacement. The first time a channel is set carries nothing either.
- A carry that is no longer due when its turn comes (results switched off, the season gone to pending completion, an amendment opened, or the channel moved again) is dropped, and the log channel says nothing was carried and why. The posts stay in the old channel, for the rest of the season where it is pending completion, as the syncs are refused then. After an amendment opened, run `/results rounds sync` or `/results standings sync` once it ends to put them in the new one; after the channel was moved again, that later move carries them from where they stand, and a channel set back to the one they stand in carries nothing. Where results was switched off, the posts were taken down. A carry whose new channel has been deleted stops the queue: set a channel and press Retry.

**All three block a season.** While results & standings is on, a season cannot be approved until every division has all three, and the bot names each division that is missing one. The verdicts channel is the one people forget, because penalties are the last thing on your mind while building a calendar.

**The bot needs View Channel, Send Messages and Read Message History in each of the three**, because it posts a table again and takes the old one down by finding it; and Attach Files in a channel while that channel's aspect (results, standings, verdicts or the verdict banner) draws pictures. Each of the three commands refuses a channel lacking one, naming each permission missing and saving nothing. Confirming a season, and approving a points amendment with `/results amend review`, is refused up front, naming the channel and the permission it lacks, rather than stopping the queue part-way.

> **A division copied from another does not inherit any of them.** The copy starts with none and nothing warns you at the time — it surfaces later as a season that will not approve. Set them explicitly.

---

## Step 3 — Build your points table

```
/results config add name: 100%
```

Keep the name plain: it cannot hold an emoji, Discord formatting, a role mention, a mention of a member, `@everyone` or `@here`.

**Every command in Steps 3 to 5 is acknowledged first and answered after.** You are told at once that the change is under way, and that message is updated with the reply the command gives; a request the bot can refuse on the spot is refused as ever. If a save fails, nothing from it is saved, the reply says so and tells you to run the command again, and the queue goes on: a change to a setting never holds it up.

A configuration starts with **every position in every session worth nothing**. Filling it in is the whole of this step, with these commands:

| Command | Use it for |
|---|---|
| `/results config session` | One position in one session type. Fine for a correction, tedious for a whole table. A position below 1 or negative points are refused at once |
| `/results config bulk-session` | A whole session's table pasted into a box, one `position, points` per line. All or nothing: one bad line and nothing is applied, every bad line listed back for you to correct and paste again. A paste whose every position already holds the value pasted changes nothing and says so |
| `/results config xml-import` | Several sessions at once, as pasted text or an attached file. An import of values the configuration already holds changes nothing and says so |
| `/results config fl` and `/results config fl-plimit` | The fastest-lap bonus, and how far down the order it can be won |

**A paste into `/results config bulk-session`** holds up to 2,000 characters. Blank lines are skipped, and a position given twice takes the last value, the reply saying so.

**An import with `/results config xml-import`** sets several sessions of a configuration you have already added, in one go. Leave `file` out and a box opens for the text, up to 4,000 characters; or attach an `.xml` file, up to 100 KB. The text is laid out like this:

```xml
<config>
  <session>
    <type>Feature Race</type>
    <position id="1">25</position>
    <position id="2">18</position>
    <fastest-lap limit="10">2</fastest-lap>
  </session>
  <session>
    <type>Feature Qualifying</type>
    <position id="1">3</position>
  </session>
</config>
```

- `type` is one of the four session types below, in any capitals.
- Each `position` gives its place as `id` and holds the points.
- `fastest-lap` holds the bonus, and is for races only. Its `limit`, the lowest place that can win it, may be left out.
- **What you leave out stays as it is**, so you can import one session without touching the others.
- **An import is all or nothing.** An unknown session type, negative points, a place or a limit below 1, a bonus on a qualifying session or points out of order within a session refuse all of it, and the reply says what is wrong.
- A place given twice in a session takes the last value, and the reply warns you.

**There are four session types** — Sprint Qualifying, Sprint Race, Feature Qualifying and Feature Race — and each carries its own table, so a league that awards points for qualifying simply fills in the qualifying tables and one that does not leaves them at nothing. A normal weekend uses the two Feature tables; a sprint weekend uses all four.

**The fastest-lap bonus belongs to races only.** Setting it on a qualifying session is refused. The position limit is what stops a driver who finished eighteenth from taking a bonus point: set it to `10` and only the top ten are eligible.

```
/results config list scope: Server
/results config view scope: Server  name: 100%
```

`list` names every configuration the store holds, and under each the session types it actually carries points for — so a configuration you created and never filled in is marked as empty rather than looking complete. `view` reads one of them back in full, privately. Positions worth nothing at the bottom of the table are collapsed into a single `P11+` line rather than listed one by one.

**Both ask which store to read, and neither guesses.** `scope: Server` is what this server holds — the configurations you build and edit, and what the next season will start from. `scope: Season` is the copy the current season took when it was approved, which is what it actually scores by. The two are the same until a season is approved and drift apart afterwards, because editing a configuration from then on prepares the *next* season without touching the running one.

> **A lower position may never be worth as much as the one above it.** Give second place more points than first and the bot takes the change, then tells you the table is out of order and names the positions. The edit is not refused, because filling a table in passes through states that are momentarily wrong — setting second place before first, or repairing a table from the bottom up — and refusing them would make ordinary ways of building a table impossible to follow.
>
> **Approval is where it is refused**, and `/season placements-review` names it before you get there — the report lists every position at fault and the Approve button is withheld, so you are not offered an approval that would be turned down. Two positive values tying counts as out of order; positions worth nothing at the bottom of the table do not, being the ordinary shape of one.

> **Between seasons, use `scope: Server`.** There is no season then, so `scope: Season` has nothing to read and says so, naming `scope: Server` as the way to it. The server's own store is always readable — which is how you find out what you already hold before starting your next season setup, and how you look up the spelling of a name `/results config append` has just refused.

---

## Step 4 — Attach configurations to the season

```
/results config append name: 100%
/results config append name: Half Points
```

Building a table does **not** put it in your season. Attaching it does, and it can only be done before the season's placements are confirmed — once approved, both `append` and `detach` are refused.

**Attach as many as you will need.** On race day the bot offers you the attached configurations as buttons and you pick one **per session**, which is how a race stopped at half distance gets scored differently from the qualifying session that preceded it. Attach one only, and the bot picks it for you without asking. Attaching a configuration that is already attached changes nothing, and the bot says so.

**A season cannot be approved with nothing attached**, nor with an attached name that no longer exists, nor with a table that is out of order. Those are the three things this module adds to approval beyond the channels, and all are checked against the configurations as they stand when you press Approve — not against the season's copy, which is taken only once the approval has passed every gate.

**At approval the season takes its own private copy of every attached table.** From that moment the season is sealed off: editing the server's `100%` afterwards changes nothing about the running championship, and the copy is what every round is scored against. Changing a running season's points is a separate job, described under [Correcting something afterwards](#the-points-system-itself-mid-season), and it is deliberately harder.

> **A name you mistype is refused on the spot.** `/results config append` checks the configuration exists before attaching anything, so a typo is told to you at the moment you make it rather than becoming a season that cannot be approved. If you have an older season carrying such a name already, `/season placements-review` names it and approval refuses on it, saying which one is missing and how to put it right.

---

## Step 5 — Decide what the standings show and keep

```
/results reserves toggle division: Division One
```

Reserves are **shown by default**, and this is set per division. Hiding them is a presentation choice and nothing more: a hidden reserve still scores exactly as they did, their points still count towards the team whose car they drove, and unhiding them puts them back in the table with everything they earned. The toggle posts nothing by itself: it shows in the next standings posted, or at once if you run `/results standings sync`.

Every driver seated in a **team** appears in the drivers' table from the start of the season, on nothing, whether or not they have raced yet, and every team appears in the constructors' table on the same terms. A driver sitting in Reserve appears only once they hold points or have been entered in a session's results, a non-start included, which is the other half of why this toggle exists.

> **Pressing it twice quickly is safe.** The toggle flips from the state it read when you pressed it, so a second press made before the first was carried out asks for the same state: it is refused as a repeat while the first waits, and the bot answers that nothing changed once it has run.

> **Decide before the last round.** The toggle is refused once every division of the season is done — with the racing over, the display is settled and the final classification is drawn next. It is refused on a completed or cancelled season too.

**Choose what each standings channel keeps.** A standings channel keeps every round's standings, with the opening classification above them, unless you say otherwise:

```
/results standings keep rounds: Only the latest
```

With **Only the latest**, each round's standings replace the previous round's once posted, and Round 1's replace the opening classification, so the channel holds one table. The final classification is still posted beside the last round's, and every round's results stay posted. **Every round** is the default and puts every round's standings back. It is one setting for the league, not for a division, and it is kept when you switch results off and on. Where standings posted again are drawn with notices, your reply gains them under **⚠️ Image notices**, a division at a time.

- **It changes the channels at once.** Each division of the season, a called-off one included, gets a job on the change queue: switching to *only the latest* posts the division's latest round's standings again and then deletes every earlier round's and the opening classification; switching back posts every raced round's standings again, Round 1 to the latest, without the opening classification. A division with nothing raced yet is left as it stands.
- **A division with an amendment open is left alone,** and the log says so: the amendment's repost applies the setting when you approve it, or `/results standings sync` does once it has ended.
- **A standings channel that is gone, or one the bot cannot post in, stops the queue.** Put the channel right, then press **Retry**.
- **Unlike the toggle above, it works at any time results is on,** pending completion included. It is refused only while results is off.

---

## Step 6 — Decide between text and pictures

Out of the box, everything this module posts is a text table. The image module turns three of them into graphics and adds a fourth of its own, each switched separately:

```
/module enable images
/images config toggle aspect:Session results
/images config toggle aspect:Standings
/images config toggle aspect:Verdicts
/images config toggle aspect:Verdict banner
```

`results` replaces each session's classification, `verdicts` replaces the stewarding announcements, and `Verdict banner` replaces the written header above the run of verdicts a review produces, naming the round they were taken on. Follow [Setting up the image module](configuring-the-image-module.md) for the order — the drawing files, the flags and the badges. Results and standings each need **two** drawing files, one per kind of table, and either half can be broken on its own.

> **The verdict banner comes at a cost worth weighing.** Its message carries no words at all, so
> searching your verdicts channel for "Round 8" stops finding that round's verdicts — the attachment's
> filename is all a search has to go on. Leave it off if your stewards look decisions up that way: the
> header is then written out in text, which they can search. The full trade-off is under *Step 6* of
> [Setting up the image module](configuring-the-image-module.md#step-6--choose-which-outputs-become-pictures).

> **`standings` posts two pictures where the text posts one message.** The driver standings go first and the constructor standings after, each a picture posted with no message text, its lifecycle label drawn on it. They are redrawn and replaced on every occasion the textual standings were reposted before. Either championship can fail on its own: the one that failed is posted as text, that section by itself, and the one that drew is left alone — so you never read the same table twice.

> **A picture never delays or changes a result.** Scoring, standings, penalties and verdicts all happen exactly as they would with the module off; the drawing is made afterwards, and a drawing that fails falls back to the text table, and the log channel says which picture failed, for which round and division, why, and what puts it right (usually the template: fix it, then run `/results rounds sync` or `/results standings sync`, or, once every division is done, amend the round with `/results rounds amend`; for a verdict, amend the round; where the line says the fault is in the bot, the detail is in the host's log, and the same command posts the picture once it is cleared).

> **A results drawing file with fewer rows than your division needs falls back to text.** Nothing refuses a driver over it — the bot would rather post the full table as text than a picture quietly missing the last two drivers. Check the row count against your biggest division and your longest calendar.

> **The standings drawing files are the exception: they refuse.** Like the attendance sheet, the driver standings file is counted before a driver is seated, and `/driver assign` is turned away if the division would outgrow it — with the assignment unapplied, so nothing is half-done. The constructor standings file cannot be outgrown by seating a driver, so it is checked at `/season placements-review` instead, alongside the round columns of both files against your longest calendar. Each file is named separately in what you are told; they are two drawings and only one of them may be the one to enlarge.

---

## Step 7 — Try it without waiting

You are not going to wait for a real race to find out whether your points table is right.

```
/test-mode toggle
/test-mode roster add ...
/test-mode advance
```

A fake driver is created unseated: sign it up with `/signup start`, approve it, and seat it with `/driver assign` before placements are confirmed — see [Test mode](test-mode.md#a-workable-order).

`advance` fires the next thing due, and when that is a round's start it opens the submission channel there and then, in the real channel, with the real wizard. Nothing about it is a simulation except the drivers.

Two things about test mode matter here specifically. **Enabling it attaches points configurations to your season** — on a server that holds no points configuration at all, it creates and attaches `Standard` and `Half Points`, so a season can acquire a points table as a side effect of flipping a flag. A server that holds any configuration, of any name, is left untouched: attach your own with `/results config append`. Enabling is the only time it does: detach them and the season needs a configuration attached again, with `/results config append`, before it can be approved. And `/test-mode roster list` gives you the mention strings for your fake drivers, which is the only practical way to type a classification for twenty of them.

See [Test mode](test-mode.md) for the whole picture.

> **Test mode is a core feature.** How a season is put in it and what ending it does are in [Test mode](test-mode.md); this guide covers only what it changes here.

> **A round whose results are still to be pasted blocks `/test-mode advance`.** The refusal tells you which round is waiting. Once its results are in, `advance` moves on to the next step whether or not you have finished its penalty and appeals stages, as the next round of a real season would come round regardless.

---

## What race day looks like

**The submission channel appears when the queue reaches the round's opening**, which is its scheduled start time unless the league's queue is stopped or busy: a round whose start falls while the queue is stopped stays not run, and can be cancelled, until the queue clears. Its opening cannot be discarded, only retried, and neither can the clearing, at a restart, of a submission cut short: without either the round would take no results. The channel is named for the season, the division and the round, and visible only to holders of the manager role and the league admin role. **Its opening message pings the manager role**, the one that enters results, and no other: your drivers cannot see the channel, and a league admin who does not also hold the manager role is not pinged.

**The bot asks for one session at a time, in order** — Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race, skipping the two sprint sessions for a weekend that has none. You cannot skip ahead or go back; each session is asked for, taken, and then the next one is asked for. The exact layout for each is under [How to write the results](#how-to-write-the-results), and the bot repeats it above every prompt.

**Paste the whole classification as one message**, one driver per line. What the bot insists on:

- Every driver **mentioned**, and holding a confirmed seat in that division **when the round started**. A name typed as text is not a driver. Seat drivers before the round starts: one seated or confirmed afterwards cannot be entered, while one sacked, released or moved since still can.
- Every team **typed by its shorthand**, never mentioned as its role, and never the Reserve team — a reserve is submitted under the team whose car they drove.
- **No more than two drivers per team**, counting a reserve standing in for it.
- **Every time written exactly**: a dot and exactly three digits after it (`1:23.456`, `58.123`, `1:02:03.456`), with seconds and minutes after a colon under sixty. `1:75.000` is refused as the typo it is.
- **On a DNF, DNS or DSQ row, a Fastest Lap that is `N/A` or a time written that way** — anything else is refused, naming the row and the cell.
- **Lines running from 1st to last**, positions 1, 2, 3… with no gaps — a paste whose lines are out of order is refused, naming the first line out of place — and the order of outcomes respected: classified runners first, then lapped ones, then DNF, then DNS, then DSQ.
- **In a race, no total time faster than the winner's.** A gap typed without its `+` is the usual cause: `5.321` reads as a race finished in five seconds, and is refused.
- **A driver under the team they were seated in when the round started.** Reserves are the exception, and a wide one: a driver who was a reserve then may be submitted under any real team. But not a *different* one in different sessions of the same round — a driver's team must agree across every session of a round, and a submission disagreeing with one already recorded is rejected, naming the driver, the team the earlier session recorded and that session as the round names it (*Race*, or *Feature Race* on a sprint round).
- **On a qualifying session, a tyre the game actually offers** — `Soft`, `Medium`, `Hard`, `Intermediate` or `Wet`, and nothing else. Write them however suits you: case, spacing and punctuation are ignored, and each answers to its plural and its single letter, so `softs`, `S`, `Inter` and `ExWets` are all understood. Whichever you type, the bot records the proper name and draws the right tyre on the graphic. Leave the column blank, or put `N/A`, where you did not note one — that is not an error.

**Your paste is marked ⏳ at once and answered when its turn comes.** The bot saves it, or refuses it, and asks for the next session on the submission's own lane of the queue, so it holds up no other round, and a stop in the league's queue does not stop a paste. Only one message at a time: if you type again while an earlier one still waits, the new one is deleted at once and a note says the earlier one is still waiting and this one was not taken. A timed wait runs from when the bot showed the prompt, so a paste typed in time counts though its turn comes later. Every button press in the channel is acknowledged to you privately as under way, and the acknowledgement updated with what became of it. If a post Discord refuses stops the submission, the stop notice in the log channel names the channel, and pings the league admins unless another conversation's stop notice already stands; the channel holds still, with your ⏳ messages waiting, until a league admin presses **Retry** or **Discard** (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)). A refused paste, and a paste turned away, are recorded in the log channel with the others, the one turned away without its text.

**A rejected block is answered with every mistake that can be judged, and asked for again.** A row that cannot be read hides no other mistake: every row that can be read is still checked for repeated drivers, seats, teams, the team recorded in another session and more than two drivers in a team, a driver listed twice counting once towards that, and the `FL:` line's driver is listed last among them. A missing position waits until every row can be read, and a wrong order, of the lines or of the outcomes, until the positions are sound too, so those can still turn up on a later try. So can a shared fastest lap, which is mentioned only once every row can be read, and is listed last. A list too long for one message arrives over several. Nothing is lost, you correct the message and paste it again, and a submission's or resubmission's paste, accepted or refused, goes to the log channel up to its first 500 characters with the season, division, round and session named — which is what you go back to when somebody disputes what was submitted. The text of a paste sent to an amendment, or turned away because an earlier one waits, is not logged, though its refusal is.

**Cancelling a whole round is a different thing, done with `/round cancel`.** The results channel then gets a silent note that no results are coming for it, and the standings channel a silent note that the standings do not change for it — they sit in the channels and ping nobody — and no submission channel opens. They are posted at the round's own time, in place of the submission channel's opening, or at once where that time has passed. `/division cancel` and `/season cancel` post the results note for everything still to come, at once. The note is posted only while this module is on. **Each of the three also posts the division's latest standings again**, after the results note where that is posted at once (a round called off ahead of its time has its notes wait, and the repost does not), as pictures with every cancelled round veiled or as text where pictures are off, the old messages deleted once they stand; a division with no round raced yet has its opening classification posted again instead, listing the drivers seated now, and one whose latest raced round's standings were not posted is left alone. One a league admin discards is named in your reply, with `/results standings sync` to run while the season is being raced, or re-running the round's amendment while it is pending completion; for a season's cancellation, and for an opening classification at any time, the earlier post stands and no command posts it again. A round whose start has passed can still be cancelled until its results are entered, and while its submission channel is open only so long as nothing has been accepted in it. `/round cancel`, `/division cancel` and `/season cancel` all refuse once a session's results, or `CANCELLED`, have been accepted, naming the round, so finish the submission if you mean to keep them. Cancelled with nothing accepted, the channel is deleted, and anything typed into it meanwhile is refused.

**A session that was never run is typed as `CANCELLED`.** That records the session as cancelled, posts a note to the results channel saying so, and moves on. A round where you cancel every session finishes there and then: the channel closes, and no results, standings or review follow. The round ends **cancelled**, in a step that cannot be discarded, only retried, since otherwise it would hold its division open and the season could not be completed. It is announced as `/round cancel` announces a round — the check-in notice, the silent notes in the forecast, results and standings channels, the calendar struck through, and the check-in record in the log channel where attendance is on — but its check-in call and forecasts come down a day after the round, as any round's do, or with its division or season where that is cancelled first. Anything you discard there is named in the log channel alone, with what puts it right. If you resubmit a round and enter every session as `CANCELLED`, its earlier standings are withdrawn and the later rounds' standings are worked out again without it.

**Then you choose the points configuration for that session**, from a button for each one attached to the season — or, when only one is attached, the bot picks it for you and says which it chose. The first press chooses: a later press of those buttons, yours or another manager's, is refused, seen only by whoever pressed it, naming the configuration already chosen (or being chosen, while the first press is still going through), and the message keeps the first choice. A choice that is refused or fails puts the buttons back, for you to press again, unless it was refused because the session was entered meanwhile, which closes them instead. Once a session is entered, any other set of buttons still offering its configurations (from an earlier paste of the same session, say) closes in place, saying "ℹ️ This choice is closed: the Feature Race of round 3 (Pro) has been entered."; a press made just before it closes is refused, seen only by you, and saves nothing. Typing `CANCELLED` for the session closes them the same way.

> **Nothing is taken while another round of the division is being amended.** A paste, a `CANCELLED` and both review approvals are refused, naming the round and the amend channel — the channel stays open, and nothing you staged is lost. Try again once the amendment has finished: it ends when approved, or is undone once half an hour has passed since its corrections were pasted, give or take the few minutes the bot takes to notice. Your submission posts standings, and they would otherwise publish corrections nobody has approved yet. A penalty review that opens or comes back meanwhile posts no results or standings for the same reason. Where not all of them had gone out, its prompt says so, and approving the reports posts them.

**When the last session is in, the round is published as Provisional Results.** The classifications go to the results channel and both championship tables to the standings channel, and the submission channel turns into the penalty review described next. Where you finished the last session by pressing a points configuration button, your private reply to it gains the **⚠️ Image notices** of the provisional results and standings once they are up, after a resubmission too; a last session entered by a paste alone has its notices in the log channel only. A paste answers nobody, so the submission channel itself says that the provisional results and standings are being posted and the penalty review follows, with its job number, and says which job the queue is stopped at where it is. The review opens as a change on the queue, the results and tables first and the review prompt only after them, so a post Discord refuses holds the prompt back, and stops the queue like any failed job: see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue).

**A round is published only once every earlier round of its division is final or cancelled.** You can enter its sessions before then. With the last one in, nothing is posted and no review opens: the submission channel says *"⏳ Every session of this round is in, but its initial results cannot be posted yet: they wait for **round 3** to be final or cancelled. The bot then posts them and opens the penalty review by itself."*, naming every round it waits for, and says so again as they change. When the last of them is made final, is cancelled, or is moved after this round with `/round amend`, the bot posts the results and standings, opens the review and takes that message down, with nothing to press. Several waiting rounds go one at a time, in their order. A round whose every session was `CANCELLED` does not wait. Meanwhile the round still awaits its results: it can be neither amended nor cancelled, anything typed in its channel is left alone, and no sync or other repost publishes it.

> **A restart mid-submission costs you everything you had already pasted for that round.** The bot deletes the part-finished channel, discards the sessions already submitted, and opens a fresh submission from the first session, telling the log channel it has done so. Sessions from other rounds are untouched. This holds only for a round whose last session was not yet in. Once the last paste is in, the review's opening is on the queue and a restart finishes it, whether it was waiting, running or stopped. A round waiting for an earlier one keeps its sessions and channel, and goes on waiting. If the part-finished channel cannot be deleted and a league admin discards that job, the log channel names the channel, for you to delete by hand; no record of it is kept.

> **So does deleting the channel before the last session is in**, without waiting for a restart. The bot clears the sessions entered, opens the submission again in a new channel from the first session, mentioning the manager role, and tells the log channel. One deleted while the bot was stopped is replaced when it starts.

---

## How to write the results

One line per driver, six fields to a line, separated by commas. The layout is the same for a first submission, a resubmission and an amendment.

**Every time has a dot and exactly three digits after it,** a penalty or a gap included: `5.000`, not `5.0`. **The drivers go in order, from 1st to last:** those who finished, in a race those a lap or more down after the ones on the lead lap, then every `DNF`, then every `DNS`, then every `DSQ`.

### A race

```
position, driver, team, total time, fastest lap, time penalties
```

| Field | What to write |
|---|---|
| Position | `1`, `2`, `3`… |
| Driver | A mention of the driver |
| Team | The team's shorthand, such as `IND`, in any capitals |
| Total time | For the winner, the race time: `1:23:45.678`. For everyone else, the gap to the winner, with a `+`: `+5.321` or `+1:05.321`. For a lapped driver, `+1 Lap` or `+2 Laps`. For a driver who did not finish, did not start or was disqualified, `DNF`, `DNS` or `DSQ` |
| Fastest lap | A lap time, `1:24.000`, or `N/A` |
| Time penalties | The seconds the game itself added, `5.000`, or `N/A`. The total time already includes them |

```
1, @Driver,  IND, 1:23:45.678, 1:24.000, N/A
2, @Driver2, ECH, +5.321,      1:24.512, 5.000
3, @Driver3, IND, +1 Lap,      1:25.100, N/A
4, @Driver4, ECH, DNF,         1:26.004, N/A
```

Among lapped drivers, nobody may stand above a driver who is fewer laps down. Keep the `+` of a gap: a time without one is a total time, and one faster than the winner's is refused.

### A qualifying session

```
position, driver, team, tyre, best lap, gap
```

| Field | What to write |
|---|---|
| Position, driver, team | As for a race |
| Tyre | `Soft`, `Medium`, `Hard`, `Intermediate` or `Wet`, or `N/A` or nothing where you did not note it |
| Best lap | A lap time, `1:20.456`, or `DNF`, `DNS` or `DSQ` |
| Gap | `N/A` for the first driver, and for anyone without a lap. For everyone else, the gap to the first: `+0.333` |

```
1, @Driver,  IND, Soft,   1:20.456, N/A
2, @Driver2, ECH, Medium, 1:20.789, +0.333
3, @Driver3, IND, Soft,   DNF,      N/A
4, @Driver4, ECH, N/A,    DNS,      N/A
```

### The `FL:` line

Where two or more drivers share the fastest lap of a race, add one line saying whose it is, either first or last in the paste:

```
FL: @Driver
1, @Driver,  IND, 1:23:45.678, 1:24.000, N/A
2, @Driver2, ECH, +5.321,      1:24.000, N/A
```

It says who holds the fastest lap, whatever the times say. The driver must be in the results with a fastest lap written. Give one such line, not one at each end, and none for a qualifying session: a paste that breaks any of these is refused.

**A race paste in which drivers share the fastest lap, with no `FL:` line, is refused,** naming every driver who shares it, a disqualified one included. The bot never picks one of them. In an amendment this refusal ends the amendment, as any does. A tie on a slower lap needs no line.

---

## Settling the round: penalties, then appeals

The submission channel stays open, and there are **two** stages to get through. Both are worked entirely from buttons; anything else typed in the channel is deleted with an explanation, except while you are resubmitting the round's results.

### Stage one — post-race penalties

The prompt carries five buttons:

| Button | What it does |
|---|---|
| **➕ Add Penalty** | Opens one form at once. Choose the session from the round's own, and the driver from the drivers in the round's results (typed by account name, test name or mention where the round has more than 25, a bare ID being refused), then give the sanction, a description and a justification. A driver absent from the chosen session's results is refused, naming the session. A form you close without submitting leaves nothing behind |
| **No Penalties / Confirm** | Move to approval with no penalty applied. If you have penalties staged, it asks whether you really mean to discard them, and the question, with **🗑️ Clear and proceed with no penalties** and **Keep it**, closes where it stands on either and when it lapses, with the cancel and the lapse recorded in the log channel. **Keep it**, or a lapse, says only that nothing was done from that confirmation, the lapse adding to press **No Penalties / Confirm** again if it is still needed. Staged attendance pardons are kept |
| **✅ Approve** | Commit what you have staged, immediately. It is greyed out while no penalty is staged, even with pardons staged — finish with **No Penalties / Confirm** instead |
| **🔄 Resubmit Initial Results** | Start collecting the whole round again from the first session. The results already submitted stay in place until the last session is in |
| **🏳️ Attendance Pardon** | Only useful with the attendance module on — see [its guide](configuring-the-attendance-module.md) |

Each staged penalty also gets its own **Remove** button, so you can take one back without clearing the list. Each staged attendance pardon gets a **Remove Pardon** button in the same way.

**A penalty a negative sanction takes back cannot be removed from under it.** Where removing a penalty would leave the driver with more time taken back than penalties in that session, counting what they were given in the game, **Remove** is refused and nothing staged changes: *"❌ Removing this **+10s** would leave @Liam with more time taken back than penalties in the **Race**. Remove #2 (**-10s**) first."* Remove what it names, newest first as listed, then the penalty.

**With attendance on and a limit set, the prompt warns of what approving does.** After the pardons it lists, under **Attendance limits reached on approval (N):**, each driver approving carries to or over the auto-reserve or auto-sack limit, with the sanction, and the approval question carries the same. A pardon you stage or remove redraws it, so pardon first, then approve. At a division's last round the lines say that no sanction applies. See [the attendance guide](configuring-the-attendance-module.md#step-6--decide-whether-the-bot-acts-on-its-own). **A prompt longer than Discord's 2,000-character message arrives as several**, in order, with the buttons on the last; nothing is cut, and the parts are redrawn, replaced and taken down together.

**Resubmitting keeps the round's results until you have replaced them.** Pressing it discards anything you have staged, pardons included, takes the prompt and any approval message down, and asks for every session again in the same channel, the same way as the first time. Until the last session is in, the results, tables and standings the league is looking at are the ones you already submitted — then the new ones replace them in one go, each amended table taking the place of the one it amends and the earlier one coming down after it, and are published as Provisional Results again, as the first time. The bot keeps the results replaced, and those replacing them, in its own record, which no command shows. Once the last session is in, the channel says that the provisional results and standings are being posted and the penalty review follows, with the number of the job that replaces the results, and says which job the queue is stopped at where it is; with every session `CANCELLED`, no review follows and this is not said. The job that marks the resubmission under way cannot be discarded, only retried, since without it its pastes would be refused and its review left with no prompt. Changed your mind part-way? The announcement carries a **Cancel** button: it stops the resubmission, leaves the earlier results exactly as they were, and brings the prompt back. The penalties and pardons you had staged do not come back with it; the log channel lists each one, should you want to stage them again. Once the prompt is up, and not before, the bot posts *"↩️ **Resubmission cancelled.** The earlier results stand."* in the channel and records the cancel in the log channel.

**A resubmission fails where a league admin discards a job it needs**: the one that replaces the round's results, or one that asks for a session, the first or a later one, whether after a session was accepted or refused or after a points configuration was chosen. It then ends as a cancelled one does: the earlier results stand, every session you had entered again is lost, the **Cancel** button comes down, any points-configuration buttons still standing close, and the penalty review's prompt comes back at once, without the penalties and pardons you had staged. Once the prompt is up, and not before, the bot posts *"⚠️ **Resubmission failed.** The earlier results stand, and any session entered again was not kept. Press **🔄 Resubmit Initial Results** to start over."* in the channel and records the failure in the log channel. Where the discarded job was the request for the first session, the log records it as the failure of the **Resubmit Initial Results** button, naming who pressed it, and their reply says that the resubmission failed. Where it was the request that followed a points configuration chosen, your private reply to that button adds that the resubmission then failed. Either reply, to **🔄 Resubmit Initial Results** or to a points configuration button, says that the resubmission had already ended where something else, such as **Cancel**, ended it first. If the queue for the league is itself stopped, the prompt comes back once that clears, and a session pasted meanwhile is lost. Discarding any other job of a pasted session ends nothing: the session is still expected, and you paste it again. **Cancel** pressed while one of these jobs is stopped ends the resubmission as cancelled instead. A stopped request for a session is then not posted, retried or not, and the prompt comes back once that job is tried again or discarded. **Cancel** pressed while the replacement is stopped waits behind it, and takes effect only if that job is discarded.

> **A restart during a resubmission loses what you had pasted, not the round's results.** The earlier results stand and the prompt comes back, with a note in the channel. Press **🔄 Resubmit Initial Results** again to start over. The log channel records a lapse, naming who started the resubmission. **Cancel** works at any step, including while you are choosing a points configuration. However a resubmission ends, by **Cancel**, a restart or a failure, any points-configuration buttons still standing close, saying the resubmission ended.

> **Deleting the submission channel during a review does not lose the round.** The bot creates a new one at once, with the same name, category and access, posts the penalty or appeals review in it and tells the log channel; nobody is pinged. The results and standings are kept, and not posted again where they were already posted. Anything you had staged is lost: stage it again. A resubmission under way ends as at a restart, the earlier results standing. A channel deleted while an approval is under way does not stop it: after the penalty approval the appeals review stands in the new channel, and after the appeals approval the round is final and needs none. The channel of a round waiting for an earlier one is replaced too, its results kept, and says again which rounds it waits for. One deleted while the bot was stopped is replaced when it starts.

**Every press on the review is written to the log channel**, naming you, the round and what was staged, removed or cleared. **No Penalties / Confirm** posts its approval message and writes its line only once the message is up: if the bot cannot reach the channel it tells you so instead, and you can press it again once the channel is repaired.

**A sanction is `DSQ` or a number of whole seconds**, positive or negative — `+5s` for the usual thing, `-3s` to give time back, `DSQ` to drop a driver to the bottom of the classification. Qualifying sessions take `DSQ` only, or the `NFA` below. The bot refuses a negative penalty larger than the penalties that driver actually holds, and one that would leave them with a negative race time. Fractions of a second are refused: five and a half seconds cannot be given here.

**To clear a driver, enter `NFA` — no further action.** Use it when you looked at an incident and decided no penalty follows. It changes nothing in the results, and the verdict it posts names the driver and the incident and reads **No further action** where a sanction would stand, so your league reads it as the all-clear it is. It works in qualifying sessions as well as races. A penalty of `0` seconds is refused, with a reply pointing you here: it would be published as a sanction.

**Both the description and the justification are published.** They go into the verdict your whole league reads, one too long for a single message arriving as several, so write them as though the driver will quote them back at you — because they will. This is the opposite of an attendance pardon, whose justification is never shown to the league.

**Write plain text, and name drivers, never a group.** Either text may mention the other driver in an incident. One that mentions a role, `@everyone` or `@here` is refused, with a reply saying which text holds it, and you fill the form in again. A verdict tells the drivers it names and nobody else. An emoji is refused the same way, your server's own or a standard one, and so is Discord markup: bold, italics, a heading or quote line, a masked link, or a channel, time or command mention. A verdict drawn as a picture can show none of them. A tick, a star or an arrow typed as plain text is fine, and so are a plain list and a bare link.

**Approving is one click.** **✅ Approve** commits there and then, with no second confirmation, as a change on the queue. You are told at once, in a reply only you can see, that the approval is under way, with its job number, and the reply is updated when it is done: *"✅ Round 3's reports are approved (Division 1): 2 penalties applied. Its appeals review is posted below."* Where only pardons were staged it names the pardons granted, and where nothing was staged it says so. Check the staged list before you press it, because nothing will ask you again.

**The approval is saved whole, then posted.** The first job applies every penalty, recomputes positions, times and points for the sessions affected, records the round's attendance where that module is on, brings this round's standings and every later round's up to date and moves the round on, all in one save. If any of it fails, points that cannot be recalculated included, **nothing at all is changed and the review stays open**: the queue stops at that job, and a retry that goes through carries the approval on by itself. Only where a league admin has discarded the job does the review come back with a fresh prompt, for you to press **✅ Approve** on again. Only after the save does the bot post the verdicts, one per decision, beneath a heading in the verdicts channel, then the attendance sheet and any sanction the round triggers, with the lineups they change, then republish the round as **Post-Race Penalty Results** and post each later round's standings, and last the appeals prompt. The tables come after the sanctions so that they show the seats as the sanctions leave them. The prompt and the approval message come down once the republication is up. A job that fails after the save stops the queue and is retried, except the appeals prompt, which stops only the round's own lane; either way the penalties stand, and you do not approve again. The approval's last job, which closes the review, cannot be discarded, nor can the jobs that open the review and its prompt, or the appeals review's: Discard on one is refused, saying the round could be left in its review with no prompt, never final, until the bot restarts. Press **Retry**.

**Pressing approve twice applies nothing twice.** A second **✅ Approve** while the first is in hand, whether waiting, running or stopped on a failure, is refused with *"⏳ This round's reports are being approved. Its appeals review is posted below once they are."* and so is every other button of the review.

**What you stage is shown in its turn.** Staging a penalty, a pardon or a correction, removing one and clearing them are jobs on the round's own lane of the queue, and so is the redraw of the review that shows them. **✅ Approve** pressed before a staging has appeared is refused with *"⏳ A change to this review is still being shown. Press Approve once it appears."*, and one pressed on an approval message that has since been replaced is refused too. Each change is judged again as its turn comes, and one that no longer holds by then is refused: a negative sanction whose penalty was removed ahead of it, say, or the **Remove** of a penalty that a negative sanction staged ahead of it now takes back. A staging made while the round's lane is stopped is kept and shown when it clears; a restart still loses what was staged.

The second prompt you may have seen — **✏️ Make Changes** alongside **✅ Approve** — belongs to **No Penalties / Confirm**, not to approval. It is what the bot shows when you say you are finishing with no penalty applied, so that a list you had staged is not discarded without being asked about. It lists any attendance pardons you have staged, which its **✅ Approve** grants. It stands for the review exactly as it was when it appeared: stage or remove anything, or press **✏️ Make Changes**, and it is taken down. Press **No Penalties / Confirm** again when you are ready.

**A button left over from an earlier stage does nothing.** If you still have a penalty prompt or approval message on screen after the penalties were approved, during a resubmission, or after a newer prompt has replaced it, pressing it gets a reply saying why, and nothing changes. Use the prompt the channel is showing now. This holds after a restart too: the bot puts the review back and deletes the old prompt, approval message included, and a press on any button of the old ones in the moment before is refused, seen only by you, with "⛔ This is no longer in use. Nothing was changed."

**This is also the moment attendance charges anybody.** If you run the attendance module, approving this stage is what closes the round's attendance, posts the sheet and fires any automatic sanction — which is exactly why the module waits this long.

### Stage two — appeals

A second prompt appears in the same channel, with the same shape: **➕ Add Correction**, **No Changes / Confirm**, **✅ Approve**, and a Remove button per correction, refused as in stage one where removing a correction would leave a driver with more time taken back than penalties. On an amendment it also carries the attendance warning, below, and arrives as several messages where it is too long. A correction takes the same values as a penalty and is the place to undo one on appeal — a `-5s` against a driver who was given five seconds unfairly, or a `DSQ` upheld. An appeal you turn down can be closed with an `NFA`, which posts a verdict saying no further action follows.

**Approving here finishes the round.** It is a change on the queue, and you are told at once, privately, that it is under way, with its job number; the reply would be updated to *"✅ Round 3's appeals are approved (Division 1): 1 correction applied. The round is final."* The approval deletes the submission channel your reply stood in, so the outcome is posted in the interaction channel instead, as one line that pings nobody and names the round, the division and who approved — *"✅ Round 3 (Pro) is final: its appeals were approved by @Alex, 1 correction applied."* — with anything not done and the image notices beneath it. **✅ Approve** on the prompt commits on the first click. **No Changes / Confirm** does not: it asks first, as it does in stage one, below.

The corrections, the recalculated points, every later standing, the round's final state and the closing of its submission channel's record are saved together, before anything is posted, so a stop after the save leaves a final round with no review to restore. The bot then republishes everything as **Final Results**, each table before the message it replaces comes down, posts a verdict for each correction beneath one heading, and **deletes the submission channel**.

**A round with nothing to appeal is two clicks** — **No Changes / Confirm**, then **✅ Approve** — and most rounds will be. **No Changes / Confirm** posts an approval message in the channel, *"✅ **No corrections staged.** Approve to finalise the round with no correction applied."*, with **✏️ Make Changes** and **✅ Approve**. Nothing is reposted and the channel stays until you press **✅ Approve** on it. **✏️ Make Changes** takes it down and returns you to the appeals review with your list intact. Staging a correction withdraws it, and pressing **No Changes / Confirm** again replaces it. On an amendment it says **Approve** commits the amendment, and carries the attendance warning where somebody reaches a limit. With corrections staged, **No Changes / Confirm** asks first whether to discard them, and the question closes where it stands, as the penalty review's does. **🗑️ Clear and proceed with no corrections** clears the list and then posts the approval message, so nothing is committed by that press; if the channel cannot be reached it is refused before anything is cleared. **Keep it** is answered in place and recorded. **Keep it**, or a lapse, says only that nothing was done from that confirmation, the lapse adding to press **No Changes / Confirm** again if it is still needed.

**A picture drawn with notices is named in the reply.** Approving either stage ends its reply with **⚠️ Image notices**, listing each picture it drew that came back with notices (the session results, the standings, the verdicts and their banners, the attendance sheet, a lineup a sanction redrew), each with a *see them in the log* link and its notices beneath.

**Pressing approve twice applies nothing twice.** A second **✅ Approve**, on the prompt or on the approval message, while the first is in hand, whether waiting, running or stopped on a failure, is refused with *"⏳ This round's appeals are being approved."*, and once the approval is under way **No Changes / Confirm**, **➕ Add Correction**, **Remove** and the approval message's **✏️ Make Changes** refuse too and change nothing. The corrections are applied once, even where the appeals review is posted again after a restart. If the appeals prompt could not be posted when you approved stage one, the round's own lane of the queue stops there, not the whole queue, and the bot tries again like any job. Where a league admin discards it, your reply to the approval, while it can still be updated, says the reports are approved and that the appeals review could not be posted; after that, only the log channel says so. The log shows the approval as `Incomplete`, and the bot posts the appeals review again at once, as a change of its own. A review whose save, opening or prompt is discarded likewise comes back at once with a fresh prompt, in place of the dead one.

> **Nothing about the round can be amended until both stages are done.** `/results rounds amend` refuses a round that has not reached Final Results and tells you so. It refuses a round of a division that has any job of a review on the queue too: see [A round is not amended while its division has a job on the queue](#a-classification-that-was-wrong).

---

## How the standings are worked out

**Points come from the table you attached, by finishing position.** A driver who did not start, or was disqualified, scores nothing. A driver who retired scores no position points but can still take the fastest-lap bonus, which is deliberate.

**The fastest-lap bonus goes to the lowest lap time in the block you submitted**, provided that driver finished inside the position limit. Where two or more drivers share that time, put `FL: @Driver` (a driver who has a recorded fastest lap; one with `N/A` is refused) on its own line above or below the classification to say who gets it (race pastes only; one such line, not one at each end; a qualifying paste carrying one is refused) — see [the `FL:` line](#the-fl-line). Where they share it and the line is missing, the paste is refused. Disqualifying the holder forfeits the bonus and gives it to nobody.

**The posted table and picture name who set the fastest lap, whether or not it scored.** A driver outside the points, a retirement, or the holder in a sprint that awards no bonus is still shown in the fastest-lap colour; only the points column says whether the bonus was earned. A driver who was disqualified or did not start is passed over, and the next fastest lap is named in their place, with no bonus passed on. Where drivers still in the running share that next lap, nobody is named: the table has no *Fastest lap* line, and the picture no fastest-lap block and no row in the fastest-lap colour.

**Both tables rank on points first**, then on a countback: most wins, then most seconds, then most thirds, and so on. If two are still level, the one who reached the higher position **first** wins the tie, and after that a driver who has raced at all ranks above one who has not.

**When even that separates nobody, the order is stated rather than raced for.** Two drivers on nought at the start of a season is the ordinary case. They are ordered alphabetically by team — the reserve team after every named team, and a driver who holds no seat in the division after the reserves — then alphabetically by driver within the team, drivers being ordered on the name the table draws them under. Where two drivers carry the same name, or two teams do, the smaller Discord ID goes first, which is what stops the order coming out differently from one posting to the next.

**The countback only counts Feature Race finishes.** A sprint win, and a pole position, add their points and nothing more — they are invisible to the tie-break. Only classified finishes count, so a retirement from second place is not a second place.

**Team points follow whoever drove the car.** A reserve standing in for one team in round three and another in round four sends their points to the first in round three and to the second in round four, exactly as their line said.

**Every standing is stored per round**, which is why amending round two can correct rounds three onwards without you resubmitting them, and why `/season complete` can write each driver's final position into their history.

**The standings channel also gets a posting at each end of the season.** Approving the season posts an **opening classification** — every driver and team on zero, with the calendar drawn empty beside them — and `/season complete` posts a **final classification**, holding the last round that has results. Both go to the same channel as every round's standings, as drawings where you turned pictures on and as the ordinary text tables where you did not. Nothing has been scored when the opening one goes out, so there is no championship to order it by: it comes out under the tie-break above, by team and then by driver.

Neither is a round's standings, so neither is replaced by anything and neither is touched by `/results standings sync`, which walks the rounds that have results. There are two exceptions. A cancellation in a division with no round raced posts the opening classification again, with the cancelled rounds marked, and deletes the earlier one. And the league's choice, in step 5, to keep only the latest standings means Round 1's standings replace the opening classification, and the sync takes it down too, while the final classification still stands. Completing the season posts each division's final classification as a job on the change queue, a division cancelled earlier in the season excepted: a picture Discord refuses is posted as text at once, as every standings picture is, and a text Discord refuses stops the queue until it is retried. Once a league admin discards it, the completion's reply names it and no command posts it again. At approval, each division's opening classification is a job on the change queue, refused pictures and text handled the same way: a text Discord refuses stops the queue until it is retried, and once a league admin discards it, your confirmation of the approval names it.

---

## Correcting something afterwards

### A classification that was wrong

```
/results rounds amend division_name: Division One  round_number: 3
```

Opens a private channel for one settled round — as many of its sessions as need correcting — and **walks you back through the round the way you raced it**: the classification, then the reports, then the appeals. It is three steps rather than one paste, and you are not finished until the third is approved.

**Step one — the classification.** Paste the corrected results. Correcting several sessions, the bot asks for each in turn, in running order, and writes nothing until the last paste is in. Each paste is judged by the lineup the round started with, so a driver sacked, released or moved since can still be entered, under the team they held then, and one seated only after the start cannot. The format is the same as a first submission: see [How to write the results](#how-to-write-the-results). If you have a paste saved from before, note that the **two extra sanction columns have been withdrawn** — the bot will refuse a block that still carries them and tell you why. Sanctions are not pasted any more; you review them in step two.

**Step two — the reports.** The bot lists the penalties the sessions you chose already carry, all of them together, and gives you a button beside each. Keep them, change them, remove them, add new ones. This is also the only place to amend the round's **attendance pardons** once its penalties have been approved, and they get a **Remove Pardon** button each here too. Approving without touching anything leaves every decision exactly as it stood, so a correction to one driver's lap time costs you nothing here. The exception is a driver left with more time taken back than penalties in a session, as where your corrected classification no longer carries the time given in the game that a negative report took back. **✅ Approve** is then refused, saving nothing: *"❌ This stage cannot be approved: @Liam has more time taken back than penalties in the **Race**. Remove #1 (**-5s**) first."* Remove the report it names, or add the penalty that covers it, and approve again within the same half hour. A report can be removed although an appeal of step three takes it back: it is step three that is then not approved. Once you approve, the reports and the pardons are settled: the prompt comes down, and a button on it still showing refuses if you press it. There is no **🔄 Resubmit Initial Results** button in an amendment: if the classification itself needs redoing, cancel and run the command again.

**Step three — the appeals.** The same again for the appeals. **✅ Approve** is refused here on the same terms as in step two, naming the correction to remove first, such as one whose report you removed there. Approving this last step is what commits the amendment and rebuilds the channels, and where its attendance sanctions fire: with attendance on and a limit set, the prompt names each driver approving moves to Reserve or sacks, counting the corrected classification, and the report step carries no such warning. An amendment is judged at the round it corrects, so amending the division's last round sanctions nobody. Each approval is a change on the queue: you are told at once that it is under way, and the reply is updated with what was done, save the last, which deletes the amendment channel your reply stood in: its outcome is posted in the interaction channel as one line naming the round, the division and who approved, pinging nobody, with what could not be posted and the image notices beneath it. Cancelling the amendment deletes the channel too, and tells the interaction channel in the same way that the round was put back as it was, or that nothing was written. The report stage writes the reports and posts the appeals stage; the last stage saves the rebuild, the standings and the attendance together, with the release of the amendment, and then reposts the round's channels.

There is a third parameter, `session`, which suggests the round's own sessions as you type, under the round's own names: Qualifying and Race on a normal round, Sprint Qualifying, Sprint Race, Feature Qualifying and Feature Race on a sprint round. Pick one of the suggestions: a value that names none of the round's sessions, as the round names them, is refused. Name it up front to amend just that session; leave it out and the bot asks which to amend, and you can pick several (the question closes where it stands on Continue, Cancel and when it lapses, the cancel and the lapse recorded in the log channel; a lapse reads "⌛ The choice of sessions lapsed. Nothing was amended from it. Run `/results rounds amend` again if it is still needed."). Pick every session whose classification — or whose penalties and appeals — you want to change: the ones you leave out are not reopened. If the configuration the round was scored with is no longer attached to the season and more than one now is, it will also ask you which to rescore with.

> **Nothing is published until you finish.** The corrected classification is recorded as you paste it, but your drivers keep reading the round as it was raced until you approve the appeals — the round is never shown to them half-amended. And the sessions you did not choose are left alone: their penalties and appeals are not reopened and not re-applied.

> **What an amendment replaced is on record.** The log channel's line for the approved amendment, headed `Round amended`, names each driver whose result changed, with what stood before and after, or says that no result changed. The bot also keeps the earlier results and the new ones, with the penalties, corrections and pardons before and after, in its own record, which no command shows.

> **What you approve is what the round carries.** Each stage rewrites the round's decisions rather than adding to them: keep a report and it stays as it was, remove one and it is gone, and amending the same round twice leaves it as the second amendment settled it rather than doubling the first. That is why the stages show you everything the round already holds before you approve — what you leave alone is written back out with its justification and its author intact.

> **Sanctions keep their reason.** A penalty follows its driver onto the corrected classification with the justification, the author and the time it was given intact — that is why they are reviewed rather than re-typed. If your corrected classification leaves a driver out who carries a penalty or an appeal, the amendment is refused and names them. Put the driver back in, or have the verdict withdrawn first.

> **Finish what you start, or it is undone.** The first step commits — the corrected classification is written and the round scored from it before you review the reports and appeals. So an amendment left unapproved does not simply sit there: half an hour after the corrected results are recorded, the bot puts the round back exactly as it was and says so in the log channel. That half hour covers the reports *and* the appeals — approving the reports does not restart it — so work out your decisions before you run the command. **❌ Cancel Amendment** does the same at any point before you approve the appeals, as does a restart with no approval in hand. Nothing needs reposting, because nothing was posted; you can run the command again, but do not paste the classification and come back tomorrow expecting to carry on.

> **An approval that is stuck is not undone.** A failure in the report stage or the appeals stage does not put the round back. It stops the queue and is tried again like any job, and the stage writes nothing meanwhile. While it is stopped, or while the next stage's prompt waits behind a stopped job, **the amendment neither lapses nor can be cancelled**: **❌ Cancel Amendment** says the stage is being approved, and a **Retry** approves the stage even past the half hour. A restart during an approval on the queue finishes it. Once a league admin has discarded the job, the amendment is left at its step: the next check undoes it where its half hour has passed, and until then you may press **✅ Approve** again. A reports approval that lands after the half hour keeps the deadline, never extended, and the reply says the half hour has passed, the amendment will be undone in the next few minutes, and to run `/results rounds amend` again.

> **One amendment open in a division at a time.** While any round of the division has one open, running the command for the division again is refused and names the round and the channel the open one is in. Finish or cancel that first. To correct several sessions of one round, choose them all in one amendment.

> **A round is not amended while its division has a job on the queue.** While any change naming a round of the division is waiting, running or stopped on a failure, whether a review's opening, either approval, an amendment's stage, a cancellation of a round of the division, or of the division, or a `/round amend` of a round of the division, or, in every division of the season, a points approval or the season's own completion, cancellation or abort, `/results rounds amend` is refused, and the refusal names the job it waits on. Let it finish, or press **Retry** or **Discard** on its notice, then amend again. The refusal is written to the log channel. Otherwise a job queued before the amendment began would publish the amendment's unapproved corrections. Any other job for another division, or a bot-wide one, does not block it.

> **An amendment holds up the rest of its division.** Until it is finished, the submission channels of the division's other rounds refuse results and approvals, and the division's two sync commands are refused — and in any division, a points change cannot be approved with `/results amend review`. Race day in the same division waits for you, so do not start one just before a round's results are due.

> **You get one attempt at the paste.** A block the bot rejects, or five minutes of silence — with no paste, or no choice of points configuration where you are asked for one, counted from when the prompt appears, so a paste typed in time counts though its turn waits — deletes the channel, and you re-run the command to try again. A points-configuration button pressed after those five minutes is refused, seen only by whoever pressed it, and the message is left as it stands. Amending several sessions, that means the whole amendment: a refused paste throws away the ones already accepted, so have every session's classification checked and ready before you start. Five minutes of silence is told to you privately. A rejected block is told in the interaction channel once the amend channel is deleted, in a message pinging nobody that names the round, the division and who opened the amendment, says nothing was changed, and gives the command to run again and the reason; so is a classification refused for leaving out a driver who carries a penalty or an appeal. A rejected block gives every mistake that can be judged, so correct them all before running the command again: a single one stays on that line, and several are listed beneath it, one to a line, over more than one message where the list is long. A fault of the bot's own deletes nothing: it stops its job, with **Retry** and **Discard** on the stop notice. A restart with no approval in hand deletes an amend channel and undoes the amendment at whatever step it had reached. There is a **❌ Cancel Amendment** button if you want out deliberately, and the channel only listens to the person who ran the command — nobody else can paste into it.

> **Expect the whole division to be reposted, and expect it to take a minute.** Once you approve the appeals, the verdicts of the amended round and of every later round go up again in round order, then the attendance sheet and any sanction it owes, and then every round's results and standings in round order, so that the tables show the seats as the sanctions leave them. That is deliberate: a repost is a new message at the bottom of the channel, so replacing only round 1 of five would leave the channel reading 2, 3, 4, 5, 1. The new messages are posted **before** the old ones come down, so for up to a minute you will see both — that is the bot working, not a fault, and it resolves itself. Anything it could not repost is named in the log channel under `Round amended | Incomplete`. Approving the appeals stage ends the reply with **⚠️ Image notices**, as the review approvals' does, and so does approving a points amendment.

> **Old verdict announcements are replaced, banners and all.** Every verdict records which message it went in, and every round's run of verdicts which header heads it, so an amendment can take them down and post the corrected ones. A round's old announcements only come down once all of its replacements are up: if one could not be posted, the originals are left standing, and the `Round amended | Incomplete` entry names them with a link to each so you can remove them yourself once the verdict is posted. The bot will not pretend it replaced something it did not. A round you have taken every verdict out of loses its old cards and their header; a header that also stands over an auto-sack or auto-reserve card stays, because the amendment leaves those cards where they are.

### The points system itself, mid-season

Changing what a win is worth halfway through a championship is a bigger thing than correcting a classification, and the bot treats it that way. You open a working copy of the season's points, stage the changes in it, and have them approved:

```
/results amend toggle
/results amend session name: 100%  session: Feature Race  position: 1  points: 26
/results amend review
```

`toggle` opens a working copy of the season's tables, and is refused while the season is still being set up: until its placements are confirmed it takes its points from the configurations attached to it, which you change with `/results config`. Like the reserves toggle, it switches to the opposite of the state it read when you ran it, so a second run made before the first was carried out is refused as a repeat while the first waits, and is told that nothing changed once it has run. Each of these commands is acknowledged first and answered after, as in Steps 3 to 5; `session`, `fl`, `fl-plimit` and `bulk-session` also refuse a configuration that is not one of the season's, a position below 1, negative points or a limit below 1, at once. Every `session`, `fl`, `fl-plimit` and `bulk-session` change is staged into that copy and **changes nothing anybody can see**. `review` shows you the differences and asks whether to approve them, with **📝 Approve the changes** and **Keep it**; approving overwrites the season's tables, **rescores every round of every division from the start of the season** and switches amendment mode back off, all in one save, then reposts each of those rounds in the division's results and standings channels. Approving is acknowledged at once with the number of its first job and the reply is updated when it is done: it is a change on the queue, the saving first and the reposts after it. The reply ends with **⚠️ Image notices**, listing each results and standings picture the reposts drew with notices, each with a *see them in the log* link. Once you press **📝 Approve the changes**, that panel's buttons no longer answer. Only one `review` panel is open for the season: running `review` again replaces it, and staging a change, `revert` or switching amendment mode off closes it, saying to run `review` again. An approval installs only what its panel listed. While it is waiting, running or stopped, `review` is refused and posts no panel, and a **📝 Approve the changes** on another panel is refused too, each naming its job. **Keep it** leaves the working copy alone so you can keep editing, and is written to the log channel. The panel stays open for **five minutes**: left longer, its buttons come down, the bot tells you that nothing was done from it and to run `/results amend review` again if it is still needed, and the log channel records that it lapsed. Your staged changes and amendment mode remain, so run `review` again. Staging a value the working copy already holds, in a paste too, changes nothing, says so, and does not count as a staged change: it never stops you switching amendment mode off.

While a points approval of the season is waiting, running or stopped on the queue, `review`, `toggle`, `revert`, `session`, `fl`, `fl-plimit` and `bulk-session` are refused, naming its job. Let it finish, or press **Retry** or **Discard** on its notice if it has stopped, then try again.

`/results amend revert` throws the working copy away and starts it again from the season's real tables. You cannot switch amendment mode off while changes are staged — revert or review them first, and the refusal says so.

> **Mid-season means mid-season.** Every command of the group is refused once the season is **pending completion** — with every division done the points are settled and the final classification is drawn next — and on a completed or cancelled season, which is an archive. One consequence to know before you start: amendment mode left switched **on** when the last division finishes cannot be switched off, because `toggle` is refused too. That stops nothing — the season still completes and the staged changes are simply never applied — but revert or approve before the last round if you would rather not leave it that way.

> **An amendment that would leave the points out of order cannot be approved.** The same rule approval holds at the start of a season holds here, and for the same reason: an approved amendment rescores every round of every division against the new table at once. `review` shows the problem alongside the diff, and pressing **📝 Approve the changes** refuses and changes nothing — the working copy is left as it is, so you can repair it and review again.

> **With attendance on, `review` names the sanctions approving applies.** Under the diff, each division with an approved round gets the attendance warning, headed with the division's name, **Attendance limits reached on approval in Pro (N):**, of each driver the recalculation takes to or over a limit, judged at that division's latest round; at a division's last round it says no sanction applies. A panel too long for one message is sent as several, with the buttons on the last, and nothing is cut. Each `amend session` or `amend bulk-session` that breaks the ordering warns you at the moment you stage it.

> **Approving reposts every round that has been raced, and only those.** A round still to come is left alone, and a round that has been raced comes back under the label it already stood at — amending the points does not push a round at Final Results back to provisional. Expect a burst of posting across every division's channels: division by division in tier order, every round's results then every round's standings, each old message deleted once its replacement stands, which on a long calendar takes a moment to work through.

> **An amendment the bot cannot publish is refused outright.** Because approving rescores and reposts every division at once, it checks first that it can do all of it: every division's results and standings channels, a cancelled division's included, still present and writable, and with attendance on, its attendance channel too — plus the verdicts channel if you use autosack or autoreserve. A channel you have never set is fine and is skipped. A channel that has been **deleted** stops the approval, and so does one the bot cannot post in: it needs **View Channel**, **Send Messages** and **Read Message History** on every one of them — the last because a repost replaces what it posted before rather than adding to it — and **Attach Files** as well on any channel that receives pictures, which means the results and standings channels when you have the images module on with those aspects switched on. The refusal names the permission that is missing, in the same words the channel's own settings use. When it stops: `review` names the division and the channel alongside the diff, pressing **📝 Approve the changes** refuses, and nothing at all changes — the season keeps its points, your staged changes stay staged, and amendment mode stays on. Set the channel again with `/results channel results`, `/results channel standings`, `/attendance channel attendance` or `/results channel verdicts`, whichever it names, and run `/results amend review` again.
>
> For the saving, the bot behaves unlike the opening and final classifications described above, which are posted one division at a time, each a job of its own on the change queue. An amendment overwrites the whole season's scoring, so the saving is all-or-nothing by design: you never end up with half your divisions showing the new points and half the old. The reposts are then finished by the bot, job by job: a post Discord refuses stops the queue until it is retried or discarded. One a league admin discards is named in your reply and the log channel's `Incomplete` line with `/results rounds sync` and `/results standings sync`; a discarded save changes nothing, and the reply tells you to run `/results amend review` again.
>
> The attendance sanctions an approval can set off follow the saving as jobs too. With attendance on and a threshold set, a sanction that fails to apply does not undo the approval: it stops the queue until it is retried, and once a league admin discards it the reply lists it with the `/attendance sync` command that finishes it. The attendance guide explains what to do.

> **Not while a round's results are being amended.** Approving reposts every division, so while any of them has a `/results rounds amend` open, `review` names that round and its channel alongside the diff, and pressing **📝 Approve the changes** refuses and changes nothing. Review again once the amendment has finished.

### Posts that went missing

```
/results standings sync division: Division One
/results rounds sync division: Division One
```

Both post again what the bot holds: the first the standings, the second every session of every round, deleting the messages they replace. A round still awaiting its results is passed over, whether part-entered or waiting for an earlier one. `/results rounds sync` is acknowledged at once and carried out on the change queue, each table posted before the one it replaces is deleted; the reply is updated when it is done, saying it synced or naming any table a league admin discarded. A table drawn with notices is listed beneath it, under **⚠️ Image notices**, with a *see them in the log* link and its notices, each session's picture under its own name, and each championship's picture of the standings under its own with `/results standings sync`. A table Discord refuses stops the queue and is tried again as text, keeping the notices of the try that failed. A sync waiting on the queue is refused when its turn comes if an amendment of the division has opened, or the season is done, meanwhile. Reach for them when somebody deleted a channel's history, or after a correction made outside the normal flow.

> **With only the latest kept** (step 5), `/results standings sync` posts the latest raced round's standings alone.

> **Both are refused once every division is done,** and on a season already completed or cancelled. While a season is pending completion the one thing that still reposts is `/results rounds amend` — see the next section.

> **Both wait while the division has an amendment open.** They repost from what the bot holds, and that includes the amendment's corrections before you have approved them. The refusal names the round and its amend channel; run them again once it has finished.

### A repost the bot could not make

Approving either review stage, and `/results rounds amend`, republish the round's results and every later round's standings. Each table is posted **before** the message it replaces is deleted, so the worst that can happen is that you keep the older version, never that you lose both. A post that cannot land stops the queue like any failed job, and you are told about it rather than left to find an empty channel.

- **While the bot is still trying,** the log channel's ❌ notice names the job, what it was posting and where ("round 3's Feature Race results in #results"), and the kind of fault. It names no sync command: a sync would post a second copy beside the one the bot is about to post.
- **Once a league admin discards it,** the approval's reply and its own log line (`Penalty review approved`, `Appeals review approved` or `Round amended`) read `Incomplete` and name what was not posted, ending with the `/results rounds sync` and `/results standings sync` commands, or, where every division is done and both are closed, the `/results rounds amend` to run again.
- **`/results rounds amend`** names what its last stage could not post in the reply to the approval and in its own `Round amended | Incomplete` entry.

Work it in this order.

1. **Read the notice.** It names the job and the channel at fault, and says whether the bot could not reach the server at all.
2. **Repair the cause.** Usually the channel has been deleted, or the bot's **View Channel**, **Send Messages** or **Read Message History** has been taken away on it. Where the channel is gone for good, point the division at a new one with `/results channel results` or `/results channel standings` first. A post that was stopped is sent to the channel as it stands when it is tried, so setting the channel is enough.
3. **Wait, or press Retry.** The bot tries again by itself on its schedule, and a league manager or admin may press **Retry** at once: [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue). A picture that Discord refuses is tried again as text.
4. **Only if a league admin discarded it,** run whatever the entry named, now that the cause is repaired. With the season still being raced that is the two sync commands. With every division done it is `/results rounds amend` for the round, which replaces the round's own results *and* every later round's standings.

**What is already posted is left alone when this happens.** The old message stands until the new one is up, so a failure leaves the league reading the version from before the approval. That version is out of date until the post lands, which is why a stopped queue is worth clearing the same day.

**The approval itself went through.** The penalties are applied, the championship is recalculated and the round has moved on. Only the posting is outstanding: do not approve anything a second time to try to fix it.

### A verdict that was not announced

The verdict in your verdicts channel is the only thing that tells a driver *why* their classification changed. A verdict Discord refuses stops the queue, and so does the heading over a round's verdicts, the verdicts waiting behind it, or over its attendance sanction cards where no verdict was announced, the cards waiting behind it. The bot tries again, as text where it was a picture, and you can press **Retry** once the cause is repaired.

1. **Repair the cause.** Usually the verdicts channel has been deleted or the bot's permission to post in it has been taken away. If the channel is gone, set a new one with `/results channel verdicts`, which refuses a channel where the bot still lacks a permission and names it, then press **Retry** on the notice.
2. **Or let a league admin discard it.** The other verdicts go ahead. The approval's reply and its own `Incomplete` log line (`Penalty review approved`, `Appeals review approved` or `Round amended`) name each verdict not announced, with the driver it was owed to. A heading discarded leaves the verdicts or sanction cards beneath none. Where the message did reach the channel but the bot could not save that it had, they say instead that it was posted and that the bot has no record of the post, link each message still standing and ask you to delete it by hand. A heading is only deleted.
3. **Post a discarded decision yourself**, in that channel, naming the driver, the sanction and the reasoning, once you have deleted any message of it that the bot says still stands. There is no command that announces a decided verdict again: a verdict that is discarded is not tried again. The `Incomplete` line in the log channel has the details you need.

**A division with no verdicts channel is reported, not skipped.** Unlike a results or standings channel, a verdicts channel is one of the three every division must have before its placements can be confirmed, so if the queue finds none, something has been removed since. It stops at the heading, and you set the channel and press **Retry**.

**Automatic attendance sanctions are the same.** It is tempting to think `/attendance sync` will announce one that failed: it re-runs the sanctions, after all, but it will not. A driver already sacked or already moved to Reserve is no longer a candidate on a second run, so they are passed over silently. A sanction's announcement is a job of its own: while the bot still tries it, press **Retry**; where it is discarded, the log says the sanction was *applied but not announced*, and you post that one by hand. Where its card still stands, the log says instead that the card was posted, in whole or in part, and links it: delete it first.

### Attendance the approval could not record

With the attendance module on, approving a penalty review also records who attended the round, in the same save as the penalties and the points. A fault in it therefore fails the whole approval: nothing is changed, the review stays open and the queue stops at that job, with the sanctions never reached. Once a league admin discards it, the reply says that nothing was changed and to press **✅ Approve** again, and the review is posted again at once, with a fresh prompt. A sheet or an announcement that failed to post is a different matter, and leaves the record right. [The attendance guide](configuring-the-attendance-module.md) explains what to do about it.

---

## What you cannot change

Worth knowing so you do not go looking for the setting.

| What | Why not |
|---|---|
| The layout and wording of the results and standings tables | Fixed. The graphics beside them are yours to draw once the image module is on |
| The order sessions are asked for | Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race. There is no way to submit them out of order or in one go |
| Submitting results by command, or outside the submission channel | There is none. The channel the bot opens is the only route in |
| Opening a submission channel yourself | There is no command for it. The bot opens it at the round's start, or late where its start came while the bot was stopped |
| Skipping the appeals stage | Both stages always run. A round with nothing to appeal takes two clicks, **No Changes / Confirm** and then **Approve** |
| Fractions of a second in a penalty | Whole seconds only, at review. A submitted in-game penalty can carry a fraction; one you add cannot |
| What a tie-break counts | Feature-race classified finishes, in order, then who got there first. Sprints and qualifying are invisible to it |
| Two entries level on everything | Ordered by team alphabetically, reserves last, then by driver name, then by Discord ID. Not yours to set |
| Where verdicts go | The division's verdicts channel, alongside any automatic attendance sanctions |
| Cancelling a round once its results exist | Refused, and refused once its submission channel has accepted a session, even one accepted between your asking and the cancellation's save, which arms the round's timed work again as it stood. Amend the results instead |
| Editing a running season's points tables directly | The season holds its own copy. `/results amend` is the way, and it rescores everything |
| Attaching or detaching a configuration mid-season | Refused. Decide before approval |
| Turning the module off mid-season | Allowed, and it deletes the season's results — see [Step 1](#step-1--switch-it-on). You confirm first, and nothing can be undone |
| Getting the season's results back afterwards | There is no way. The module cannot even be re-enabled until the season ends |

---

## Checklist before a season

- [ ] `/module enable results` has been run, with no season active
- [ ] Every division has a results channel, a standings channel **and** a verdicts channel, including any you created by copying another
- [ ] If you run with reserves, the Reserve team's role is set with `/team modify team:Reserve`, or no reserve can ever be submitted
- [ ] At least one points configuration exists and its tables are filled in for every session type your calendar uses
- [ ] No position is worth the same as or more than the one above it — `/season placements-review` names any that is, and a season is not approved with one
- [ ] The fastest-lap bonus and its position limit are set, or deliberately left at nothing
- [ ] Every configuration you will need is attached, and `/season placements-review` lists the names you expect — spelled exactly as you built them
- [ ] Reserve visibility is what you want, per division
- [ ] If you want pictures: the image module is on, the aspects are toggled, and both drawing files of each pair have rows enough for your biggest division
- [ ] You have taken one full round through submission, penalties and appeals with `/test-mode advance`

---

## If something looks wrong

| What you see | Usually means |
|---|---|
| Season refused for a missing channel | A division is short of its results, standings or verdicts channel. The reply names each one |
| Season refused for a points table out of order | A position is worth as much as or more than the one above it. The refusal names each one; repair them with `/results config session` and approve again |
| Season refused for having no points configuration | Nothing is attached. `/results config append` first |
| Season refused for a points configuration that does not exist | A name is attached that the server no longer holds — a typo from an older season, or a configuration since removed. The refusal names it; build it with `/results config add` or drop it with `/results config detach` |
| No submission channel when a round started | The module is off, the division has no results channel, or the round was cancelled. The log channel says which |
| A submission channel opened but nobody was pinged | The manager role cannot be mentioned by the bot. Give the bot **Mention @everyone, @here, and All Roles** — see [Required Permissions](../../README.md#required-permissions) — or let anyone mention the role |
| No submission channel for a round you moved | `/round amend` re-arms the round's submission whatever your modules. If one still does not open, check the round actually reached its scheduled time |
| A submission rejected over a team | A role mention where the team's shorthand belongs, the Reserve team in a team column, three drivers under one team, or a driver under a different team from the one another session of the round already records |
| A submission rejected over a driver | Not mentioned, or held no confirmed seat in that division when the round started — one seated or confirmed only afterwards cannot be entered — or entered under another team than the one they held then. A driver whose team has no role cannot be entered either; for a reserve, set the Reserve team's role (`/team modify team:Reserve`) |
| Pressing **No Penalties / Confirm** says the approval question could not be posted | The bot cannot reach the submission channel. Repair its permissions and press it again; the log channel records the refusal |
| Your message in a submission or amendment channel shows ⏳ and nothing follows | It is waiting its turn. If the log channel holds a stop notice naming this channel, a job there failed: a league admin presses **Retry** or **Discard** on it. A second message typed meanwhile is deleted, with a note |
| Everything you pasted gone after a restart | Known: a part-finished submission is discarded and reopened from the first session. A part-finished *resubmission* is dropped too, but the round keeps the results it had. Once the last session was in, nothing is lost: the review's opening is on the queue and the restart finishes it |
| A submission channel was deleted by hand | The bot creates a new one and says so in the log channel: give every session again where the last was not in, or stage again what you had staged. If none appears, the queue is busy or stopped: where a ❌ notice stands in the log channel, repair the cause and press **Retry**, as the replacement cannot be discarded. A final round, or one whose every session was `CANCELLED`, is given no new channel |
| The channel says every session is in but the initial results cannot be posted yet | An earlier round of the division is not yet final or cancelled. Finish the rounds it names, or cancel them; the bot then carries on by itself |
| The channel says the provisional results and standings are being posted and the penalty review follows, but no prompt comes | A job ahead of it, or a post of the interim results, has failed and the queue is stopped. The channel's line and the log channel's ❌ notice name the job. Repair the cause and press **Retry**; see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue) |
| An approval reply says it is under way and never changes | The queue is stopped at one of its jobs, or at an earlier one. Read the ❌ notice in the log channel, repair the cause and press **Retry** |
| `/results rounds amend` refused, naming a job | The division has a job of a review, a cancellation or a `/round amend` on the queue, or a points approval, completion, cancellation or abort of the season is on it. Let it finish, or press **Retry** or **Discard** on its notice, then amend again |
| **📝 Approve the changes** says amendment mode is not active | The panel is an older one. If the changes were already approved they are in force and there is nothing to do. If amendment mode was turned off after the panel was drawn, turn it on with `/results amend toggle`, stage the changes again and review again |
| A staging command refused, naming a job | A points approval of the season is on the queue. Let it finish, or press **Retry** or **Discard** on its notice, then try again |
| Approve refused for a cancelled division's channel | A division cancelled earlier in the season has lost a channel the approval posts to: its results or standings channel, its attendance channel where attendance is on, or, with attendance on and a sanction threshold set, its verdicts channel. Set it again with `/results channel results`, `/results channel standings`, `/attendance channel attendance` or `/results channel verdicts`, then review again |
| Results posted but no standings | Every session of the round was cancelled, so there was nothing to score, and the round has ended cancelled |
| Points on the tables you did not expect | The session was scored against whichever configuration was chosen for it. `/results config view scope: Season` shows what the season actually scores by — read the season's copy here, not the server's |
| A driver keeping their fastest-lap point after retiring | Intended. A retirement forfeits position points, not the bonus |
| A driver in the fastest-lap colour with no bonus in the points column | Intended. The picture shows who set the fastest lap, scored or not: a driver outside the points, a sprint that awards no bonus, or the next fastest after a disqualification |
| A sprint winner losing a tie-break | Intended. Only feature-race finishes are counted back |
| Standings still showing provisional numbers | The round has not been through both review stages. The label on the post says which stage it is at |
| Attendance charged later than expected | It is charged when the penalty stage is approved, never at provisional results |
| `/results rounds amend` refused | The round has not reached Final Results yet — or the division already has an amendment open, whose round and channel the refusal names |
| A paste, an approval or a sync refused, naming a round being amended | A round of the division has an amendment open. Try again once it has finished — it ends when approved, or is undone a little over half an hour after its corrections were pasted |
| An amend review panel that stopped answering | It closes in place on an answer, when a newer `review` replaces it, or when the staged changes or amendment mode change, and lapses after five minutes with nothing approved. Staged changes and amendment mode remain unless somebody reverted them or switched the mode off: run `/results amend review` again |
| Approving is refused: "The staged changes are no longer those this review listed" | Something was staged after the panel was drawn. Nothing was approved: run `/results amend review` again and approve what it lists |
| `/results amend review` refused: "This points amendment is already being approved" | An approval is waiting, running or stopped. Let it finish, or press **Retry** or **Discard** on its notice if it has stopped, then run `review` again if changes are still staged |
| An amendment that vanished | Known: it is one attempt. Five minutes of silence deletes the channel, and the bot tells you privately that it expired. A rejected block, or a classification refused for leaving out a driver with a penalty or an appeal, deletes it too, and the bot then says so in the interaction channel with the reason, several mistakes listed one to a line. Past the paste, half an hour without approval undoes it, and the log channel says it *lapsed unconfirmed*, naming who started it |
| A stop notice for an amendment's job in the log channel | The bot hit a fault of its own while carrying out a step of the amendment, and the notice names the kind — its database, Discord, or an internal fault. Press **Retry** to try the job again, or **Discard** to drop it. A fault in a paste's turn or a stage's prompt stops the amendment alone, and one in the classification stops the league's queue; only the command's opening has an acknowledgement, which says the request is stopped, and the later steps are reported by the notice alone. The detail of the fault is in the host's log |
| A round left unchanged by an approved amendment | It has not been raced, so there was nothing to repost. Only rounds with results are reposted |
| `/results amend review` refuses, naming a division and a channel | That channel has been deleted, or the bot can no longer post in it. Nothing was changed — set it again with `/results channel results`, `/results channel standings`, `/attendance channel attendance` or `/results channel verdicts`, whichever it names, and review again |
| `/results amend review` refuses, naming a round being amended | A `/results rounds amend` is open. Nothing was changed — review again once it has finished |
| `/results amend toggle` refused | Changes are staged — revert or review them first. Or every division of the season is done, in which case the whole group is closed and the season is completed as it stands |
| Text where you expected a picture | The table worked and the drawing did not — often a drawing file with fewer rows than the division needs. The log channel names the reason |
| `/test-mode advance` refused | A round's submission is open and its results are still to be pasted. Paste them in its submission channel |

---

## Commands

Every command is run in the bot's usual command channel, with the module on. `session` is always one of the four session types: Sprint Qualifying, Sprint Race, Feature Qualifying or Feature Race, save where a row says otherwise. The fastest-lap commands offer the two races alone.

| Command | Options | Who | What it does |
|---|---|---|---|
| `/results channel results` | `name`, `channel` | League manager | Sets the channel a division's results are posted in. `name` is the division's |
| `/results channel standings` | `name`, `channel` | League manager | Sets the channel a division's standings are posted in. `name` is the division's |
| `/results channel verdicts` | `name`, `channel` | League manager | Sets the channel a division's verdicts are posted in. `name` is the division's |
| `/results config add` | `name` | League manager | Creates a points configuration, every position worth nothing |
| `/results config remove` | `name` | League admin | Deletes a points configuration for good. Refused until the season that scores by it has ended |
| `/results config session` | `name`, `session`, `position`, `points` | League manager | Sets what one position is worth |
| `/results config bulk-session` | `name`, `session` | League manager | Opens a box for a whole session's points, one `position, points` to a line |
| `/results config fl` | `name`, `session`, `points` | League manager | Sets the fastest-lap bonus of a race |
| `/results config fl-plimit` | `name`, `session`, `limit` | League manager | Sets the lowest place that can win a race's fastest-lap bonus |
| `/results config xml-import` | `name`, `file` (optional) | League manager | Imports the points of several sessions, from a file or a box |
| `/results config list` | `scope` | League manager | Lists the configurations held by the server, or by the season, to you alone |
| `/results config view` | `scope`, `name`, `session` (optional) | League manager | Shows one configuration, whole or for one session, to you alone |
| `/results config append` | `name` | League manager | Attaches a configuration to the season. Can be used only until the season's placements are confirmed |
| `/results config detach` | `name` | League manager | Detaches a configuration from the season. Can be used only until the season's placements are confirmed |
| `/results reserves toggle` | `division` | League manager | Shows or hides reserves in a division's standings. Refused once every division is done |
| `/results standings keep` | `rounds` | League manager | Chooses whether the standings channels keep every round's standings or only the latest |
| `/results standings sync` | `division` | League manager | Posts a division's standings again. Refused once every division is done |
| `/results rounds sync` | `division` | League manager | Posts a division's results again. Refused once every division is done |
| `/results rounds amend` | `division_name`, `round_number`, `session` (optional) | League admin | Corrects a round that has reached Final Results. Leave `session` out to choose several. `session` is one of the round's own, by the round's names |
| `/results amend toggle` | — | League manager | Switches amendment mode on or off, to change the points of the season being raced |
| `/results amend session` | `name`, `session`, `position`, `points` | League manager | Stages what one position is worth. Needs amendment mode on |
| `/results amend bulk-session` | `name`, `session` | League manager | Opens a box to stage a whole session's points, as `/results config bulk-session` does. Needs amendment mode on |
| `/results amend fl` | `name`, `session`, `points` | League manager | Stages a race's fastest-lap bonus. Needs amendment mode on |
| `/results amend fl-plimit` | `name`, `session`, `limit` | League manager | Stages the lowest place that can win a race's fastest-lap bonus. Needs amendment mode on |
| `/results amend revert` | — | League manager | Throws the staged changes away. Needs amendment mode on |
| `/results amend review` | — | League admin | Shows the staged changes and asks whether to approve them. Needs amendment mode on |

`/module enable results` and `/module disable results`, which switch the module on and off, are a league admin's: see [Step 1](#step-1--switch-it-on).
