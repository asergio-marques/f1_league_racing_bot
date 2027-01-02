# Weather module
- [WTH-MOD-001] The weather module forecasts the weather of each round of a season: it draws the weather by chance, from the climate of the round's circuit, in three phases ahead of the race, and posts each phase in the forecast channel of the round's division.
- [WTH-MOD-002] Seasons, divisions, rounds, their formats and sessions, the change queue, the log channel and test mode are specified in [the core specification](core_specification.md), and the pictures a forecast may be posted as in [the image module specification](image_module_specification.md). This document cites them and does not restate them.

## Switching the module on and off

### Switching on
- [WTH-MOD-010] Switching the module on shall check the forecast channel it kept for each division of the season [COR-MOD-013]:
  - [WTH-MOD-013] one the bot cannot use as [WTH-SET-010] requires shall keep the module off, the reply naming what the bot lacks there.

### Switching off
- [WTH-MOD-014] Switching the module off shall cancel every phase, notice and clean-up of its own still to come. The scheduled work of every other module, and each round's own start, shall stand.
- [WTH-MOD-016] Switching the module off shall keep the draws already made, each division's forecast channel and the three deadlines.
- [WTH-MOD-017] Switching the module off while a season is live shall withdraw every forecast, mystery round's notice and invalidation notice then standing in it, those of rounds already raced included. The withdrawal is final for the season, since the module cannot be switched on again before it ends.
  - [WTH-MOD-018] Each division with any of them standing shall first be told, once, in its forecast channel, that the weather module has been switched off, that the forecasts posted there are no longer valid and that no further forecasts will be posted this season.
  - [WTH-MOD-019] That note shall be posted silently, notifying nobody.
  - [WTH-MOD-020] It shall be posted even where only an invalidation notice stands. A division with nothing standing shall get none.
  - [WTH-MOD-021] Each forecast and notice shall then be deleted, as set out under Superseding and clean-up.
  - [WTH-MOD-022] A division whose forecast channel is no longer set shall have its forecasts and notices deleted with no note, the log channel naming the division and the command that sets the channel.
  - [WTH-MOD-023] A note Discord refuses, or whose channel is set but no longer on the server, shall hold back the later posts of its division [COR-QUE-023, COR-QUE-030], and not the change queue. The deletions shall follow once it is posted, or once a league admin discards it. One so discarded shall be named in the log channel.
  - [WTH-MOD-024] The reply to the command shall say that the forecasts still posted will be replaced by the note, where any stands.

## What the module needs of a season
- [WTH-MOD-026] While the module is on, confirming a season's placements shall be refused where a division has no forecast channel set, each such division being named.
- [WTH-MOD-027] It shall be refused too where a division's forecast channel is no longer on the server, or is one the bot cannot use as [WTH-SET-010] requires, naming the division and what the bot lacks there.
- [WTH-MOD-028] The first confirmation of a season's placements shall be refused too where a round's Phase 1, Phase 2 or Phase 3 deadline has already passed, nothing being confirmed.
  - [WTH-MOD-030] A cancelled round shall not be considered.
  - [WTH-MOD-031] What the refusal names is core's [COR-CNF-020], the moment of a round's deadline that passed being named by its phase.
  - [WTH-MOD-032] The deadlines shall be judged together with those of the other modules, one refusal answering for all of them [COR-CNF-020].
  - [WTH-MOD-033] The league's remedy is to move the round or to shorten the deadline. The bot shall do neither for it.
- [WTH-MOD-034] The placements review shall report each of these faults, and shall withhold the button that confirms the placements while any stands.
- [WTH-MOD-035] The review and the confirmation shall judge the deadlines by the same rule, and the confirmation shall judge them afresh.

## What the reviews show
- [WTH-MOD-037] While the module is on, the configuration review, and the placements review made before the season's first confirmation, shall each show the three deadlines.
- [WTH-MOD-038] While the module is on, that placements review shall show each division's forecast channel beside its other channels, or that it has none. While it is off it shall show neither [COR-REV-022].
- [WTH-MOD-039] The review of placements made again mid-season shall show none of these, and shall judge no deadline.
- [WTH-MOD-040] A deadline or a division's forecast channel changed after a review was made shall count as a change to the season, so that the review can no longer be confirmed [COR-REV-068].

