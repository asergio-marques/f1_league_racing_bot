# Setting up the weather module

Turn the weather module on and every round gets a forecast — a chance of rain days ahead, then the conditions session by session, then the final word two hours before the lights go out. The bot works it out itself and posts it on its own; you never ask it for a forecast.

This guide is the **order to do things in**, from switching the module on to a season posting forecasts. Every command is listed at the end, under [Commands](#commands), with its options and who may run it. The settings that turn forecasts into pictures are in [Setting up the image module](configuring-the-image-module.md).

This guide covers the weather module only. Setting the bot up, creating a season, adding divisions and adding rounds are a job of their own — follow **[Setting up the bot for your league](configuring-the-core-bot.md)** for those. Where weather depends on one of them, it is named and linked, not explained.

---

## A note on three words

**Phase** — one of the three forecasts the bot posts for a round. They are not three different messages sitting side by side: each one **replaces** the one before it, so your drivers only ever have one forecast to look at.

**Horizon** — how long before the race a phase is posted. Phase 1's horizon starts as five days, phase 2's as two days, phase 3's as two hours. These are the only timings you can change.

**Slot** — a stretch of a session with its own weather. A short qualifying has up to two, so it can dry out halfway through; a long race has up to three. Phase 3 is the phase that fills them in, and it draws how many a session gets. The most it can get is fixed by the kind of session it is, and you cannot change it.

---

## Before you start

**The bot must already be set up, and you need a season to attach forecasts to.** Weather does nothing on its own — it works round by round, so there must be rounds. If you have not got that far, follow [Setting up the bot for your league](configuring-the-core-bot.md) first; this guide picks up from there.

**Who is allowed to run what.** Every command below also has to be run in the bot's usual command channel by someone with the usual bot role.

| Commands | You need |
|---|---|
| `/module enable weather` and `/module disable weather` | The **league admin role** |
| `/weather config` — the three timing commands | The **manager role**, and the module already on |
| `/weather channel` | The **manager role**, and the module already on |
| Anything under `/images` | See the image guide |

> **Every command in this guide is gated on the module being on.** Run one before step 1 and you are told the Weather module is not enabled — not that you lack a permission. Step 1 genuinely has to come first.

> **The timings can only be set before a season's placements are confirmed.** All three `/weather config` commands are refused from that moment until the season ends, and the timings in force are the ones the bot noted when the season was approved. If you are going to change them, change them now — see step 3.

---

## Step 1 — Switch it on

```
/module enable weather
```

Nothing is generated yet. The bot needs a channel to post in and a season to work through, which are the next two steps.

The switch answers at once that it is turning the weather module on, and updates that reply once it has.

> **Switching it on is refused once a season's placements are confirmed.** Weather cannot be bolted onto a season in progress: turn it on before you confirm placements, or wait for the next season. A switch-on asked just before an approval and still waiting its turn when the approval goes through is refused then, the same way.

Turning the module off stops every forecast still to come, and only those. Your result submissions and your check-ins carry on for the rest of the season exactly as before — switching weather off is not a way to quieten the other modules. It does not forget your channels, your timings or the phase results already recorded — turn it back on and they are still there, once the bot has checked each forecast channel. **It does take down the forecasts already posted:** each division with one standing, a mystery round's notice or an invalidation notice included, gets a silent note in its forecast channel, *Weather Forecasts Withdrawn*, saying the forecasts posted there are no longer valid and no further ones will be posted this season, and each forecast is then deleted, every part of one with it. The reply says so where one stands. A division whose forecast channel is no longer set has its forecasts deleted with no note, and the log channel names it and the command that sets the channel. The deletions wait until the note is up; should Discord refuse the note, a league admin's **Discard** lets them go ahead. A deletion Discord refuses holds nothing else back and is tried again; see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue), where a **Discard** leaves the forecast named in the log channel, with a link to each message, for you to delete by hand. A channel deleted from the server, or given to another setting while weather was off, is named under *"⚠️ Set these again"* with `/weather channel`, and the second is cleared from the module. A channel the bot can no longer see or post in, or attach a file to where a forecast picture could be posted, keeps weather off: the reply names what is missing, and you give the bot the permission back, delete the channel, or give it to another setting, then run `/module enable weather` again. While weather is off, any other setting may take its channels.

