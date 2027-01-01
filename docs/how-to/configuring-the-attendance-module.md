# Setting up the attendance module

Turn the attendance module on and every round asks your drivers a question days in advance: are you racing? They answer with a button. At a deadline you choose, the answers close, the bot fills the empty seats with whichever reserves put their hand up, and once the results are settled it charges points against everyone who did not answer or did not turn up. Those points accumulate across the season, and if you want them to, they can move a driver to reserve or take them off the grid entirely without you lifting a finger.

This guide is the **order to do things in**, from switching the module on to a season running check-ins on its own. Every command is listed at the end, under [Commands](#commands), with its options and who may run it. The settings that turn the check-in call and the attendance sheet into pictures are in [Setting up the image module](configuring-the-image-module.md).

This guide covers the attendance module only. Setting the bot up, creating a season, adding divisions, seating drivers in teams and adding rounds are a job of their own — follow **[Setting up the bot for your league](configuring-the-core-bot.md)** for those. Where attendance depends on one of them, it is named and linked, not explained.

---

## A note on four words

**Check-in call** — the message the bot posts before a round asking a division whether its drivers are racing. It pings the division role, lists every driver team by team, and carries three buttons. There is one per round per division. A day after its round starts the bot deletes it, together with its last notice and its reserve-distribution message, and posting another round's call deletes nothing — so two rounds close together, a Saturday and Sunday double-header, can have both calls standing at once, each answerable until its own deadline. If the bot is switched off when that day runs out, it deletes them as soon as it starts again. A message Discord refuses to delete is named in the log channel, for you to delete by hand. The answers go nowhere with the messages: they stay in the attendance record, and the attendance sheet carries what they cost.

**Attendance points** — what a driver collects for failing to answer the call or failing to appear. They have nothing to do with championship points and never touch the standings; they are a separate tally that only the attendance module reads. Fewer is better.

**Reserve distribution** — what the bot does the moment check-in closes. It works through the reserves who accepted, in the order they accepted, and puts them into the teams that need them most, against the seats as they stood at the deadline: a deadline that runs late, after a restart or a stopped queue, still reads those, and a seat you change afterwards alters neither the placements nor the teams the post names as short. A seat held on a placement you have not yet confirmed counts as empty there: the driver is never placed as a reserve or put on standby, and a confirmed reserve who accepted can take the seat. Reserves it cannot seat are told they are on standby. The post then names each team still short once the reserves are placed.

**Sanction** — the bot acting on a driver's attendance total by itself: moving them to the reserve team, or removing them from every seat in the league. You choose the total that triggers it, or switch it off, and you can only have one of the two.

---

## Before you start

**The bot must already be set up, and you need a season with divisions, teams and seated drivers.** Attendance works round by round and driver by driver, so there must be rounds to check into and people to ask. If you have not got that far, follow [Setting up the bot for your league](configuring-the-core-bot.md) first; this guide picks up from there.

**If you run with reserves, give the Reserve team its role and seat some drivers in it.** The bot creates the team for you and puts it in every division, but it takes no driver while it has no role, and an empty one means reserve distribution has nobody to distribute. Both are core setup; see [Setting up the bot for your league](configuring-the-core-bot.md).

**Without a Reserve role you run without reserves**, and the module follows: the check-in call has no Reserve heading, the deadline closes the check-in and posts nothing, naming no team still short, and auto-reserve cannot be set. Full-time drivers are charged points as ever.

**Who is allowed to run what.** Every command below also has to be run in the bot's usual command channel by someone with the usual bot role.

| Commands | You need |
|---|---|
| `/module enable results` and `/module enable attendance` | The **league admin role** |
| `/attendance config` — all of them | The **manager role** |
| `/attendance sync` | The **manager role** |
| `/attendance post-check-in` | The **manager role** |
| `/attendance answers` | The **manager role** |
| `/attendance channel rsvp` and `/attendance channel attendance` | The **manager role** |
| `/attendance test rsvp` | The **league admin role**, and test mode on — it is test mode's, like every `/test-mode` command |
| The check-in buttons | No role. A confirmed placement in that division, full-time or reserve — anybody else is refused |
| The pardon button on a penalty review | Whoever runs your penalty reviews |
| Anything under `/images` | See the image guide |

> **The timings can only be set before a season's placements are confirmed.** The three that decide when a check-in happens — the call, the last notice and the deadline — are refused from that moment until the season ends, and the timings in force are the ones the bot noted when the season was approved. Changing them mid-season is not possible, and would not move a check-in that is already scheduled even if it were. Decide before you approve.

---

## Step 1 — Turn results & standings on first

```
/module enable results
```

Attendance is refused outright without it, because attendance is worked out from your results: the bot decides who turned up by reading who appears in the session classifications you submit, and it only charges points once a round's post-race penalties are settled. Setting that module up is a job of its own — follow [Setting up the results & standings module](configuring-the-results-module.md) for the order.

That dependency runs both ways. **Turning results & standings off turns attendance off with it.** Because that stops every check-in still to come, and replaces every check-in call still posted with a note that it is no longer valid, the bot stops and tells you before it does anything: you get a warning naming what the cascade will take, and nothing is switched off until you confirm it. The reply that follows names both modules, and says that attendance's settings and its channels are kept. If attendance was already off there is nothing to warn about, and results goes off straight away.

---

## Step 2 — Switch attendance on

```
/module enable attendance
```

It is refused once a season's placements are confirmed, so this belongs alongside your other setup — with no season, or before you confirm placements. It answers at once that it is turning the module on and updates that reply once it has, but nothing happens yet: the bot needs channels to post in and an approved season to work through, which are the next steps.

The first time you switch it on it gives you a starting configuration you can leave alone if it suits you — a call five days out, a last notice a day out, check-in closing two hours before the race, one point for each of the three ways of missing it, and no automatic sanctions at all. Step 4 onwards is about changing those. Switching it on again later, after it has been off, restores whatever you had set, not the starting configuration.

> **Turning attendance off keeps everything you set, and turning it back on finds it as you left it.** The timings, the penalties, the thresholds and every division's check-in and attendance channels are kept while the module is off, so you have nothing to set again, apart from what the check on switching it on names. Switching it on again checks the channels it kept before it saves anything: a channel deleted from the server, or given to another setting while the module was off, is named for you to set again (the second is cleared from the module), and a channel the bot can no longer use as the module needs keeps the module off, the reply naming what it lacks. That includes the case where the module goes off because you turned results & standings off — which, if a season is running, also deletes that season's results; see [Setting up the results & standings module](configuring-the-results-module.md).

> **Turning it off mid-season stops check-in for the rest of that season, and you cannot undo it.** Every call, last notice and deadline still to come stops at once — no more check-ins posted, no reserves distributed into seats, no attendance points charged. A call already posted does not stay: each division with one standing gets a silent note in its check-in channel, *Check-in Closed*, saying the check-in calls posted there are no longer valid and no further attendance points will be charged, and each call, its last notice and its reserve announcement are then deleted. The reply says so where a call stands, and the log channel records each call's check-in. A division whose check-in channel is no longer set has its calls deleted with no note, and the log channel names it. A deletion Discord refuses stops the queue like any failed job, and a **Discard** leaves the message named for you to delete by hand; see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue). The answers already recorded and each division's attendance sheet stay. Because the module cannot be switched on once placements are confirmed, you will not get check-in back before the season ends. Turn it off mid-season only if you mean to run the rest of that season without it.

---

## Step 3 — Give every division two channels

```
/attendance channel rsvp  name: Division One  channel: #div1-check-in
/attendance channel attendance  name: Division One  channel: #div1-attendance
```

Both are set **per division**, so a league with three divisions sets six channels. The first carries the check-in calls, the last notices and the reserve distribution result; the second carries the attendance sheet and nothing else. **Each needs a channel of its own.** The bot refuses a channel already doing another job (the other of the two, the same kind of channel in another division, or anything else it posts to) and names what holds it; see [Setting up the bot for your league](configuring-the-core-bot.md#step-9--point-each-division-at-its-channels). That suits these two anyway: one is a conversation before the race, the other a table that is replaced after it.

Each answers at once ("⏳ Setting the RSVP channel for **Division One** to #div1-check-in. …") and updates that reply once it has run. The same request asked again while the first is still waiting is refused as a repeat. It is judged again as it starts: the module switched off, the division deleted, the season ended or the channel taken for another job meanwhile refuses it then. Both run even while the change queue is stopped at a job, which stays stopped — so a check-in call or an attendance sheet stopped for want of its channel is put right by setting the channel and then pressing Retry on its notice (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)).

**This is the thing that blocks a season.** While attendance is on, a season cannot be approved until every division has both, and the bot names each division that is missing one along with the command that fixes it.

The check-in call **pings the division's role**, the one set when the division was created. That is the role your drivers need if they want to be told a call has gone out.

> **The bot must be able to use both channels, and it checks at the time you set them.** If a permission is lacking, the command is refused there and then, naming each one missing and saving nothing, rather than failing silently three days before a race.

**What each needs.** The check-in channel needs View Channel, Send Messages, Embed Links and Read Message History, since the call is an embed that the bot reads back to redraw after an answer and to lock at the deadline; the attendance channel needs View Channel, Send Messages and Read Message History, since the sheet is posted again and the old one taken down. Either also needs Attach Files while its picture (the check-in call or the attendance sheet) is on. Confirming a season names a division whose channel lacks one, and so is a penalty change that recalculates the season refused, before anything changes, where the attendance or verdicts channel lacks one.

A text attendance sheet too long for one Discord message is posted as several, in order, and the next sheet takes all of them down.

> **A division copied from another does not inherit either channel.** The copy starts with none and nothing warns you at the time — it surfaces later as a season that will not approve. Set them explicitly.

> **Who can see the check-in channel is yours to set, not the bot's.** The bot posts to the channel you give it and never touches its permissions, so restrict it to the division's role yourself if you would rather only that division's drivers could press its buttons. Nothing breaks if you do not: anybody without a confirmed placement in the division is refused, told either that they are not a member of it or that they are not registered as a driver, and nothing is recorded. Restricting the channel just saves them finding that out.

---

## Step 4 — Decide when the check-in call goes out

Three settings, and between them they lay out the whole week before a race.

Each `/attendance config` command, here and in the steps after, is acknowledged at once and the acknowledgement updated with its reply once it has run; its refusals are judged again when its turn comes.

| Command | What it sets | Starts as |
|---|---|---|
| `/attendance config rsvp-notice` | Days before the race that the call is posted | 5 days |
| `/attendance config rsvp-last-notice` | Hours before the race that the silent drivers are chased | 24 hours |
| `/attendance config rsvp-deadline` | Hours before the race that check-in closes | 2 hours |

They have to stay in that order — the call first, the last notice after it, the deadline last — and the bot works it out in hours, so a notice of 1 day and a last notice of 24 hours is refused for landing at the same moment. When it refuses, it shows you both values in hours so you can see why. The notice must be at least a day.

**Two of the three can be switched off by setting them to `0`.** A last notice of `0` means no chasing message at all; the call must still come before the deadline, so a notice of 5 days (120 hours) and a deadline of 200 hours is refused. A deadline of `0` means check-in stays open right up to the moment the race is scheduled to start. The call itself cannot be switched off; there is no check-in without one.

**Do this before the season is approved.** The bot reads all three at approval and schedules every round of the season against them there and then. Afterwards the commands are refused, and there is no way to shift a running season's check-ins.

> **A season too close to its first race cannot be approved at all.** Review on the Thursday with a 5-day notice and round 1's call was due two days ago — so the review names the round and the window and offers you no Approve button, and the approval refuses on the same finding if a round crosses a window while the review is standing. Nothing is committed either way. Approve earlier, shorten the notice, or move the round with `/round amend`. Which of those is right is your decision, and it is why the bot will not pick one: the alternative is a round whose call never happens, whose last notice never happens, and which — because the call is what opens the attendance records — counts nothing against anybody and reads afterwards as perfect attendance for the whole division.
>
> This is checked under test mode too, so a test season needs its rounds set beyond every one of these three timings.

To see what is currently set, run `/attendance config show`, which answers privately with the timings, the penalties and the thresholds in one message. `/season placements-review` shows the same block alongside everything else.

---

## Step 5 — Decide what missing a race costs

Three penalties, all starting at 1 point, all settable at any time — these are not blocked by a running season.

| Command | Charged when |
|---|---|
| `/attendance config no-rsvp-penalty` | A driver never touched the buttons at all |
| `/attendance config absent-penalty` | A driver who did not accept — no answer, tentative or declined — is not in the results |
| `/attendance config no-show-penalty` | A driver who accepted is not in the results |

Set a penalty to `0` to stop charging for that case entirely.

**Changing a penalty mid-season recalculates the season you are in.** Every round whose penalties have been approved is worked out again at the new value, in every division, just as `/attendance sync` would do it; each division's sheet is posted again, and anyone the new value takes over a limit is sanctioned once, at the latest round, unless the division's last round has been approved (see Step 6). **The command asks first.** A private panel opens, *"Changing the no-show penalty to 4 recalculates the season and would sanction:"*, naming each driver the new value would sanction, with their points, the limit and the sanction, a move to Reserve naming the division (*"- @driver (name) — 7 points, limit 6: the change moves them to Reserve in Pro."*), or ending *"and would sanction nobody."* A panel too long for one message arrives as several private messages, with the buttons on the last. Press **⚖️ Change the penalty** to carry the change out, or **Keep it** to change nothing; a panel left alone lapses and changes nothing, and the log channel records either. The panel is advisory, as the change judges again when it runs. Before any round is approved, or with no season running, the value is just saved, with no panel. A sheet drawn with notices is listed beneath the reply, under **⚠️ Image notices**, as `/attendance sync`'s reply lists it. Lowering a penalty never undoes a sanction already applied. If a round's results are being amended, finish the amendment first: the change is refused until then.

**How a round adds up**, for a full-time driver:

| They answered | They raced | They are charged |
|---|---|---|
| Accepted, tentative or declined | Yes | Nothing |
| Never answered | Yes | The no-RSVP penalty |
| Never answered | No | The no-RSVP penalty **plus** the absent penalty |
| Tentative or declined | No | The absent penalty |
| Accepted | No | The no-show penalty |

The only line that stacks two penalties is the driver who ignored the call and then did not show, and the one your drivers will argue about is the driver who accepted and then did not show — which is why the no-show penalty is its own setting rather than sharing the absent penalty. A reserve the bot seated for the round is only ever charged that last one; a reserve it did not seat is charged nothing.

---

## Step 6 — Decide whether the bot acts on its own

```
/attendance config autoreserve  points: 5
/attendance config autosack  points: 8
```

Both are **off to begin with**, and both work on a driver's running total **in one division** — points are counted per division, not across the season — checked every time a round's points are charged. Reach the number and the bot acts immediately.

| Command | What the bot does when a driver reaches the number |
|---|---|
| `/attendance config autoreserve` | Takes them out of their team and puts them in that division's Reserve team |
| `/attendance config autosack` | Removes them from every seat they hold, in **every** division, the Reserve team's included, and takes their driver role away |

Set either to `0` to switch it off.

> **Auto-reserve needs a Reserve role.** While the Reserve team has none, `/attendance config autoreserve` refuses any value but `0`, and a season cannot be confirmed with auto-reserve on: switch it off, or give the team a role with `/team modify team:Reserve`.

> **You can only have one of them.** Setting auto-reserve while auto-sack is active is refused, and the other way round. If you want to swap, set the one you have to `0` first — the refusal tells you which command to run.

**The approval tells you before it acts.** With either limit set, the penalty review's prompt and its approval question carry, after the pardons, **Attendance limits reached on approval (N):** and a line for each driver approving carries to or over a limit, with their points, the limit and the sanction: moves them to Reserve, or sacks them from every seat in every division. **Pardons you stage count**, so pardon first and watch the line go: a driver a pardon keeps under the limit is no longer named. A driver already in the Reserve team is not named for an auto-reserve, though an auto-sack names them as any other, and a signed-off driver is not named. Every driver is judged on the total the sheet shows, their latest up to the round judged, whether or not they raced it, so a reserve who sat out the round is named if a correction took them to the limit. The warning is advisory, as the approval judges again when it runs. An amendment's report step carries none, as it sanctions nobody; the amendment's last step carries it, counting the corrected classification, and so does the panel of `/results amend review`, once for each division, its heading naming the division: **Attendance limits reached on approval in Pro (N):**. Where the prompt or the warning outgrows Discord's 2,000-character message, it is posted as several, with the buttons on the last, and nothing is cut.

**At a division's last round nobody is sanctioned.** A driver with no race left in the division has nothing to be moved from, so the limit reached there applies neither the auto-reserve nor the auto-sack, even a driver who races on in another division. The drawn sheet still marks the limit as reached, and the warning names the driver and says *no sanction applies, this being the division's last round*. That holds for a driver already over the limit beforehand, whose sanction was discarded or whom a correction took over. So a limit you want to bite has to be reached **before** the last round. Corrections are judged at the round they correct: an amendment or `/attendance sync` naming an earlier round, even after the last is approved, sanctions everyone over the limit at the latest round before the last, a discarded sanction included; one naming the last round sanctions nobody.

Either action is announced in the division's verdicts channel, the same place your penalty decisions go, so your league sees why a driver moved. The lineup post is redrawn to match, and the sheet for that same round is reposted straight away with the driver still listed and marked — a sheet lists everyone who has had a round scored in the division this season, not only those who still hold a seat. The driver is marked beside their name, `Moved to Reserve` or `Sacked`, and **stays marked on every later sheet of that division, the final sheet of the season included**, until they are seated again in it: a full-time seat in the division clears `Moved to Reserve`, any seat in it, Reserve included, clears `Sacked`. A driver moved to Reserve and then sacked, through this division or another, reads `Sacked` while they hold no seat in the division, and `Moved to Reserve` again once seated in its Reserve team, until they hold a full-time seat. The mark is judged on the seats the sheet is posted with, so a placement you have not yet confirmed does not clear it, and a seat in another division clears nothing here. One gap: a driver sanctioned, seated again and then taken out of the seat by hand shows the old mark again. An auto-sack also reposts the latest sheet of every **other** division the driver sat in, since they lose those seats too. These are headed like any other verdict — drawn as a banner where the image module's `Verdict banner` switch is on, written as text where it is off. If the sanction came out of approving a penalty review, it falls under that approval's header alongside the penalties; if it fired on its own — a clean round, or a pardon that made the bot re-check attendance — it gets one of its own. The cards of `/attendance sync`, of a points amendment and of a mid-season change to an attendance penalty fall beneath the round's own banner only where that banner is the last one standing in the verdicts channel, so they never read as another round's; where a later round's banner stands below it, the bot raises a fresh banner for the round first. The bot judges this from the banners it recorded, not from the channel, so a banner deleted by hand still counts and a message posted by hand is not seen.

**Bringing back a driver the bot sacked.** An auto-sacked driver comes back through the placement that seats them again in the division the sack came through: the confirmation of `/season placements-review`, `/driver assign` confirmed at once, a confirmed line of `/driver assign-bulk`, or `/driver move` into the division, a Reserve seat included. At that moment their total there is **set to the lower of the total the sheet showed and the auto-sack limit then set, less one**: on 7 with a limit of 6, they come back on 5, so the next approval does not sack them again. The rounds already raced when they come back (their moment passed or their results begun) count **within** that figure even if you approve them afterwards, so they never take the driver past it; only rounds raced after the return add to it. Recalculating an earlier round keeps the total within the figure too, and lowering that round's points lowers the total. Nothing is set for a driver removed with `/driver sack`, for one seated again only in another division (the sack there stays open for a later return), or when the auto-sack limit or the attendance module is off at that moment. A driver placed again but not yet confirmed is not judged, warned or sacked, whatever their total, and nothing is set until you confirm them. Where the total does not change, nothing is recorded. Where it does, the log line of the placement states it beneath its own line: *attendance total in Pro: Name (@driver) set to 5 (was 7), the auto-sack limit being 6*. A driver sacked a second time and seated again has their total set again, at the limit then set.

**Auto-reserve needs somewhere to put them.** If a division has no Reserve team, the sanction cannot be applied, and you are told so — see [When a sanction does not apply](#when-a-sanction-does-not-apply). A driver already in the Reserve team is left alone by the auto-reserve; the auto-sack reaches them, as it does a driver moved to Reserve earlier whose total stands at or over a limit set later.

> **This is the one part of the module that changes your grid without being asked.** Try it in test mode before a real season depends on it, and pick numbers you would be comfortable defending — the bot does not ask twice and there is no undo. An auto-reserved driver can be moved back with `/driver move`; an auto-sacked one is back at Not Signed Up, and has to sign up again in a later window and be placed from it.

---

## Step 7 — Decide between text and pictures

Out of the box, the check-in call is an embed and the attendance sheet is a list of names. The image module turns each into a graphic, separately:

```
/module enable images
/images config toggle aspect:Attendance sheet
/images config toggle aspect:Check-in call
```

`attendance` **replaces** the sheet's list with a drawn table — flags, team badges, and a column per round showing what each round cost, an empty cell meaning nothing. A driver holding no seat in the division, one sacked say, reads `Unseated` beside your team folder's fallback badge. `rsvp` **adds** a graphic to the check-in call naming the round, its sessions, its date and the moment check-in closes; everything else about the call is unchanged, including the roster and the three buttons. If you change the time zone or a date or clock format afterwards, the picture of each call standing is drawn again in place, answers and buttons untouched, except in a season that is completed or cancelled, whose calls are left as they are. The picture leads with the **grand prix** and puts the **circuit** on the line beneath it, and shows the country as a flag rather than spelling it out. A mystery round reads "Mystery Grand Prix" over "Mystery".

> **The drawn sheet warns before the limit does.** If you set a threshold in step 6, the picture puts a wash behind the total of anyone near it: **amber** for a driver **within two points** of the limit, **red** once they have **reached** it. The two are the same weight and are told apart by colour, so the warning stands out rather than looking like a weaker version of the sanction. It is a warning a manager can read at a glance, a round or two before the bot acts. A driver on zero is never marked, however low you set the limit, and if you set no threshold nothing is marked at all. The plain text list carries no such warning — this is one of the things the picture adds.
>
> The sheet also shows the limit itself, on a single plate naming whichever of the two you set: `RESERVE AT 5`, or `SACKED AT 8`. One plate, because you can only have one threshold.

Follow [Setting up the image module](configuring-the-image-module.md) for the order — the drawing files, the flags and the badges.

> **A picture never delays or changes a sanction.** Auto-reserve and auto-sack are enforced and announced exactly as they would be with the images module switched off, and a sheet that cannot be drawn falls back to the list with the reason in the log channel.

> **The sheet's drawing file has to be big enough for your division.** With `attendance` on, assigning a driver that would push a division past the rows your file declares is **refused** and the driver is not seated. `/season placements-review` also warns where your sheet has fewer round columns than your longest calendar, or your check-in graphic names fewer sessions than a sprint weekend runs — those are warnings and do not block approval.

---

## Step 8 — Try it without waiting

You are not going to wait five days to find out whether any of this works, and you certainly cannot round up twenty people to press buttons.

```
/test-mode toggle
/test-mode advance
/attendance test rsvp  division: Division One
```

`advance` fires the next thing due — the call, then the last notice unless you have set it to `0`, then the deadline — straight away, asking the change queue for each (the reply says the step is on the queue), and posts each to the real channels so you see exactly what your drivers will see. `/attendance test rsvp` then opens a box where you can set every test driver's answer in one pass, one `<@driver>, accept` line each (accept, tentative or decline), which is the only practical way to drive a check-in to a known state; it needs a call already posted, so run it after the first `advance`. Keep advancing to fire the last notice and close check-in, and watch the reserves get distributed.

See [Test mode](test-mode.md) for the whole picture, including the synthetic drivers you will need first.

> **Test mode is a core feature.** How a season is put in it and what ending it does are in [Test mode](test-mode.md); this guide covers only what it changes here.

---

## What your drivers see

**The call**, at the notice moment. A ping for the division role, then an embed titled with the season, the round and the circuit — or *Mystery*, for a mystery round. It gives the date as a live Discord timestamp, the location and the kind of weekend, then lists every driver grouped by team with the Reserve team last, a marker beside each name: `()` for no answer yet, `(✅)` accepted, `(❓)` tentative, `(❌)` declined. Within a team, drivers stand by seat. A long roster carries on in a further block, and each block opens with a team's name: a team is divided only where it is too long for a block of its own. Under it, three buttons: **✅ Accept**, **❓ Tentative**, **❌ Decline**. If the bot was switched off at that moment, the call goes out as soon as it starts again, as long as the deadline is still ahead — your drivers just have less time to answer. If the deadline has passed too, no call is posted at all, and the log channel tells you that round has no check-in. Once a round's check-in is over, no call is posted for it whatever the route.

Pressing one updates the roster in the message itself, so the division can see at a glance who is still missing. The driver gets a small private confirmation nobody else sees, and an answer pressed before the deadline counts though the save and the call's redraw come after it: both are jobs of the change queue, and the call is redrawn once for the answers that wait together. A press after the deadline is acknowledged like any other, then refused a moment later, when its save runs, with the same words as ever: it is judged against the moment it was pressed, so an answer pressed in time is never refused for the queue running late, but while the queue is stopped a late press waits with the rest. Pressing the same button twice is harmless, and changing your mind is fine until the deadline, which is the same for full-time drivers and reserves. Every answer is kept with its time, and so is a press refused at the lock or repeating the answer held; `/attendance answers` shows them (see the table at the end). Every press is written to the log channel, naming the driver, the button and, where it is known, the call: an answer with the one it replaced, a press for the answer already given, an answer turned away with the reason the driver was given, and an answer the bot could not record.

**The last notice**, at the moment you set for it, posted in the division's check-in channel as it is set then and only where the round's call stands; one that falls due while the bot is off or the queue is stopped is posted late, when the bot starts again or the queue runs, while the deadline is still ahead, and dropped after (where the round's call fell due then too, the notice waits behind it and is posted once the call stands). Under test mode a restart posts neither late; `/test-mode advance` posts them in their turn. If anyone full-time is still silent, the bot pings exactly those people, team by team (the teams alphabetically by full name, ignoring case) and by seat within a team, and says how long is left. If everybody has answered, it says so instead and asks them to check nothing has changed.

**The close**, at the deadline. The buttons disappear from the call. Without reserves that is all: nothing is placed or posted. With them, the bot posts what the reserves did — each one placed into a named team, or told they are on standby because there was no seat for them. Beneath them it names each team still short: a team with more drivers who declined or did not answer, and empty seats, than reserves placed in it. A driver who answered tentative is not counted as a gap. If nobody in the Reserve team accepted, it posts a line saying so, that none was placed, and which teams are still short; if no team is short, it says instead that no reserves were placed and all seats are filled. The reserves are placed on the answers as they stood at the deadline. A reserve whose Reserve-team placement you have not yet confirmed takes no part, and a seat held on a placement not yet confirmed counts as empty. The placing (without reserves, the closing of the check-in) cannot be discarded, only retried, since without it the reserves would never be placed, or the check-in never closed; the announcement is a job of the queue: if a league admin discards it, it is named and not posted again, the placements standing.

> **A driver placed mid-season is not called until their placement is confirmed.** The drivers of a signup window opened during the season stand outside the championship until `/season placements-review` confirms them: no check-in call, no attendance points, and no reserve seat. Rounds that run meanwhile run without them. If one of them can see a check-in channel and presses a button anyway, they are told they are not a member of the division and nothing is recorded. So is any other driver without a seat in it. Somebody who is no driver of the league, such as you if you do not race, is told instead that they are not registered as one.

**A driver who joins a division while a call is standing can answer it.** Confirm a new driver, or move somebody in with `/driver move`, and the call already sitting in the channel picks them up: it is redrawn from the current roster on every press, so they appear on it with an empty bracket and their answer counts like everybody else's. Until they answer they have no attendance record for that round at all, which is worth knowing if you are reading the call to work out who is still silent — a name that has only just arrived has not been ignoring you.

The deadline still decides whether they are in time. Move a driver in after it has gone by and they cannot answer, reserve or not: the buttons are off the call, and the reserves were distributed into their seats at that moment. If you need a late stand-in, ask your reserves directly.

**The sheet**, after a round's post-race penalties are approved. It goes to the attendance channel, sorted worst first, one line per driver with their total. If you have set a threshold, the footer says what happens at it — and with the images module on, the drawn sheet marks the drivers who are closing on it. A driver the bot has moved to Reserve or sacked carries `Moved to Reserve` or `Sacked` beside their name on every sheet from then on (step 6 says until when). Each new sheet replaces the last, so the channel always holds exactly one. After a review the sheet is a job on the queue like any other: where Discord refuses it, the queue stops there and the bot tries again, and the sanctions behind it wait, delayed and never skipped. A sheet is never left to fail unseen. See [When a sanction does not apply](#when-a-sanction-does-not-apply) for what a stopped job asks of you.

---

## How a round is scored

**Turning up is decided from your results, not from the buttons.** When you approve a round's post-race penalties, anyone appearing in **any** session of its results is marked present — qualifying counts, and so does a race a driver was disqualified from or never got away in. Only somebody absent from the lot is marked missing.

**Points are only charged when the round is finished with.** Not at provisional results, but when post-race penalties are approved. That is deliberate: it gives you a window to correct a classification that accidentally left somebody out before anyone is charged for it, and before a sanction can fire on a mistake.

**Amending the results afterwards puts it right.** Re-run through `/results rounds amend` and the bot recalculates that round's attendance, every later round's totals, reposts the sheet and re-checks the thresholds. Two things to expect: the round has to be **FINAL** before `/results rounds amend` will touch it, so a round still sitting at post-race penalties is refused; and the recalculation happens when you approve the **last** of the amendment's three steps, not when you paste the corrected classification. A recalculation (an amendment, `/attendance sync`, a changed penalty or a points amendment) charges the drivers the round charged, by the seat each held for it, **whatever seat they hold now**: a driver you have since moved to Reserve, sacked or moved to another division is corrected with everyone else, their pardons included.

> **The amendment is also where you change a pardon.** Pardons you granted are carried into the amendment's report step and kept as they are unless you say otherwise — and that step is the only place to add one, edit one or take one back after a round has gone final. See [the results guide](configuring-the-results-module.md#a-classification-that-was-wrong) for the three steps in order.

> **The sheet you get back is the division's current one, not the amended round's.** Each round's total is what the driver stood on at that round, so after correcting round 3 of ten the totals you want to see are round 10's. That is the sheet posted. The auto-reserve and auto-sack limits are checked against those numbers until round 10, the last, is approved; from then on they are checked against round 9's totals, and round 10's own approval sanctions nobody.

> **An amendment rebuilds the round's attendance in both directions.** The corrected classification is what the round was, so adding somebody who was left out clears what they were charged, and taking somebody out who should never have been there marks them absent and charges them. If that takes a driver past the auto-reserve or auto-sack limit, the sanction is applied **now**, at the division's latest round — the bot cannot go back and apply it where the limit would first have been crossed, and it does not undo a sanction that already applied. The amendment is judged at the round it corrects: amending the division's **last** round sanctions nobody, as approving it on time would not, and amending an earlier one sanctions everyone over the limit at the latest round before the last. The amendment's last step names them first. A points amendment is judged at each division's latest round, so it sanctions nobody in a division whose last round that is. Nothing is recorded before you approve the round's post-race penalties, so putting the results right until then costs nobody anything. Afterwards three things work the record out again from the results: an amendment, `/attendance sync` and a changed penalty.

> **Amending the round itself is a different thing, and the check-in comes with it.** Changing a round's date, circuit or format with `/round amend` re-arms the check-in against the round as it now stands. What happens to a call that has already gone out depends on how far the round moved. Move it well out and the call standing is taken down and a fresh one posted at the new time. Move it a little, or change only the circuit, and the call is posted again straight away carrying what changed — with every answer already given kept, so your drivers do not have to answer twice; a round with no call yet gets its first call at once. The confirmation says which. A move that brings the round too close for drivers to answer is refused instead: where the call's moment has passed and the new last-notice moment has too, or the last notice has already been posted, the bot says so. Where the new last-notice moment has passed, you move the round further out or shorten the last notice; where the last notice has been posted, you move the round far enough out that its call is still to come. Changing only the circuit or format is never refused for the last notice. A driver who joined the division since is asked afresh; one who has left drops off it.
>
> **Taking the old call down and posting the new one are jobs of their own.** The amendment is carried out on the change queue once you confirm it: the old call comes down first, stopping the queue where Discord refuses to delete it, then the new one is posted. Where Discord refuses the new call, or the check-in channel is unset or gone, the queue stops there until it is retried or discarded, and the stop notice says what is left for the round: the earlier call still standing with its answers, which count; no call standing, with the answers kept, which count if a call is posted before the deadline; no call that can be seen; or no attendance rows open at all. Where no call stands, it also gives the `/attendance post-check-in` that posts one by hand, for use once a league admin has discarded the job. A send that timed out says the bot posts the call again on its next try, while the check-in deadline is ahead, and that any second copy is to be deleted by hand. Set the channel if that was the fault and press Retry; the call is posted whole. Once a league admin has discarded it, the reply says what is left and gives you the `/attendance post-check-in` that posts it. Where a league admin discarded the take-down, the old call still stands, and the new one takes it down only once it has landed; if the new one cannot be posted, the old call stays standing with its answers, which count, though it does not show what changed. Where the old call cannot be seen either, the log channel says no call can be seen and to post it with `/attendance post-check-in` once the cause is cleared or the channel is set. An amendment left stopped on the queue until the round's check-in deadline has passed posts no call: where the old call still stands, its deadline is run as soon as the amendment goes through; where none stands, the log channel says so and any answers left for the round are cleared, so it counts nothing against anyone.
>
> **Past the deadline, though, the check-in is settled.** If the round's check-in deadline has already gone by, amending the round where it stands is refused, even to change only its circuit or format, and the answers and the reserves placed on them are left as they are. Moving the round far enough out is allowed, and puts the check-in back in play.
>
> **And you cannot move a round inside its own deadline.** On the default two-hour deadline, moving a round to less than two hours away is refused outright, because the check-in would open and close in the same instant. Move it further out, or shorten the deadline first.

**Reserves are scored separately.** A reserve the bot seated for the round is charged only if they accepted and then did not appear. A reserve who was never seated is charged nothing, whatever they clicked, and a promotion to a full-time seat afterwards does not charge them for a round they sat out: **a round charges each driver by the seat they held for it**. The seat is recorded when the call opens the driver's record (or when a driver placed after the call answers it) and taken again at the check-in deadline; from then on it stands. A driver full-time at the deadline who is moved to Reserve or sacked before the round is scored is still charged as a full-timer. A driver the call listed who holds no seat in the division by the deadline (sacked, released or moved to another division) keeps their record and answers, which `/attendance answers` still lists, and is not charged for the round.

**Cancelling a round tells the division here, when its check-in call would have gone out.** When you cancel a round, the check-in channel gets a notice saying so at the moment the round's check-in call would have been posted, in place of the call, and it mentions nobody: telling your drivers is yours to do. Where the call already stands when you cancel, the notice is posted at once. When you cancel a division or the season, the notice goes out at once and mentions the division role as the check-in call does — the one notification the bot sends about a cancellation. A round whose every session is entered as `CANCELLED` gets the same notice, in the same words, mentioning nobody. A notice whose moment comes while attendance is off is not posted, and one whose moment came while the bot was down is posted when it is back, only while the check-in deadline is ahead; under test mode it is left to `/test-mode advance`. A notice that waited for the call's moment and that Discord then refused stops the change queue; once the deadline has passed, neither Retry nor the bot's own next try posts it, and the round's check-in is closed. Where the channel is not set, the notice is named with the command that sets it: in your reply and the log channel where it was posted at once, in the log channel alone where its moment came later.

**The sheet is posted again too.** Each cancellation also posts the division's attendance sheet again, after the notice where that is posted at once (a round called off ahead of its call's time has its notice wait, and the sheet does not), drawn against its latest scored round with every cancelled round veiled, as a picture where pictures are on and as text where they are off; the old sheet is deleted once the new one stands. A division with no round scored yet has its opening sheet posted again instead, listing the drivers seated now, and one with no attendance channel set stops the queue at the sheet, naming the command that sets one. A repost a league admin discards is named, with `/attendance sync` while the season is being raced, re-running the round's amendment while it is pending completion, and, for a season's cancellation, the earlier sheet standing. A discarded opening sheet is named with the earlier one standing whatever the season's stage, no command posting it again.

**The check-in call for a cancelled round comes down.** Where the round's call stands, once the notice is up, it is deleted, along with its last notice and its reserve-distribution message, so nobody goes on answering a round that is off. If the bot is not allowed to delete one, the change queue stops until it is retried; once a league admin discards it, your reply names it, and it is yours to delete by hand; until you do, its buttons refuse every answer. The answers already given are not thrown away: they stay in the bot's records, and the log channel entry for the cancellation lists them, beneath the cancellation's own line — who accepted, was unsure, declined or never answered, and, if the reserves had already been placed, who was sent to which team and who was on standby. A round that ends cancelled because every session was entered as `CANCELLED` keeps its call until a day after the round, as any round does, unless its division or season is cancelled first, its buttons refusing every answer meanwhile; its answers are still listed in the log channel beneath its `Round cancelled` entry.

**Cancelling a division or the season takes down every call still standing in it,** with its last notice and its reserve-distribution message, that of a round already raced or ended as not held included, without waiting for the day after. Those rounds' answers are kept and are not listed in the log channel. A call the bot is not allowed to delete is handled as above. One left standing because its take-down was discarded when its own round was cancelled is not taken down again, and stays for you to delete by hand.

**A day after a round, its messages come down too.** The call, the last notice and the reserve announcement are each deleted from the channel they were posted in, even if the division's check-in channel has been changed since. A last notice or an announcement too long for one Discord message is posted as several, and all of them come down. A deletion Discord refuses stops the queue; once a league admin discards it, it is named for you to delete by hand. The last job, which marks the round's check-in over, cannot be discarded, only retried: without it the next restart would delete every answer of the round.

**A cancelled round charges nobody**, and neither does a round whose check-in call never got posted — no call means no records were ever opened, and the round quietly counts as perfect attendance for everyone. The log channel reports the failure loudly when it happens, and it is worth acting on.

**The sheet is also posted at each end of the season.** Approving the season posts an **opening sheet** — every driver in a full-time seat on zero (a reserve joins the sheet with the first round they are placed for), read from the seats rather than from an attendance record that does not exist yet, ordered alphabetically by team and then by driver. `/season complete` posts a **final sheet**, holding the record at that division's last round with results, a division cancelled earlier in the season excepted. Both go to the same attendance channel, as drawings where you turned pictures on and as the ordinary list where you did not. Neither is about a round, so a cancelled round does not stop either. At approval, each division's opening sheet is a job on the change queue: one Discord refuses stops the queue until it is retried, and once a league admin discards it, your confirmation of the approval names it. The final sheet is a job in the same way: one Discord refuses stops the completion until it is retried, and once a league admin discards it, the completion's reply names it.

> **The final sheet is the one thing that does not replace what came before it.** Every other posting deletes the previous sheet so exactly one stands in the channel; the final one is posted **beside** the last round's and both stay. It is the season's last word and nothing should be able to delete it. The opening sheet behaves normally — the first round's sheet replaces it in the usual way, so you are never left with a stale opening sheet beside a live one.

---

## Pardoning a driver

Sometimes there is a reason, and the bot has no way of knowing it. Pardons are granted from the **🏳️ Attendance Pardon** button on the penalty review — the same review where you settle the round's on-track penalties — and only there.

It opens at once and asks for three things: the driver, chosen from the drivers the round's check-in holds a record for (typed by account name, test name or mention where there are more than 25, a bare ID being refused), which of the three charges you are lifting, chosen as *No-RSVP*, *Absence* or *No-show*, and a justification. A round the check-in holds no record for has no one to pardon: the button says so and opens nothing. **The justification is for your records only.** It is never shown to the league, which is the point — a driver's reason for missing a race is their own business. As with a penalty's texts, it may mention a driver, but one that mentions a role, `@everyone` or `@here`, or holds an emoji or Discord markup, is refused.

Each pardon lifts one charge, so a driver who never answered *and* did not show can be pardoned once or twice depending on how generous you feel. The bot checks the pardon matches what actually happened and refuses one that does not — you cannot pardon a no-show for someone who declined.

Pardons are staged with the round's penalties and listed alongside them for review before you commit. A pardon staged by mistake comes off with its own **Remove Pardon** button, and everything else you staged stays as it is. **Once the post-race penalties are approved, that round can no longer be pardoned** — the pardons you granted and the charges you did not both stand until the round's results are amended.

---

## When a sanction does not apply

After a penalty review, an amendment or a points amendment (`/results amend review`), **each driver over the threshold is sanctioned in a job of their own**: for an autoreserve a check that the driver can be moved, then the sanction's save, then, except for a test driver, who holds no roles, the change of their roles, and after them the sanction's announcement, each a job of its own. Nothing that did apply is undone. A sanction that does not apply is never kept quiet, and **it stops the queue**: the drivers after it, and everything else waiting, run once it is cleared.

1. **Read the notice.** The ❌ message in the log channel, with **Retry** and **Discard** buttons, names the driver, the sanction and the reason. While the bot is still trying it names no `/attendance sync` command, since a sync would apply what the retry applies.
2. **Put the cause right.** Usually it is a division with no Reserve team, or the bot lacking the permission to change a driver's roles. Then wait, or press **Retry** at once; see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue). A retry applies only what is owed: a driver already sacked is not sacked again, nor one already moved to the Reserve team moved there again, and where only the change of roles was refused the sanction stays saved and the retry changes the roles and posts the announcement. The roles are changed even if attendance has been turned off meanwhile.
3. **Or have a league admin press Discard.** The sanction is dropped and the others go ahead. The reply to your approval, and the approval's own `Incomplete` line in the log channel (`Penalty review approved`, `Round amended` or `/results amend review`), name each driver and sanction not applied, ending with the exact `/attendance sync` command to run, which names the round the change concerned, never the division's last round, where a sync applies nothing; the reason is in the stop notice you read first. An autoreserve whose check was discarded is left unapplied and named the same way. Run by `/attendance sync`, the failures are named in that sync's own `/attendance sync | Incomplete` entry instead, and a role change Discord refuses leaves the sanction applied. A line saying *applied, but their roles were not taken back (or changed)* means the sanction is saved and only its role change was discarded: take the roles it names from the driver, and give them any it names, by hand; the announcement still posts, and the sync will not apply it again. A line saying *applied, but not announced* means the sanction did take effect and only its announcement was discarded: there is nothing left to apply for that driver, and **the sync will not announce it either**, because a driver already sacked is not sacked again, nor one already moved to the Reserve team moved there again. Post that one in the verdicts channel yourself. Where the card did reach the channel but the bot could not save that it had, the line says instead that it was posted, in whole or in part, and links what still stands: delete that by hand, then post it in the verdicts channel yourself. A discarded job that works out who is owed a sanction is named in the same reply and `Incomplete` line: none of that division's sanctions was applied, and the line ends with the `/attendance sync` command to run. While the season is pending completion a sync is refused, so after an amendment the reply and the log say to amend the round again instead, as for a discarded repost.
4. **Run `/attendance sync`** with the division and round it names, once a sanction has been discarded. It is acknowledged at once. It recalculates that round and every later one whose penalties are approved and applies whatever is still owed at the round it names, in one save (naming the division's last round applies nothing, and naming an earlier one applies what is owed at the latest approved round before the last), and then, as jobs on the change queue, announces each sanction in the verdicts channel as usual and reposts the lineups and the latest sheet. The acknowledgement is updated with what it applied and anything still outstanding, and ends, after the sanctions applied and not applied, with **⚠️ Image notices**, listing each banner, verdict card, lineup and sheet it drew with notices, each with a *see them in the log* link.

Running it twice does no harm: a driver already sacked is not sacked again, nor one already moved to the Reserve team moved there again. It is available only while the season is ongoing and for a round whose penalties have been approved, and is refused, with nothing changed, if a channel it would post to cannot be reached — or while a round of the division is being amended, until that amendment has finished. You can also use it to put a division's attendance right after anything else went wrong in a round's scoring.

> **A lineup or sheet that could not be redrawn is a job too.** The lineup after a sanction, and the sheet for this division and for each other division a sacked driver sat in, stop the queue like any job. Discarded, a lineup is posted with the next change to that division's drivers, and a sheet is named with the `/attendance sync` that posts it again, or, while the season is pending completion, with `/results rounds amend`. Where a penalty or appeals review, an amendment or a points amendment posted either one and the bot could not save that it had, the line says that it was posted, in whole or in part, links what still stands and asks you to delete it by hand.
>
> `/attendance sync` is one change on the queue: its recalculation and sanctions are saved together, and the banner (raised only where the round's own does not stand last in the verdicts channel), the cards, the latest sheet, and each lineup and sheet a sanction touches, follow as its later jobs, so that a stop or a restart finishes them without recalculating again, the new message posted before the old one is deleted by a job of its own. A sheet Discord refuses, or a lineup whose text it refuses, or whose channel is unset, stops the queue until you put it right and it is tried again, by you or by the bot. A sheet whose old message could not be deleted leaves two sheets in the channel: delete the old one by hand once a league admin has discarded it.

## When the attendance itself was not recorded

Different from the above, and more serious. Approving a penalty review records who attended the round and awards the attendance points. Both write to the league's record, and the thresholds above are read from it, so a failure here could see a driver sanctioned later on a total that was never right.

**That is why the record is saved in the same save as the penalties and the points.** A fault in it fails the whole approval: nothing is changed, the review stays open, and the queue stops at that job with an ❌ notice in the log channel. The sanctions are never reached, so no driver is sacked on a number the bot already knows is wrong. Press **Retry** once the cause is repaired, or have a league admin press **Discard**: the reply to your approval then says that nothing was changed and to press **✅ Approve** again, and the review is posted again at once, with a fresh prompt in place of the dead one. What you had staged was never saved, so stage it again.

There is no `ATTENDANCE_RECORD | Incomplete` entry for an approval any more, and nothing to repair with `/attendance sync` afterwards: the record is either saved with the approval or the approval did not happen. A sheet or an announcement that failed to post is a different matter and leaves the record right, so it does not make the sanctions wrong. While it is stopped on the queue it does delay them. `/attendance sync` still recalculates a round's record where something else went wrong in its scoring.

---

## When the check-in call never went out

The most damaging of the three, and the quietest. A round whose check-in call never posted opens no attendance records at all — so nobody is asked whether they are racing, nobody can be marked absent, and the round is scored afterwards as **perfect attendance for the whole division**. Nothing about the finished round looks wrong.

The call is a job of the change queue, so a call Discord refuses, or whose check-in channel is unset or gone, **stops the queue**. You find out from the ❌ stop notice in the log channel, posted at the moment the call fails. It names the division, the round and the reason, says what is left for the round, and carries the **Retry** and **Discard** buttons (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)).

**Put it right before the round's check-in deadline.** Once the deadline has passed, Retry posts no call, and neither does the bot's own next try: nobody could answer it, and every driver would be recorded as not having answered. The round's check-in is closed instead, any answers kept from an earlier call are cleared, and the round counts nothing against anyone, whether or not the bot restarts. That is when the log channel gets an `ATTENDANCE | check-in call | NOT POSTED` entry: once the deadline has passed with no call standing. It gives no command, as a call can no longer be posted by then.

**Find the cause before you post anything.** The stop notice says what went wrong, and it is nearly always one of two things: the division's check-in channel has been deleted, renamed or had the bot's permissions changed, or Discord refused the message. Posting the call again before you have fixed that just fails a second time.

1. **Read the reason** in the stop notice. A connection to Discord that failed is named apart from a refusal, as Discord not being reached or not answering. Where the call was to carry a picture, the notice says what became of that too (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)). Where the post timed out, the notice says the call may have landed all the same: look in the check-in channel, and if the call is there, delete it by hand, since the bot posts the call again on its next try.
2. **Put the cause right** — usually restoring the channel in `/attendance channel rsvp`, or giving the bot permission to post and embed links there. The command refuses a channel where the bot still lacks a permission, and names it.
3. **Press Retry** on the stop notice, and the call is posted. Where a league admin has discarded the job instead, post the call with `/attendance post-check-in`, naming the division and the round. The stop notice gives you the command with both already filled in, so you can copy it straight out.
4. **Check the reply**, where you posted the call by hand. It is acknowledged as under way and then updated with whether a call is now standing once the queue has run it, not merely that the command was accepted — so a second failure is not mistaken for a success. Where the call's picture was drawn with notices, the reply ends with **⚠️ Image notices**, naming the picture with a *see them in the log* link and its notices.

The call goes out exactly as the scheduled one would have, opens the round's attendance records, and the last notice and the deadline already scheduled for the round still apply.

**The stop notice says what is really left for the round.** Usually that no attendance records were opened. After `/round amend` it may be something else: an earlier call still standing, whose answers count, in which case there is nothing to post by hand and the notice gives no command; or answers to a call taken down, which count if the call is posted before the deadline.

> **It will refuse you where a call would do harm.** It works only while the season is being raced, and never for a cancelled round. If a check-in call is **already standing**, use [`/round amend`](configuring-the-core-bot.md#step-13--running-the-season) instead — that takes the old call down and posts a new one carrying every answer already given across, where a second call would split your division's answers between two messages. If the call is **not yet due**, the scheduled one is still coming and posting now would override the notice period you set. And if the **deadline has passed**, a call posted now would arrive with its buttons locked, so nobody could answer it. Nor will it post for a round whose **check-in is over** — closed at its deadline, given up, or taken down a day after the round — since there is nothing left to answer.

**If you are reaching for this often, something is broken that nobody has fixed.** It is a repair, not part of running a season — a league that needs it every few rounds has a channel or permission problem worth chasing down properly.

---

## What you cannot change

Worth knowing so you do not go looking for the setting.

| What | Why not |
|---|---|
| The wording, layout and buttons of the check-in call | Fixed. The graphic beside it is yours to draw once the image module is on |
| Which drivers get asked | Everybody seated in the division, including the Reserve team. There is no opting out and no per-driver exemption — a pardon after the fact is the mechanism |
| Whether a mystery round gets a call | It always does. Unlike forecasts, check-in does not care that the circuit is secret |
| How reserves are ordered for a seat | By when they accepted, earliest first. Changing your answer and changing it back puts you at the back of the queue |
| Which team a reserve lands in | Worked out from who is missing. A team with nobody at all comes first, then one whose driver declined, then one whose driver never answered, then one with an empty seat, and last a team whose only gap is a tentative driver. Every team gets one before any team gets two, and where two are equal the team further down the constructors' table is served first |
| Marking somebody present by hand | There is no command. Presence comes from the results; correct the results with `/results rounds amend` |
| Having both auto-reserve and auto-sack | Mutually exclusive by design |
| Where the sanction announcements go | The division's verdicts channel, alongside your penalty decisions |

---

## Checklist before a season

Worth running through before the season is approved.

- [ ] `/module enable results` has been run, and then `/module enable attendance`
- [ ] Every division has a check-in channel **and** an attendance channel, including any you created by copying another
- [ ] Every division has the role you want pinged
- [ ] Every division has drivers seated in its Reserve team, if you want reserves distributed
- [ ] The three timings are what you want, and `/attendance config show` agrees
- [ ] The first round is far enough away that its check-in has not already been missed — the review withholds the Approve button if not, so this one is worth settling before you get there
- [ ] The three penalties are what you want
- [ ] Auto-reserve or auto-sack is set to a number you would defend, or deliberately left off
- [ ] If either is on, every division has a Reserve team and a verdicts channel
- [ ] If you want pictures: the image module is on, the two aspects are toggled, and the sheet's drawing file has rows enough for your biggest division
- [ ] You have watched one full round go by with `/test-mode advance` and `/attendance test rsvp`

---

## If something looks wrong

| What you see | Usually means |
|---|---|
| No check-in call for a division | No check-in channel set for it, or the module is off |
| A division's calendar names a round and a check-in window, with no Approve button | That round is already inside the window — its call fell due before you ran the review. Only the latest such round is named; put it right and the earlier ones go with it. Move the round, or shorten the notice, and review again |
| A call that never appeared, and a ❌ stop notice in the log channel | The bot could not post it. No records were opened, so the round is a free pass for the whole division until the call is posted, unless the notice says an earlier call still stands or answers to one are kept. Put right the cause the notice names, then press **Retry**, or run `/attendance post-check-in` where the job was discarded |
| No check-in for a round you moved or re-tracked | The round was moved past its own check-in deadline, so the check-in stayed closed. Check the round's time against your deadline setting |
| A driver says they answered the check-in, and the sheet says they did not | Run `/attendance answers` with the division and the round: it shows, for each driver, every press with its time, the answer standing and any press the bot refused with its reason (for instance *the deadline had passed*, with the moment it was judged against; a press repeating the answer held shows no such moment), and names those who never pressed a button. Only you see the reply and nothing is logged. A driver placed after the call went out and refused a late press is not listed, since they hold no record for the round. It serves the running season only |
| A round where nobody was charged anything | The round was cancelled, or its call never posted — check the log channel, which reports a failed call loudly. A call still inside its deadline can be posted with `/attendance post-check-in` |
| `/module enable attendance` refused | Results & standings is off, or a season is already running |
| Attendance switched off by itself | Results & standings was turned off and the cascade warning confirmed, which takes attendance with it. Its settings and every division's channels are kept: switch results & standings on, then attendance, once the season allows it |
| Check-in stopped mid-season and will not come back | Attendance was switched off, directly or by turning results & standings off. It stays off until the season ends |
| `/attendance config` on a timing refused | Either the season's placements are confirmed, or the value would put the three out of order. The reply says which |
| Auto-reserve or auto-sack refused | The other one is set. Set it to `0` first. Auto-reserve is also refused while the Reserve team has no role: give it one with `/team modify team:Reserve` |
| A driver over the threshold who was not sanctioned | Either they are in the Reserve team already, under an auto-reserve, which is intended; or they reached the limit at the division's last round, where nobody is sanctioned, and the drawn sheet's mark and the review's warning said so; or the sanction failed. After a review it stops the queue: the log channel's ❌ notice names the driver and why. Put it right and press **Retry**. Where it was discarded, run `/attendance sync` |
| An approval's reply says it is under way and never changes | A job behind or ahead of it, a sanction or the sheet among them, has stopped the queue. Read the ❌ notice in the log channel; see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue) |
| Points charged later than you expected | They are charged when post-race penalties are approved, never at provisional results |
| A driver charged for a round they raced | They are in no session's results. Correct the classification with `/results rounds amend` and the round is recalculated |
| Reserves not distributed | The Reserve team has no role, so the league runs without reserves and nothing is posted (`/team modify team:Reserve` sets one). Or nobody in the Reserve team accepted, or there was no vacancy — an accepted seat is never a vacancy, however slow the driver was to answer. Where nobody accepted, the post names the teams still short |
| A reserve told they are on standby | Every team that needed one already had one. That is the intended outcome, not a failure |
| Text where you expected a picture | The check-in call or the sheet was posted, but its picture could not be drawn. The log channel names the reason |
| A driver assignment refused with the images module on | The sheet's drawing file has fewer rows than the division now needs. Enlarge it |

---

## Commands

Every command is run in the bot's usual command channel, with the module on.

| Command | Options | Who | What it does |
|---|---|---|---|
| `/attendance channel rsvp` | `name`, `channel` | League manager | Sets the channel a division's check-in calls are posted in. `name` is the division's |
| `/attendance channel attendance` | `name`, `channel` | League manager | Sets the channel a division's attendance sheet is posted in. `name` is the division's |
| `/attendance config rsvp-notice` | `days` | League manager | Sets how many days before a race the check-in call is posted, at least 1. Can be changed only until the season's placements are confirmed |
| `/attendance config rsvp-last-notice` | `hours` | League manager | Sets how many hours before a race the drivers who have not answered are reminded; `0` sends no last notice. Can be changed only until the season's placements are confirmed |
| `/attendance config rsvp-deadline` | `hours` | League manager | Sets how many hours before a race check-in closes; `0` keeps it open until the race starts. Can be changed only until the season's placements are confirmed |
| `/attendance config no-rsvp-penalty` | `points` | League manager | Sets the points for never answering; `0` charges nothing |
| `/attendance config absent-penalty` | `points` | League manager | Sets the points for not racing without having accepted, added to the ones for never answering; `0` charges nothing |
| `/attendance config no-show-penalty` | `points` | League manager | Sets the points for accepting and not racing; `0` charges nothing |
| `/attendance config autoreserve` | `points` | League manager | Sets the total at which the bot moves a driver to Reserve; `0` switches it off. Any other value is refused while auto-sack is on, or while the Reserve team has no role |
| `/attendance config autosack` | `points` | League manager | Sets the total at which the bot takes a driver out of every seat; `0` switches it off. Any other value is refused while auto-reserve is on |
| `/attendance config show` | — | League manager | Shows all of these settings, to you alone |
| `/attendance answers` | `division`, `round` | League manager | Shows how each driver answered a round's check-in, and when, to you alone |
| `/attendance post-check-in` | `division`, `round` | League manager | Posts a round's check-in call by hand, where the bot's own never went out |
| `/attendance sync` | `division`, `round` | League manager | Recalculates attendance from the round you name on, and applies any sanction still owed |
| `/attendance test rsvp` | `division` | League admin | Sets drivers' answers in bulk, one `<@driver>, accept` to a line. Only while test mode is on |

`/module enable attendance` and `/module disable attendance`, which switch the module on and off, are a league admin's: see [Step 2](#step-2--switch-attendance-on).