## Concepts
- [WTH-CON-001] Phase - One of the three forecasts of a round. Each is given at its own horizon, and each replaces the one before it.
- [WTH-CON-002] Horizon - The interval before a round's scheduled start at which a phase is given. The commands and the reviews call it the phase's deadline.
- [WTH-CON-003] Rain probability (`Rpc`) - The likelihood of rain at a round, from 0 to 1, drawn once in Phase 1 and used by Phases 2 and 3.
- [WTH-CON-004] Slot type - The character of a session's weather as a whole: rain, mixed or sunny.
- [WTH-CON-005] Weather slot - A stretch of a session with one weather of its own.
- [WTH-CON-006] Draw - What a phase determines by chance for a round, together with the record of its calculation. It is made whether or not its forecast is then posted.
- [WTH-CON-007] Forecast - The post that tells a division what a phase drew, as text or as a picture.
- [WTH-CON-008] Standing - Of a draw, not withdrawn by an amendment. Of a post, still in the channel and on the bot's record.
- [WTH-CON-009] Mystery round's notice - The post a mystery round receives in place of its forecasts. It is no forecast.
- [WTH-CON-010] Invalidation notice - The post that tells a division that a round's forecasts were withdrawn because the round was amended. It is no forecast.
- [WTH-CON-011] Cancellation note - The post that tells a division that no forecast, or no further forecast, is coming because a round, a division or a season was cancelled.
- [WTH-CON-013] Withdrawn

## Configuring the module

### The forecast channel
- [WTH-SET-001] "weather channel", a league manager's command, shall set the channel in which a division's forecasts are posted, taking the division's name and the channel.
- [WTH-SET-002] The division shall be one of the season being built or raced, a season Pending completion included. Its name shall be matched whatever its capitals.
- [WTH-SET-003] The command shall be refused, in this order:
  - [WTH-SET-004] where the module is off;
  - [WTH-SET-005] where no season is live;
  - [WTH-SET-006] where the season has no division of that name;
  - [WTH-SET-007] where the channel already has another use [COR-CHN-005], or is already that division's forecast channel, the reply then saying that nothing was changed; and
  - [WTH-SET-008] where the bot cannot use the channel as [WTH-SET-010] requires.
- [WTH-SET-009] The command shall be carried out even while the change queue is stopped, so that a channel can be put right for a forecast waiting on it.
- [WTH-SET-010] The bot shall need View Channel and Send Messages in a forecast channel, and Attach Files too where a forecast could be posted there as a picture.
- [WTH-SET-011] A division made by duplicating another shall not take over its forecast channel.
- [WTH-SET-012] Changing a division's forecast channel shall move every post of the module standing in the old one: each shall be posted in the new channel as it stood, notifying nobody, and then deleted from the old one. Those that follow are posted in the new channel.
  - [WTH-SET-027] Where somebody has deleted a message of a forecast posted in several, what is left of it shall be moved, in its order, and the deleted part shall not be brought back.
  - [WTH-SET-028] A post whose channel was deleted from the server shall not be brought back.

### The phase deadlines
- [WTH-SET-013] "weather config phase-1-deadline", a league manager's command, shall set how many days before a round Phase 1 is given. It shall be 5 until the league changes it.
- [WTH-SET-014] "weather config phase-2-deadline", a league manager's command, shall set how many days before a round Phase 2 is given. It shall be 2 until the league changes it.
- [WTH-SET-015] "weather config phase-3-deadline", a league manager's command, shall set how many hours before a round Phase 3 is given. It shall be 2 until the league changes it.
- [WTH-SET-016] Each of the three commands shall take a whole number, and shall be refused, in this order:
  - [WTH-SET-017] while the module is off;
  - [WTH-SET-018] once the season's placements have been confirmed, until that season ends;
  - [WTH-SET-019] for a value below 1; and
  - [WTH-SET-020] for a value that would not leave Phase 1 before Phase 2 and Phase 2 before Phase 3, the deadlines set at that moment being held to `Phase 1 days × 24 > Phase 2 days × 24 > Phase 3 hours`. The refusal shall give both values at fault in hours.
- [WTH-SET-021] A command carried out shall reply with all three deadlines as they then stand.
- [WTH-SET-022] A command given the value its deadline already holds shall change nothing, and shall say so. Every refusal above comes before it.
- [WTH-SET-023] The deadlines in force for a season are those stored when its placements were first confirmed.

### Reading the deadlines back
- [WTH-SET-024] "weather config view", a league manager's command, shall show the three deadlines stored.
  - [WTH-SET-025] It shall be refused while the module is off.
  - [WTH-SET-026] It shall answer whatever the state of the season, and while there is none. While a season's placements are confirmed, the deadlines it shows are those in force for that season.

## Drawing the weather