---

## Step 2 — Give every division a forecast channel

```
/weather channel  name: Division One  channel: #div1-weather
```

Forecasts are posted **per division**, so a league with three divisions sets three channels. There is no server-wide forecast channel and no default — a division without one is a division the bot cannot post to.

The command answers at once ("⏳ Setting the weather forecast channel for **Division One** to #div1-weather. …") and updates that reply once it has run. The same request asked again while the first is still waiting is refused as a repeat. It is judged again as it starts: weather switched off, the division deleted, the season ended or the channel taken for another job meanwhile refuses it then, and a division renamed meanwhile still gets its channel. It runs even while the change queue is stopped at a job, which stays stopped. A forecast waiting for want of its channel goes up as soon as the channel is set, with no Retry needed (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)).

**This is the thing that blocks a season.** While weather is on, a season cannot be approved until every division has a forecast channel, and the bot names the ones that are missing.

**The bot needs View Channel and Send Messages in it, and Attach Files while the weather aspect draws pictures.** `/weather channel` refuses a channel lacking one, naming each permission missing and saving nothing, and confirming a season names a division whose forecast channel has since lost one, with the permission, as it names a channel that is gone.

Each forecast also **pings the division's role**, the one set when the division was created. That is the role your drivers need if they want to be told a forecast has arrived. The role is notified whether the forecast is posted as text or as a picture. A forecast too long for one message goes out in parts; where Discord refuses one of them, the parts already up are taken down and the whole forecast is tried again, by you or by the bot, until it is up or a league admin discards it (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)).

**Change a division's forecast channel and what is posted moves with it.** Every forecast, notice and note standing in the old channel is posted in the new one as it stood, pinging nobody, and then deleted from the old one. Where you have deleted one part of a forecast by hand, only what is left moves. What stood in a channel deleted from the server is not brought back.

The bot's own workings — the numbers behind each draw — go to the log channel instead, never to the forecast channel. Your drivers see the forecast; you see how it was reached.

> **A division copied from another does not inherit its forecast channel.** The copy starts with none, and nothing warns you at the time — it surfaces later as a season that will not approve. Set it explicitly.

---

## Step 3 — Decide when the forecasts land

Three settings, and they are the only real dials the weather module has.

| Command | What it sets | Starts as |
|---|---|---|
| `/weather config phase-1-deadline` | Days before the race that the chance of rain is posted | 5 days |
| `/weather config phase-2-deadline` | Days before the race that the session outlook is posted | 2 days |
| `/weather config phase-3-deadline` | Hours before the race that the final forecast is posted | 2 hours |

Each one must be at least 1, and they have to stay in order — phase 1 earlier than phase 2, phase 2 earlier than phase 3. The bot works that out in hours, so a phase 2 of 2 days and a phase 3 of 48 hours is refused for landing at the same moment. When it refuses, it shows you both values in hours so you can see why.

Each command is acknowledged at once, and that message is updated with the reply. If the save fails, nothing is saved, the reply tells you to run the command again, and the queue goes on.

Every reply also tells you where the other two stand, which saves setting one and forgetting what it now sits next to. Give one the value it already has and the bot says nothing changed, writes nothing, and records that in the log channel.

**Do this before the season is approved.** The bot notes the timings at approval and works to those for the whole season. Afterwards the commands are refused outright, and there is no way to shift a running season's forecasts.

> **They also decide how late you can approve.** A season holding a round whose phase 1, 2 or 3 deadline has already passed is named in `/season placements-review`, which then offers no Approve button, and the approval refuses on the same finding — a first round three days away cannot honour a five-day phase 1. Approve earlier, shorten the deadline, or move the round with `/round amend`. Test mode is not exempt, so a test season needs its rounds set beyond all three.

> **The posts do not quote your timings back.** Each one is titled by what it is — "Initial chance of rain", then "Initial session forecast", then "Final session forecast" — and says nothing about when it arrived or when the next is due. The first two promise a further forecast later on, and the second tells drivers it will be an accurate one. So whatever you set here, the wording is right: move phase 1 to seven days and the post reads the same as it did at five.

> **An amended round keeps the timings you set here.** It used to fall back to 5 days, 2 days and 2 hours whatever you had configured; it no longer does. A forecast is thrown away only where the round has moved far enough that it would not have been drawn yet — move a round by an hour and the forecasts already posted stand, move it by a month and they are withdrawn and drawn again. The confirmation names which before you commit.
>
> Confirming puts the amendment on the change queue. Once it is saved, the bot puts the forecast channel right: the notice that the forecasts no longer stand goes up, and the withdrawn forecasts come down after it. A post Discord refuses holds back that division's later posts until it goes up or a league admin discards it, and a deletion it refuses holds nothing back (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)). A phase whose moment passed while the amendment waited its turn is drawn as soon as it goes through, unless the race itself has gone by. Where that makes several phases due at once, each is drawn and logged and only the latest is posted.

> **A restart keeps them too.** When the bot starts again with forecasts still outstanding, it works out which ones it missed from your settings rather than from 5 days, 2 days and 2 hours. Where several phases of a round fell due while it was down, each is drawn and logged and only the latest is posted. It only catches up on rounds still to come, though: if you cancelled a round or a division, or the race itself went by while the bot was down, that round gets no forecast. A mystery round whose notice fell due while the bot was down gets the notice when the bot starts, on the same terms.

> **A mystery round can be changed to another type.** A mystery round's notice is no forecast, so it never blocks an amendment: give the round another format and a circuit together and it is allowed, the notice comes down whatever weather's switch, no invalidation notice is posted (save where one from an earlier amendment still stands), and the round's forecasts follow at your timings, at once for any whose moment has passed. A notice Discord refuses to delete holds nothing back and is tried again. Moving a mystery round's date, leaving it a mystery round, keeps a posted notice as it stands. A mystery round whose notice has not been posted, moved or made a mystery round inside phase 1's lead time, gets it at once, while its race is ahead and weather is on, and `/round rearm` and `/season rearm` post it too. If Discord refuses that notice and a league admin discards it, only `/round rearm` or `/season rearm` posts it again. A mystery round's weather is never revealed by amending it: the game sets it on the day.
>
> **The confirmation names only forecasts that were drawn.** Where a round has none it says nothing about forecasts, and with weather off it names each forecast withdrawn without promising a redraw.

> **A round's circuit is fixed once its first forecast is out.** That forecast was drawn for that circuit and cannot be unsaid, so `/round amend` refuses a bare track change from then on — and refuses a format change once the second forecast is out, that one having been drawn for the round's sessions. Moving the round in the same change puts the forecasts back in question and lets both through, which is the way to correct a circuit late.

To see what is currently set, run `/weather config view`. It answers privately with all three, at any time: with no season, while one is being set up, or mid-season, when what it shows is what the season is running on. Both season reviews list them too, in the same words.

---

## Step 4 — Know what a round's format does to its forecast

You choose a round's format when you add the round; this is what each one does to the weather.

| Format | Sessions in the forecast | Most slots each |
|---|---|---|
| Normal | Qualifying, Race | 2, 3 |
| Sprint | Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race | 2, 1, 2, 3 |
| Endurance | Qualifying, Race | 3, 4 |
| Mystery | None — see below | — |

The bot draws how many slots each session gets, from one up to the number shown; a session forecast as **Mixed** gets at least two wherever it can. A longer session can get more, so its weather has more room to change. None of this is a setting; it follows from the format.

> **Mystery rounds get no weather.** Nothing is worked out, so the log channel gets no calculation. At the phase 1 moment your drivers get a fixed notice saying the weather is not decided in advance and the game will set it at race time — and where the image module is on, that notice is drawn from a template of its own rather than posted as text. It pings nobody, because the conditions are as unknown to you as to them. Nothing is posted at the phase 2 and phase 3 moments.