### When a phase is drawn
- [WTH-DRW-001] Each phase of a round shall be given by the bot itself, at the phase's horizon. No command shall produce a forecast on demand, save test mode's, as set out under Test mode.
- [WTH-DRW-002] Each round's weather shall be drawn for that round alone. Two divisions racing the same circuit each have a draw of their own.
- [WTH-DRW-003] Nothing shall be drawn before the season's placements are first confirmed.
- [WTH-DRW-004] Each phase shall be drawn at most once for a round. One already drawn shall be passed over, unless an amendment has withdrawn it.
- [WTH-DRW-005] Nothing shall be drawn, recorded or posted as a forecast for a cancelled round or for a round of a cancelled division, however the phase came to be due. A round called off may still be owed its cancellation note, as set out under Cancellations.
- [WTH-DRW-006] Nothing shall be drawn once the round's scheduled start has passed. A phase not drawn by then shall be dropped. A draw shall not wait for a post that is stuck.
- [WTH-DRW-007] Nothing shall be drawn while the module is off.
- [WTH-DRW-008] A phase falling due before the phase it depends on has been drawn shall have that one drawn first, Phase 2 depending on Phase 1 and Phase 3 on Phase 2.
  - [WTH-DRW-009] Each phase so drawn shall be recorded and logged in its turn, as at its own horizon. Where several forecasts of a round are due at once, only the latest shall be posted.
  - [WTH-DRW-033] Where the draw of the later of them fails on a fault of the bot's own, the earlier forecast shall wait until that draw is made or discarded.

### The circuit
- [WTH-DRW-010] Each circuit the bot carries has a mean rain probability (`μ`) and a dispersion (`σ`), packaged with the bot and the same for every league.
- [WTH-DRW-011] No command shall change either.
- [WTH-DRW-012] "track list" lists the circuits [COR-TRK-005].

### Phase 1, the chance of rain
- [WTH-DRW-013] Phase 1 shall draw `Rpc` for the round from a Beta distribution set by the `μ` and `σ` of the round's circuit.
- [WTH-DRW-014] The distribution's parameters shall be `ν = μ(1 − μ)/σ² − 1`, `α = μν` and `β = (1 − μ)ν`.
- [WTH-DRW-015] The value drawn shall be held between 0 and 1 and rounded to two decimal places.
- [WTH-DRW-016] Phase 1 shall be blocked, drawing nothing, where the round's circuit cannot be found, or where its `σ` does not satisfy `0 < σ < √(μ(1 − μ))`. The reason shall be written to the log channel.
  - [WTH-DRW-017] While Phase 1 is blocked, Phases 2 and 3 shall not be drawn either. Each, as it falls due, shall try Phase 1 again.
- [WTH-DRW-018] `Rpc` shall be kept, for Phases 2 and 3.

### Phase 2, the type of each session
- [WTH-DRW-019] Phase 2 shall draw one slot type for each session of the round, from a pool of 1000 entries, each being rain, mixed or sunny.
- [WTH-DRW-020] The pool shall hold:
  - [WTH-DRW-021] for rain, `Ir = 1000 × Rpc × (1 + Rpc)² / 5` entries, rounded down;
  - [WTH-DRW-022] for mixed, `Im = 1000 × Rpc − Ir` entries, and no fewer than 0; and
  - [WTH-DRW-023] for sunny, `Is = 1000 − Im − Ir` entries.
- [WTH-DRW-024] Where these come to fewer than 1000, mixed entries shall make up the rest.
- [WTH-DRW-025] Each session's slot type shall be kept, for Phase 3.

### Phase 3, the weather of each session
- [WTH-DRW-026] Phase 3 shall draw, for each session of the round, how many weather slots the session has, and the weather of each slot.
- [WTH-DRW-027] The weather of a slot shall be one of Clear, Light Cloud, Overcast, Wet and Very Wet.
- [WTH-DRW-028] The number of slots shall be drawn evenly between 1 and the most the session allows. A mixed session shall have at least 2, unless it allows fewer.
- [WTH-DRW-029] The most each session allows shall be:

| Round format | Session | Most slots |
|---|---|---|
| Normal | Qualifying | 2 |
| Normal | Race | 3 |
| Sprint | Sprint Qualifying | 2 |
| Sprint | Sprint Race | 1 |
| Sprint | Feature Qualifying | 2 |
| Sprint | Feature Race | 3 |
| Endurance | Qualifying | 3 |
| Endurance | Race | 4 |

- [WTH-DRW-030] The weather of each slot shall be drawn on its own, with the chances weighted as follows, `P` being the round's `Rpc` and a weight below 0 counting as 0:

| Weather | Sunny session | Mixed session | Rain session |
|---|---|---|---|
| Clear | `60 − 60P^0.8` | `20 − 20P^0.4` | `0` |
| Light Cloud | `25 + 25P^2` | `40 + 20P − 70P^1.2` | `0` |
| Overcast | `15 + 80P^4` | `40 + 30P − 70P^1.7` | `0` |
| Wet | `0` | `80P − 40P^2` | `100 − 40P^2 − 13P^4` |
| Very Wet | `0` | `10P^1.5 + 35P^3` | `5P^2 + 40P^0.8` |

- [WTH-DRW-031] A mixed session may come out wholly wet, or wholly dry.
- [WTH-DRW-032] A session with no slot type kept from Phase 2 shall be treated as sunny.

## Posting a forecast

### Where and to whom
- [WTH-PST-001] The module shall post in the forecast channel of the round's division and, for its records, in the log channel, and nowhere else. The calculation behind a phase shall be shown in the log channel alone.
- [WTH-PST-002] Every forecast shall begin with a mention of the division's role, and shall notify it, posted as text and as a picture alike, save one posted again as [WTH-AMD-012] has it, one moved to another channel [WTH-SET-012] and one a re-arming brings back [WTH-PST-028].
  - [WTH-PST-003] It shall notify nobody else.
- [WTH-PST-004] A forecast too long for one message shall be posted in several, all of them counting as the one forecast.
- [WTH-PST-031] A forecast, a mystery round's notice and the note of a round shall be edited where they stand, notifying nobody, where the round's number or the division's role that they show changes.

### What a forecast says
- [WTH-PST-005] Each forecast, as text and as a picture alike, shall be titled by what its phase describes: "Initial chance of rain" for Phase 1, "Initial session forecast" for Phase 2 and "Final session forecast" for Phase 3.
- [WTH-PST-006] No forecast shall name its own horizon, another phase's, or the number of its phase.
- [WTH-PST-007] The Phase 1 forecast, posted as text, shall give the circuit and the chance of rain, and say that a more detailed forecast will follow later.
  - [WTH-PST-008] The chance of rain shall be a percentage, rounded to the nearest whole number, a half rounding up.
- [WTH-PST-009] The Phase 2 forecast, posted as text, shall give the circuit and, for each session of the round in order, its slot type, and say that an accurate forecast will follow later.
- [WTH-PST-010] The Phase 3 forecast, posted as text, shall give the circuit and, for each session of the round in order, the sequence of its weather. It shall speak of no forecast to follow.
  - [WTH-PST-011] A session of one slot shall show that slot's weather.
  - [WTH-PST-012] A session whose slots all have the same weather shall show that weather once.
  - [WTH-PST-013] Any other session shall show the weather of each slot in order, separated by arrows, each emphasised.
- [WTH-PST-014] Neither the Phase 1 nor the Phase 2 forecast shall say when the next one follows.
- [WTH-PST-015] A session shall be named "Qualifying" or "Race", and in a sprint round "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race". Whether it is short, long or full shall not be said.
- [WTH-PST-016] A slot type shall read "Rain", "Mixed" or "Sunny", each with an icon of its own in the text.

### As a picture
- [WTH-PST-017] Where the image module is on and its weather output switched on, each forecast shall be posted as a picture in place of its text, on a message carrying the mention of the division's role and nothing else.
- [WTH-PST-018] A mystery round's notice shall be posted as a picture on the same terms, on a message carrying nothing else.
- [WTH-PST-019] The pictures of Phases 2 and 3 shall also carry the chance of rain, where their template has a place for it. What else a picture shows is set out in the image module specification's "Weather image generation".
- [WTH-PST-020] The picture shall be made only once the draw has been recorded and logged, so that it can hold nothing up.
- [WTH-PST-021] Where a picture was due and could not be made, for any reason, the forecast or the mystery round's notice shall be posted as text just as it would have been, and the reason written to the log channel alone.
  - [WTH-PST-022] That line shall name the round by its number and division, and the phase. Where the round cannot be read it shall name the phase alone. A mystery round's notice shall be named as the mystery round notice, never as a phase.
  - [WTH-PST-023] Where the league has switched pictures off, none was due, and nothing shall be recorded.
- [WTH-PST-024] Six templates shall serve the module: one for Phase 1, one for the mystery round's notice, and for each of Phases 2 and 3 one for sprint rounds and one for every other. The phase and the round's format alone shall choose between them.

### When a post fails
- [WTH-PST-025] A forecast, or a mystery round's notice, that Discord refuses, or whose forecast channel is not set or no longer on the server, shall hold back the later posts of its division [COR-QUE-023], and not the change queue, until it goes up, is discarded or is no longer needed [COR-QUE-030]. Its notice shall say in plain words which of these it was.
  - [WTH-PST-026] Where the channel is not set, it shall name the command that sets it.
- [WTH-PST-027] Where the picture of a forecast, or of a mystery round's notice, cannot be drawn, or Discord refuses it for the picture's own sake or because the bot may not attach files, its text shall be posted in the same try. A later try may be a picture again.
- [WTH-PST-028] A forecast a league admin discards shall not be posted, then or later, save as [WTH-AMD-012] has it, where the phase is withdrawn and falls due again, or where the round or the season is armed again [WTH-AMD-024]. Its draw stands, recorded and logged.
- [WTH-PST-029] A forecast, or a mystery round's notice, whose turn comes after the round's scheduled start shall be dropped, its draw standing where one was made.
- [WTH-PST-030] A draw a league admin discards shall be made when a later phase of the round falls due, when the round is amended or armed again, or when the bot next starts, whichever comes first, while the race is still ahead.

## Superseding and clean-up