> **A stuck forecast waits on its own division only.** A phase is first drawn and recorded, its calculation going to the log channel in the same step, and its forecast is posted after. A forecast Discord refuses, or whose forecast channel has been unset or deleted, holds back that division's later posts (its notice names `/weather channel` where the channel is the fault); other divisions and your commands carry on. Put it right and it goes up. The earlier phase's forecast comes down only once the new one is up, so the earlier one stands while anything is stuck. A forecast not up by the race's start is dropped. If a league admin discards a forecast, the draw stands, recorded and logged, and only `/round rearm`, `/season rearm` or an amendment that withdraws it posts it again. A forecast you delete by hand stays deleted until something on it changes that calls for a new one, and the log channel says it was deleted. Where you delete one part of a forecast posted in several, the rest stays up until the forecast is replaced or due to come down. See [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue).

**A round needs a track for weather to be possible.** The chance of rain is drawn from the circuit, so a round with no track recorded cannot be forecast. Phase 1 is blocked for that round, and the log channel says so, naming the round as "round 3 in **Pro**" and the reason. It does the same where a circuit's spread is too wide for a draw to be possible. Nothing reaches the forecast channel. Mystery rounds are the deliberate exception.

---

## Step 5 — Decide between text and pictures

Out of the box, forecasts are text. With the image module on and the weather output switched on, the same three forecasts arrive as pictures instead, on a message carrying just the division role.

```
/module enable images
/images config toggle aspect:Weather forecasts
```

There are **six** weather drawing files, not three: one per phase, a sprint version of phases 2 and 3 — because a sprint weekend has four sessions to show rather than two — and one for the mystery-round notice. The bot picks by the round's format and nothing else.

Follow [Setting up the image module](configuring-the-image-module.md) for the order — the drawing files, the weather symbols, and the flags a forecast draws for the round's country. A forecast leads with the **grand prix** and puts the **circuit** on the line beneath it, and names the country nowhere: that is what the flag is for.

> **A picture never delays or changes a forecast.** The bot works the weather out, saves it and logs it first, and only then draws. If the drawing fails for any reason — a drawing file the bot will not accept, the converter missing, a setting or round it cannot read, or any fault in the drawing — or Discord refuses the picture, the text forecast is posted exactly as it always was, at once, and the reason goes to the log channel. Where you have switched pictures off no picture was due, so nothing is recorded. Your drivers always get a forecast.

---

## Step 6 — Try it without waiting

You are not going to wait five days to find out whether any of this works.

```
/test-mode toggle
/test-mode advance
```

`advance` fires the next scheduled event due — often the next weather phase, but equally a results collection or a check-in call where those modules are on — straight away, and posts it to the real channels so you see exactly what your drivers will see. A weather step is asked of the change queue and the reply says so; the forecast follows as soon as the queue reaches it. A forecast or note a league admin discarded is not offered, nor is a note for a division with no forecast channel. A round whose race has been run has its weather steps passed over — `advance` moves on to the next step, naming each one it passed over in its reply, and `/season status` marks them ⏭️ — so rehearse weather on rounds dated in the future. A step that has already run is passed over the same way. Run it again for the next one. `/season status` shows what is still pending. [Testing with test mode](test-mode.md) covers the whole of it.

> **Test mode is a core feature.** How a season is put in it and what ending it does are in [Test mode](test-mode.md); this guide covers only what it changes here.

> **Leaving test mode clears out every forecast the bot is holding**, not only the ones it posted while you were testing, each deletion a job on the change queue. The note of a cancelled division or season stays. That happens when you toggle it off in configuration, or when the test season ends.

---

## What your drivers see

Three posts per round, each replacing the last, so the channel never fills up with stale forecasts.

**Phase 1 — the chance of rain.** The track and one number, as a percentage. That is the whole forecast at this stage; it says nothing about individual sessions yet.

**Phase 2 — the session outlook.** Every session in the round gets one word: **Sunny**, **Mixed** or **Rain**, with a symbol beside it. Mixed is the interesting one — it means the session is expected to change while it runs.

**Phase 3 — the final forecast.** Every session gets its actual weather, slot by slot, drawn from five: **Clear**, **Light Cloud**, **Overcast**, **Wet** and **Very Wet**. A session whose weather holds steady shows one word; a session that changes shows the sequence joined by arrows, so `Light Cloud → Wet → Very Wet` is a race that turns during the running.

The higher the chance of rain from phase 1, the more rain and mixed sessions phase 2 tends to hand out, and the wetter phase 3 tends to draw. It is a draw, not a decision — a low chance of rain can still produce a wet race, which is the point of the thing.

**Three other kinds of message** can appear in the same channel:

- **A mystery round notice**, at the phase 1 moment, or at once where an amendment or a re-arming finds it owed, pinging nobody.
- **An invalidation notice**, if a round's track, time or format is changed after a forecast has gone out. It names the round and lists what changed of its track, date and format, old and new, tells drivers the old forecasts no longer count, and says a fresh one follows automatically where one will: a round made a mystery round is told none will, and a notice posted after the race says neither, while one already up keeps what it said. An example is below. It comes down once a forecast given after the amendment, or the mystery round notice, is up; one posted again with its old figures does not count. Amend the round again before then and a new notice replaces it, pinging the role again, save for a mystery round that stays one and whose mystery notice is up. It begins by mentioning the division's role and pings it, as a forecast does; a division with no role set gets it with no ping. Should a league admin discard it, `/round rearm` or `/season rearm` brings it back, listing the round's latest change.
- **A cancellation note**, if a round, a division or the whole season is called off, or a round ends cancelled because every session was entered as `CANCELLED`, saying no forecast is coming. A round's note is posted at the moment its first forecast (or a mystery round's notice) would have been, in place of it; where a forecast, a mystery round's notice or an invalidation notice already stands when you cancel, the note is posted at once and each is then deleted. A note with nothing to replace is never posted once the race has started, and no round's note is posted from 24 hours after it. A note whose channel is not set waits for it; a cancelled division's or season's note is not posted, and the log channel names the command. A note Discord refuses holds back that division's later posts, and a deletion it refuses holds nothing back and, once discarded, is named for you to delete by hand. Cancelling a division or the season posts its note at once, then deletes every forecast, mystery round's notice and invalidation notice still standing in the division, those of rounds already raced or ended as not held included. The note is posted silently: it sits in the channel but pings and pushes nobody.

**What is posted stays true.** Where a round's number changes, or the division's role is replaced, the forecasts, notices and notes showing it are edited where they are, pinging nobody.

An invalidation notice reads like this:

```
@Division 1 ⚠️ **Weather Forecast Invalidated**
Round 1 (Suzuka International Racing Course) has been amended, and the forecasts posted for it no longer stand.
**Track:** Silverstone Circuit → Suzuka International Racing Course
**Date:** Sunday, 1 March 2026 20:00 → Sunday, 15 March 2026 20:00
**Format:** Normal → Sprint
An updated forecast will be posted automatically.
```

> **Nothing arrives with the module switched off.** The cancellation note, the mystery round notice and the invalidation notice are all this module's own output and wait for it. With weather off, a cancellation posts nothing in the forecast channel, and amending a round still throws its old forecasts away and deletes the messages that carried them, but nothing is posted in their place and no new forecast is drawn. Weather cannot be switched on again before the season ends, so none is drawn for that round.

**And some disappear.** The invalidation notice is deleted once the forecast that replaces it is up, and stays up if Discord refuses that forecast. A deletion Discord refuses holds nothing back and is tried again until it goes through or a league admin discards it. Twenty-four hours after a race starts, the bot deletes whichever of that round's forecasts still stands — the final one, unless it was never posted — so the channel holds the forecast that matters and nothing else. A mystery round's notice is taken down then too, and so are an invalidation notice and a called-off round's note still up. Completing the season, or cancelling the division or the season, takes the forecasts and notices down at once, without waiting.

---

## What you cannot change

Worth knowing so you do not go looking for the setting.