### One forecast at a time
- [WTH-STD-001] A division shall hold only one forecast for a round at any time. Each forecast, once posted, shall supersede whichever earlier forecast of the round still stands.
- [WTH-STD-002] The superseded forecast shall be deleted only once the new one is posted, so that a forecast that cannot be posted leaves the earlier one standing.
- [WTH-STD-003] An invalidation notice shall be deleted once the round's next phase, or its mystery round's notice, is posted. A forecast posted again as [WTH-AMD-012] has it does not count, and a forecast that Discord refuses, or that a league admin discards, shall leave the notice up.
  - [WTH-STD-004] Until then it shall come down only a day after the round, when a newer notice replaces it, or with a cancellation, the module switched off, its season completed or test mode ended.

### A day after the round
- [WTH-STD-005] 24 hours after a round's scheduled start, whatever still stands of its forecasts, its mystery round's notice and its invalidation notice shall be deleted.
- [WTH-STD-006] This holds too for a round that ended cancelled because every session of it was entered as not held, unless its division or its season is cancelled, or its season completed, first.
- [WTH-STD-007] It shall not be done for a round called off, nor for a round of a cancelled division, whose posts come down as set out under Cancellations.
- [WTH-STD-008] Completing a season shall delete at once whatever still stands of its rounds' forecasts, mystery rounds' notices and invalidation notices, without waiting out their 24 hours.
- [WTH-STD-009] A mystery round's notice so deleted is not owed again.

### How a post is deleted
- [WTH-STD-010] Each deletion shall be a job of its own, among the posts of its division.
- [WTH-STD-011] A post shall be deleted from the channel it was posted in, even where the division's forecast channel has since been changed, and a forecast posted in several messages shall be deleted whole.
- [WTH-STD-012] A deletion Discord refuses shall be tried again, the post and its record standing meanwhile. It shall hold back nothing else.
- [WTH-STD-013] A message already gone from Discord shall count as deleted.
- [WTH-STD-014] A post whose deletion a league admin discards shall be named, with its link, to be deleted by hand.
  - [WTH-STD-015] Where it is a forecast in several messages, each message left standing shall be named.
- [WTH-STD-017] Every message about a deletion shall name the phase deleted. A mystery round's notice shall be named as the mystery round notice, and an invalidation notice as the invalidation notice, never as a phase.

## Mystery rounds
- [WTH-MYS-001] No weather shall be drawn for a mystery round: there is no Phase 1, 2 or 3, no chance of rain is calculated, and no calculation is written to the log channel.
- [WTH-MYS-002] At the Phase 1 horizon the bot shall post, in the division's forecast channel, a fixed notice that the conditions are unknown to all and that the weather will be determined by the game at race time.
  - [WTH-MYS-003] It shall mention no role and notify nobody.
  - [WTH-MYS-004] It shall carry no phase's title.
  - [WTH-MYS-005] Nothing shall be posted at the horizons of Phases 2 and 3.
- [WTH-MYS-006] Whether a round is a mystery round shall be judged as each phase falls due, by the round's format as it then stands.
- [WTH-MYS-007] Where an amendment or a re-arming finds the Phase 1 horizon of a mystery round passed and its notice not yet posted, the notice shall be posted at once, while the race is ahead and the module is on. This holds for a round the amendment made a mystery round too.
- [WTH-MYS-008] A notice already posted shall not be posted again while the round stays a mystery round.
- [WTH-MYS-009] A notice Discord refused and a league admin discarded shall not be posted by an amendment or a restart. A re-arming shall post it, while the race is still ahead.
- [WTH-MYS-011] A mystery round may be amended to another format, with a circuit given in the same amendment, whether or not its notice has been posted. The weather of a mystery round is never revealed by amending it.
  - [WTH-MYS-012] Its notice shall then be deleted, whether the module is on or off.
  - [WTH-MYS-013] Its phases shall then be given as any other round's are: each whose horizon has passed at once, while the race is ahead, Phase 1 first, only the latest being posted [WTH-DRW-009], and the rest at their horizons.
  - [WTH-MYS-014] No invalidation notice shall be posted for it, no forecast having been withdrawn, unless one of an earlier amendment still stands, as [WTH-AMD-032] has it.
  - [WTH-MYS-015] Where the notice was so deleted and the round is later amended back to a mystery round, it is owed its notice again.

## A round amended

### What may be amended
- [WTH-AMD-001] A round's circuit shall not be amended while a Phase 1 draw of it will still stand after the amendment, nor its format while a Phase 2 draw will.
  - [WTH-AMD-002] Making a round a mystery round clears its circuit, and is refused on the same terms as any change of circuit.
  - [WTH-AMD-003] The league's remedy is to move the round in the same amendment, far enough that the draw is withdrawn.
- [WTH-AMD-004] A forecast counts as drawn, for what an amendment refuses or withdraws, where its draw stands, whether or not it was posted. A mystery round's notice counts for none.

### What an amendment withdraws
- [WTH-AMD-005] Each phase of an amended round shall be judged by one question: would it have been given already, had the round always stood at its new moment?
  - [WTH-AMD-006] Where it would, its draw and its forecast shall stand.
  - [WTH-AMD-007] Where it would not, its draw shall be withdrawn, the phase counting as not yet given, its forecast shall be deleted, and the phase shall be given at its new horizon.
- [WTH-AMD-008] A phase that would have been given already, and was not, shall be given at once, while the race is ahead [WTH-DRW-009].
- [WTH-AMD-009] The phases of an amended round shall be given at the league's own deadlines, not at the packaged ones.
- [WTH-AMD-010] The forecast a division holds for the round shall be the latest whose draw stands. Where none stands, the division shall hold none until the next is given. Where a league admin discarded that forecast's post, the division shall go on holding the earlier one until an amendment withdraws a later forecast, or that phase falls due again.
- [WTH-AMD-011] Withdrawing a draw and deleting its forecast shall be done whether the module is on or off. Giving a phase, posting a forecast again and posting a notice shall be done only while it is on.
- [WTH-AMD-012] Where an amendment withdraws a forecast and that latest one is not up, having been superseded or its post discarded, it shall be posted with the figures it had. It shall show the mention of the division's role, as every forecast does, and notify nobody.
  - [WTH-AMD-013] It shall leave an invalidation notice standing beside it, for the next phase given to take down.
- [WTH-AMD-014] A withdrawn phase shall be drawn afresh only where something it was drawn from has changed. Otherwise its earlier draw shall stand again when the phase is next due, and its forecast shall be posted with the figures it had, as any forecast is.
  - [WTH-AMD-015] An amendment of the date alone shall cause no phase to be drawn afresh. One that an earlier amendment left to be drawn afresh still shall be.
  - [WTH-AMD-016] Where the format changes, a withdrawn Phase 1 shall keep its draw, and withdrawn Phases 2 and 3 shall be drawn afresh.
  - [WTH-AMD-017] Where the circuit changes, every withdrawn phase shall be drawn afresh.

### How an amendment is carried out
- [WTH-AMD-018] The confirmation "round amend" asks for shall name each forecast the amendment withdraws, and say that each will be given again only while the module is on, and never where the amendment makes the round a mystery round. Where forecasts were drawn and none is withdrawn, it shall say that they stand. Where none was drawn, it shall say nothing of forecasts.
  - [WTH-AMD-019] Where they will be given again, it shall say which of them will be drawn afresh and which will keep their figures.
- [WTH-AMD-020] Which forecasts are withdrawn shall be judged as the amendment is saved.
- [WTH-AMD-021] Which phases are given at once shall be judged as the amendment is saved. A phase whose horizon passed while the amendment waited its turn is therefore given at once.
- [WTH-AMD-022] The deletions and the posts that follow an amendment shall be work of the division's own: a post Discord refuses holds back the later posts of that division [WTH-PST-025], and a deletion it refuses holds back nothing [WTH-STD-012].
- [WTH-AMD-024] "round rearm" and "season rearm" shall bring a round's phases, its notices and its clean-up up to date by these same rules: a phase whose horizon has passed and that was never given is given at once, nothing already given is given twice, and a post a league admin discarded is brought back. A re-arming withdraws nothing.

### The invalidation notice
- [WTH-AMD-025] Where an amendment withdraws any forecast, the bot shall post in the division's forecast channel a notice that the forecasts posted for the round no longer stand.
  - [WTH-AMD-026] It shall name the round by the number it bears after the amendment, and its circuit. It shall be edited, notifying nobody, where that number or the division's role changes later.
  - [WTH-AMD-027] It shall list what the amendment changed of the circuit, the date and the format, each old and new, and nothing else. An empty value shall read "not set". A circuit cleared by making the round a mystery round shall not be listed.
  - [WTH-AMD-028] It shall say that an updated forecast will be posted automatically. For a round made a mystery round it shall say instead that none will be, and one first posted once the race has started shall say neither. What a notice said of this as it was posted shall stay.
  - [WTH-AMD-029] It shall begin with a mention of the division's role and notify that role alone. Where the division has no role set it shall mention and notify nobody.
  - [WTH-AMD-030] It shall be text, whatever the league's picture settings.
- [WTH-AMD-031] Where no forecast has been withdrawn, no notice shall be posted, save as the next rule has it.
- [WTH-AMD-032] Where a round is amended again while its invalidation notice stands, whether or not a forecast of the round stands beside it, a new notice shall be posted if the amendment changes the circuit, the date or the format. It shall give the latest change and mention the role again.
  - [WTH-AMD-033] The earlier notice shall be deleted only once the new one is posted.
  - [WTH-AMD-034] A mystery round that stays one, and whose own notice is posted, shall get no new notice, and the earlier one shall stay.