| What | Why not |
|---|---|
| How likely rain is at each circuit | Set per circuit and packaged with the bot — see [How rain is drawn for each circuit](#how-rain-is-drawn-for-each-circuit) below. `/track list` shows the circuits the bot knows |
| The weather words themselves | Sunny, Mixed and Rain for a session; Clear, Light Cloud, Overcast, Wet and Very Wet for a slot |
| How many slots a session gets | Drawn by the bot, up to a most fixed by the kind of session — see the table in step 4 |
| The wording and symbols of the posts | Fixed. The symbols become pictures you can replace once the image module is on |
| When the forecast is tidied away | Always 24 hours after the race starts, or at once as the season is completed, or as soon as the bot starts again if it was switched off then. Whichever of the round's Phase 1, 2 and 3 forecasts, its mystery round notice or its invalidation notice, still stands is deleted, each deletion a job on the change queue |
| Re-rolling a round's weather | There is no command for it. Amending the round is what clears the old forecast and draws a new one |

The bot keeps a full record of every draw in the log channel, so a forecast that looks surprising can always be checked rather than argued about.

### How rain is drawn for each circuit

Every circuit comes with two figures: an **average** chance of rain, and a **spread**, which is how far from that average a round may land. Phase 1 draws the round's chance of rain from the two, afresh for every round, so two divisions racing the same circuit get a figure each.

| Circuit | Average | Spread | Nine draws in ten fall between |
|---|---|---|---|
| Bahrain International Circuit | 5% | 2% | 2% and 9% |
| Silverstone Circuit | 30% | 5% | 22% and 38% |
| Circuit de Spa-Francorchamps | 30% | 8% | 18% and 44% |

A small spread keeps a circuit close to its average: Bahrain is reliably dry. A larger one makes it harder to call: Spa and Silverstone are equally wet on average, but Spa swings further either way. The figures are the same for every league.

---

## Checklist before a season

Worth running through before the season is approved.

- [ ] `/module enable weather` has been run
- [ ] Every division has a forecast channel, including any you created by copying another
- [ ] Every division has the role you want pinged
- [ ] The log channel is one you can read, since every calculation goes there
- [ ] The three timings are what you want, and `/weather config view` shows them
- [ ] The first round is far enough away to honour all three — the review withholds the Approve button if not
- [ ] Every non-mystery round has a track
- [ ] Rounds you meant to be mystery rounds are set as mystery, and the rest are not
- [ ] If you want pictures: the image module is on, weather is toggled on, and all six weather drawing files pass
- [ ] You have watched at least one full round go by with `/test-mode advance`

---

## If something looks wrong

| What you see | Usually means |
|---|---|
| No forecast at all for a division | No forecast channel set for it, or the module is off |
| No forecast for one round only | It is a mystery round — that is intended. Otherwise the round has no track, and the log channel says Phase 1 was blocked for it: set one with `/round amend` |
| A season that will not approve | A division is missing its forecast channel, or a round is already inside one of the three deadlines. The division's own calendar in the review names the latest such round, and the button is withheld |
| A driver asks when the next forecast is due | The posts do not say, by design — they promise only that an accurate one follows later. `/weather config view` gives you your own deadlines |
| `/weather config` refused | Either the season's placements are confirmed, or the value would put the phases out of order. The reply says which |
| Two invalidation notices for one round | It was amended again before a new forecast was out: the new notice is posted first and the old one deleted after. Where both stay, that deletion is still being tried, or it was discarded |
| Text where you expected a picture | The forecast worked and the drawing did not. The log channel names the round ("round 3 in **Pro**"), the phase and the reason — most often a drawing file or the converter. With pictures switched off, text is what was due and nothing is recorded |
| A forecast that seems too wet for the stated chance of rain | Normal. The chance of rain shifts the odds; it does not decide the outcome |
| Nothing in the log channel either | The module is off, or the season is not approved yet — nothing is scheduled until it is |

---

## Commands

Every command is run in the bot's usual command channel, with the module on.

| Command | Options | Who | What it does |
|---|---|---|---|
| `/weather channel` | `name`, `channel` | League manager | Sets the channel a division's forecasts are posted in. `name` is the division's |
| `/weather config phase-1-deadline` | `days` | League manager | Sets how many days before a round the chance of rain is posted. Can be changed only until the season's placements are confirmed |
| `/weather config phase-2-deadline` | `days` | League manager | Sets how many days before a round the session outlook is posted. Can be changed only until the season's placements are confirmed |
| `/weather config phase-3-deadline` | `hours` | League manager | Sets how many hours before a round the final forecast is posted. Can be changed only until the season's placements are confirmed |
| `/weather config view` | — | League manager | Shows the three timings, to you alone |

`/module enable weather` and `/module disable weather`, which switch the module on and off, are a league admin's: see [Step 1](#step-1--switch-it-on).