- [WTH-AMD-035] A mystery round moved, and staying one, shall keep its own notice: nothing is deleted and nothing posted again. The notice may still be edited [WTH-PST-031].
- [WTH-AMD-036] An invalidation notice Discord refuses shall hold back the later posts of its division [WTH-PST-025]. One a league admin discards shall be named in the log channel, and not posted later, save where the round or the season is armed again [WTH-AMD-024].
  - [WTH-AMD-037] A notice so brought back shall give the round's latest change of circuit, date or format. A later amendment that changes none of these leaves it as it was.

## Cancellations

### The cancellation note
- [WTH-CAN-001] Where a round, a division or a season is cancelled, the bot shall post, in the forecast channel of each division told, a note that no forecast will be posted for that round, or that no further forecasts will be posted for that division or that season.
  - [WTH-CAN-002] It shall be posted silently, mentioning nobody and notifying nobody.
  - [WTH-CAN-003] It shall be posted only while the module is on.
- [WTH-CAN-004] A note Discord refuses, or whose channel is set but no longer on the server, shall hold back the later posts of its division until it is retried or discarded, and not the change queue.
- [WTH-CAN-019] No note of a round shall be posted from 24 hours after the round's scheduled start.

### A round called off
- [WTH-CAN-005] No phase of the round still to come shall be given. The moment of its first forecast, Phase 1 or a mystery round's notice, shall bring the note, as set out below.
- [WTH-CAN-006] Where nothing of the round stands in the forecast channel, the note shall be posted at the moment the first forecast would have been, while the race is still ahead.
  - [WTH-CAN-007] Where that moment has already passed, the note shall be posted at once, while the race is still ahead.
- [WTH-CAN-008] Where a forecast, a mystery round's notice or an invalidation notice of the round stands, the note shall be posted at once, save as [WTH-CAN-019] has it, and each then deleted. The first forecast's moment shall then bring nothing.
- [WTH-CAN-009] A note due while the bot was stopped shall be posted late only while the race is still ahead.
- [WTH-CAN-010] A note still owed once the season has been completed, or its division cancelled, shall not be posted.
- [WTH-CAN-011] The note of a round whose forecast channel is not set shall wait for it: while the race is still ahead, or, where the note replaces a post still standing or the round was not held, until 24 hours after the round's scheduled start. The note of a cancelled division or season that finds no forecast channel set shall not be posted. Either, and a note a league admin discards, shall be named in the log channel, with the command that sets the channel where none is set. One posted with the cancellation shall be named in the command's reply as well.
- [WTH-CAN-012] The note of a round called off, or of one that ended cancelled because every session of it was entered as not held, shall be deleted 24 hours after the round's scheduled start, as its forecast would have been, or as its season is completed if that is sooner, unless its division or season is cancelled first [WTH-CAN-018]. The note of a cancelled division or season shall stay.
  - [WTH-CAN-013] Where the module or test mode is switched off, or a season ends under test mode, before then, it shall be deleted at once, with the forecasts. A division with no more than such a note standing shall not be told that the module has been switched off.

### A round not held
- [WTH-CAN-014] A round that ends cancelled because every session of it was entered as not held shall have its note posted as it ends, save as [WTH-CAN-019] has it. Its forecasts shall stay until 24 hours after its scheduled start, as [WTH-STD-006] has it.

### A division or a season cancelled
- [WTH-CAN-015] Every forecast, mystery round's notice and invalidation notice standing in a division told shall be deleted, after the note. The note shall be posted whether or not any stands.
  - [WTH-CAN-016] This holds for a round already raced, and for one that ended cancelled because every session of it was entered as not held, without waiting out their 24 hours.
- [WTH-CAN-017] A post whose deletion a league admin discards shall be named, to be deleted by hand, a mystery round's notice and an invalidation notice as such.
- [WTH-CAN-018] The note still standing of a round of that division or season called off or not held earlier shall be deleted at once, with the forecasts, without waiting out its 24 hours.

## What is recorded

### The calculation of a phase
- [WTH-LOG-001] Each phase shall be drawn, recorded and written to the log channel in one step, before its forecast is posted.
- [WTH-LOG-002] The line of a calculation, and that of a blocked Phase 1, shall name the round by its number and division, as in "round 3 in **Pro**", and never by a database id.
- [WTH-LOG-003] The calculation written to the log channel shall give the circuit, the chance of rain, and:
  - [WTH-LOG-004] for Phase 1, the distribution, its `μ`, `σ`, `α` and `β`, and the value drawn before it was rounded;
  - [WTH-LOG-005] for Phase 2, how many rain, mixed and sunny entries the pool held, and the slot type of each session;
  - [WTH-LOG-006] for Phase 3, the slot type of each session, its number of slots, and the weather of each in order.
- [WTH-LOG-007] Where a session has two or more slots, all of the same weather, the calculation shall give that weather and every slot drawn, as in "Clear (draws: Clear, Clear)", so that the log shows what the forecast shortens. A session of one slot shall give that slot's weather alone.
- [WTH-LOG-008] It shall carry no database id, whether of the round or of a session.
- [WTH-LOG-009] It shall name each session as its forecast does, as [WTH-PST-015] has it, and never by a code of the bot's own.
- [WTH-LOG-010] Where an earlier draw stands again after an amendment, the log channel shall say that the calculation was kept, and none shall be written afresh.
- [WTH-LOG-011] The log channel's line of an amendment shall name each forecast it withdrew. Where a phase is then drawn afresh, its calculation shall say that it replaces an earlier one because the round was amended.
- [WTH-LOG-012] A withdrawn draw shall be kept, marked as invalidated, and not erased.

### What the commands record
- [WTH-LOG-013] "weather channel" shall be written to the log channel, whatever its outcome [COR-LOG-004].
- [WTH-LOG-014] So shall each of the three deadline commands, one carried out giving all three deadlines, and one that changed nothing saying so.
- [WTH-LOG-015] "weather config view" shall not be written to the log channel.
- [WTH-LOG-016] A deadline changed, a forecast channel changed, and the module switched on or off shall each be recorded as an audit entry, a deadline and a channel from the old value to the new.
- [WTH-LOG-017] A withdrawal made by switching the module off shall be written to the log channel as the outcome "Forecasts withdrawn" of that command, where anything stood.

### The status of a season
- [WTH-LOG-018] "season status" shall show, for each round not called off, under the heading "Forecasts", each phase, or a mystery round's notice, and the clean-up a day after the round. Which step is passed over, and how each is marked, is the core specification's to say [COR-ONG-009, COR-ONG-014]. While the module is off it shall show none of them.

## When the bot restarts, moves or is reset
- [WTH-RST-001] On starting, the bot shall give each phase, and each mystery round's notice, whose horizon has passed and which was not given, for every round of a season whose placements are confirmed and which is neither completed nor cancelled. Of several phases of a round so given, only the latest is posted [WTH-DRW-009].
  - [WTH-RST-002] It shall do so only for a round whose scheduled start is still ahead, and never for a cancelled round or a round of a cancelled division.
  - [WTH-RST-003] It shall judge the horizons by the league's own deadlines, not by the packaged ones.
  - [WTH-RST-004] It shall take them in the order in which each fell due.
- [WTH-RST-005] On starting, the bot shall delete each forecast, mystery round's notice and invalidation notice whose deletion a day after its round fell due while it was stopped. None of these shall be deleted so for a round called off or a round of a cancelled division, but the note of a round called off, or of one not held, shall be [WTH-CAN-012].
- [WTH-RST-006] Both shall be done only while the module is on.
- [WTH-RST-007] A round that cannot be recovered, or a post of it that cannot be worked out, shall stop none of the others. The log channel shall name each round that failed.
- [WTH-RST-008] A pack shall leave every forecast already posted where it is, and the bot shall no longer hold a record of any. The draws shall be kept with their rounds.
- [WTH-RST-009] A factory reset shall clean the forecast channel of every division, as it does every channel the bot posts to.

## Test mode
- [WTH-TST-001] The module shall work with the driver rosters created by test mode as with any other.
- [WTH-TST-002] "test-mode advance" shall give the next pending phase or mystery round's notice at once, posting to the forecast channel and the log channel as at its horizon. The step shall be counted as reached, so that it cannot be given twice.
- [WTH-TST-003] It shall likewise carry out, in its turn, the deletion of what still stands of a round a day after it: its forecast, its mystery round's notice, its invalidation notice or its cancellation note.
- [WTH-TST-004] Its reply shall say that the step is on the change queue, the forecast following as soon as the queue reaches it. Where the queue drops the step, the reply shall say that it was not due.
- [WTH-TST-005] It shall not offer a step already asked of the queue and not yet carried out.
- [WTH-TST-006] A phase or a notice of a round whose race has been run shall not be given. The command shall pass over it to the next step, naming in its reply each step passed over, every time it is run, or saying that nothing else is due. Rehearsing the weather therefore needs rounds dated in the future.
- [WTH-TST-007] For a round called off, the step offered shall be its cancellation note, while the note is owed and the race is ahead. A note a league admin discarded, or whose division has no forecast channel set, shall not be offered.
- [WTH-TST-008] Switching test mode off shall delete every forecast, mystery round's notice, invalidation notice and cancellation note the bot holds a record of, save the note of a cancelled division or season [WTH-CAN-012], each deletion a job of its own [WTH-STD-010].
- [WTH-TST-009] So shall a season ending while test mode is on, whether completed, cancelled or aborted.
- [WTH-TST-010] Clearing the bot's posts under test mode shall leave every forecast, notice and cancellation note the bot holds a record of.
