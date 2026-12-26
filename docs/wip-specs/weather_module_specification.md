# Weather module
- [WTH-MOD-001] The weather module forecasts the weather of each round of a season: it draws the weather by chance, from the climate of the round's circuit, in three phases ahead of the race, and posts each phase in the forecast channel of the round's division.
- [WTH-MOD-002] Seasons, divisions, rounds, their formats and sessions, the change queue, the log channel and test mode are specified in [the core specification](core_specification.md), and the pictures a forecast may be posted as in [the image module specification](image_module_specification.md). This document cites them and does not restate them.
- [WTH-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them. A league admin may do whatever a league manager may.

## Switching the module on and off
- [WTH-MOD-004] The module shall be switched on by "module enable weather" and switched off by "module disable weather", each a league admin's command.
- [WTH-MOD-005] The module shall be off until a league admin first switches it on.
- [WTH-MOD-006] The module shall be switched on only while the server holds no active season, or before the placements of its season are first confirmed. After that, switching it on shall be refused until the season ends.
- [WTH-MOD-007] The module may be switched off at any time, save while the season is Pending completion, when it shall be refused.
- [WTH-MOD-008] Switching on the module when it is already on, and switching it off when it is already off, shall be refused.
- [WTH-MOD-009] Each refusal shall be judged when the command is given and again as the change queue carries it out.

### Switching on
- [WTH-MOD-010] Switching the module on shall check the forecast channel it kept for each division of the season, as the core specification's "Modules" has it:
  - [WTH-MOD-011] one no longer on the server shall be named, for the league to set again;
  - [WTH-MOD-012] one another setting has taken meanwhile shall be cleared from the module and named, for the league to set again; and
  - [WTH-MOD-013] one the bot cannot use as [WTH-SET-010] requires shall keep the module off, the reply naming what the bot lacks there.

### Switching off
- [WTH-MOD-014] Switching the module off shall cancel every phase, notice and clean-up of its own still to come. The scheduled work of every other module, and each round's own start, shall stand.
- [WTH-MOD-015] Switching the module off shall keep the draws already made, each division's forecast channel and the three deadlines.
- [WTH-MOD-016] Switching the module off while a season is live shall withdraw every forecast, mystery round's notice and invalidation notice then standing in it, those of rounds already raced included. The withdrawal is final for the season, since the module cannot be switched on again before it ends.
  - [WTH-MOD-017] Each division with any of them standing shall first be told, once, in its forecast channel, that the weather module has been switched off, that the forecasts posted there are no longer valid and that no further forecasts will be posted this season.
  - [WTH-MOD-018] That note shall be posted silently, notifying nobody.
  - [WTH-MOD-019] It shall be posted even where only an invalidation notice stands. A division with nothing standing shall get none.
  - [WTH-MOD-020] Each forecast and notice shall then be deleted, as set out under Superseding and clean-up.
  - [WTH-MOD-021] A division whose forecast channel is no longer set shall have its forecasts and notices deleted with no note, the log channel naming the division and the command that sets the channel.
  - [WTH-MOD-022] A note Discord refuses, or whose channel is set but no longer on the server, shall stop the change queue. One a league admin discards shall be named in the log channel, and the deletions shall go on.
  - [WTH-MOD-023] The reply to the command shall say that the forecasts still posted will be replaced by the note, where any stands.

## What the module needs of a season
- [WTH-MOD-025] While the module is on, confirming a season's placements shall be refused where a division has no forecast channel set, each such division being named.
- [WTH-MOD-026] It shall be refused too where a division's forecast channel is no longer on the server, or is one the bot cannot use as [WTH-SET-010] requires, naming the division and what the bot lacks there.
- [WTH-MOD-027] It shall be refused too where a round's Phase 1, Phase 2 or Phase 3 deadline has already passed, nothing being confirmed.
  - [WTH-MOD-028] A deadline falling exactly at the moment of confirmation counts as passed.
  - [WTH-MOD-029] A cancelled round shall not be considered.
  - [WTH-MOD-030] The refusal shall name, for each division, the latest round with a deadline passed, the earliest due of that round's passed deadlines, and when it was due. It shall name no other round and no other deadline.
  - [WTH-MOD-031] The league's remedy is to move the round or to shorten the deadline. The bot shall do neither for it.
- [WTH-MOD-032] The placements review shall report each of these faults, and shall withhold the button that confirms the placements while any stands.
- [WTH-MOD-033] The review and the confirmation shall judge the deadlines by the same rule, and the confirmation shall judge them afresh.

## What the reviews show
- [WTH-MOD-034] The configuration review and the placements review shall each show whether the module is on.
- [WTH-MOD-035] While the module is on, both reviews shall show the three deadlines.
- [WTH-MOD-036] The placements review shall show each division's forecast channel beside its other channels, or that it has none, whether the module is on or off.
- [WTH-MOD-037] A deadline or a division's forecast channel changed after a review was made shall count as a change to the season, so that the review can no longer be confirmed, as the core specification's "The evidence placements are confirmed upon" has it.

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
- [WTH-CON-012] Called off - Of a round, cancelled by a command. A round that ended cancelled because every session of it was entered as not held was not called off.
- [WTH-CON-013] "Job", "stop", "Retry" and "Discard" are to be understood as the core specification's "How a change is carried out" has them.

## Configuring the module

### The forecast channel
- [WTH-SET-001] "weather channel", a league manager's command, shall set the channel in which a division's forecasts are posted, taking the division's name and the channel.
- [WTH-SET-002] The division shall be one of the season being built or raced, a season Pending completion included. Its name shall be matched whatever its capitals.
- [WTH-SET-003] The command shall be refused, in this order:
  - [WTH-SET-004] where the module is off;
  - [WTH-SET-005] where no season is live;
  - [WTH-SET-006] where the season has no division of that name;
  - [WTH-SET-007] where the channel already has another use, as the core specification's "Channels" has it, or is already that division's forecast channel, the reply then saying that nothing was changed; and
  - [WTH-SET-008] where the bot cannot use the channel as [WTH-SET-010] requires.
- [WTH-SET-009] The command shall be carried out even while the change queue is stopped, so that a channel can be put right for a forecast waiting on it.
- [WTH-SET-010] The bot shall need View Channel and Send Messages in a forecast channel, and Attach Files too where a forecast could be posted there as a picture.
- [WTH-SET-011] A division made by duplicating another shall not take over its forecast channel.
- [WTH-SET-012] Changing a division's forecast channel shall leave the forecasts already posted where they are. The next is posted in the new channel, and those before it are deleted from the channel they were posted in.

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
- [WTH-DRW-006] Nothing shall be drawn once the round's scheduled start has passed. A phase held behind a stopped queue until then shall be dropped.
- [WTH-DRW-007] Nothing shall be drawn while the module is off.
- [WTH-DRW-008] A phase falling due before the phase it depends on has been drawn shall have that one drawn first, Phase 2 depending on Phase 1 and Phase 3 on Phase 2.
  - [WTH-DRW-009] Each phase so drawn shall be recorded, logged and posted in its turn, as at its own horizon.

### The circuit
- [WTH-DRW-010] Each circuit the bot carries has a mean rain probability (`μ`) and a dispersion (`σ`), packaged with the bot and the same for every league.
- [WTH-DRW-011] No command shall change either.
- [WTH-DRW-012] "track list", a league manager's command, shall list every circuit the bot carries, each with its identifier, its name and its Grand Prix name.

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
- [WTH-PST-002] Every forecast shall begin with a mention of the division's role, and shall notify it, posted as text and as a picture alike.
  - [WTH-PST-003] It shall notify nobody else.
- [WTH-PST-004] A forecast too long for one message shall be posted in several, all of them counting as the one forecast.

### What a forecast says
- [WTH-PST-005] Each forecast, as text and as a picture alike, shall be titled by what its phase describes: "Initial chance of rain" for Phase 1, "Initial session forecast" for Phase 2 and "Final session forecast" for Phase 3.
- [WTH-PST-006] No forecast shall name its own horizon, another phase's, or the number of its phase.
- [WTH-PST-007] The Phase 1 forecast shall give the circuit and the chance of rain, and say that a more detailed forecast will follow later.
  - [WTH-PST-008] The chance of rain shall be a percentage, rounded to the nearest whole number, a half rounding up.
- [WTH-PST-009] The Phase 2 forecast shall give the circuit and, for each session of the round in order, its slot type, and say that an accurate forecast will follow later.
- [WTH-PST-010] The Phase 3 forecast shall give the circuit and, for each session of the round in order, the sequence of its weather. It shall speak of no forecast to follow.
  - [WTH-PST-011] A session of one slot shall show that slot's weather.
  - [WTH-PST-012] A session whose slots all have the same weather shall show that weather once.
  - [WTH-PST-013] Any other session shall show the weather of each slot in order, separated by arrows, each emphasised.
- [WTH-PST-014] Neither the Phase 1 nor the Phase 2 forecast shall say when the next one follows.
- [WTH-PST-015] A session shall be named "Qualifying" or "Race", and in a sprint round "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race". Whether it is short, long or full shall not be said.
- [WTH-PST-016] A slot type shall read "Rain", "Mixed" or "Sunny", each with an icon of its own in the text.

### As a picture
- [WTH-PST-017] Where the image module is on and its weather output switched on, each forecast shall be posted as a picture in place of its text, on a message carrying the mention of the division's role and nothing else.
- [WTH-PST-018] The pictures of Phases 2 and 3 shall also carry the chance of rain, where their template has a place for it. What else a picture shows is set out in the image module specification's "Weather image generation".
- [WTH-PST-019] The picture shall be made only once the draw has been recorded and logged, so that it can hold nothing up.
- [WTH-PST-020] Where a picture was due and could not be made, for any reason, the forecast shall be posted as text just as it would have been, and the reason written to the log channel alone.
  - [WTH-PST-021] That line shall name the round by its number and division, and the phase. Where the round cannot be read it shall name the phase alone. A mystery round's notice shall be named as the mystery round notice, never as a phase.
  - [WTH-PST-022] Where the league has switched pictures off, none was due, and nothing shall be recorded.
- [WTH-PST-023] Six templates shall serve the module: one for Phase 1, one for the mystery round's notice, and for each of Phases 2 and 3 one for sprint rounds and one for every other. The phase and the round's format alone shall choose between them.

### When a post fails
- [WTH-PST-024] A forecast, or a mystery round's notice, that Discord refuses, or whose forecast channel is not set or no longer on the server, shall stop the change queue. The notice of the stop shall say in plain words which of these it was.
  - [WTH-PST-025] Where the channel is not set, it shall name the command that sets it.
- [WTH-PST-026] A forecast tried again shall be posted as text.
- [WTH-PST-027] A forecast a league admin discards shall not be posted, then or later. Its draw stands, recorded and logged.
- [WTH-PST-028] A forecast whose turn comes after the round's scheduled start shall be dropped, its draw standing where one was made.
- [WTH-PST-029] A draw a league admin discards shall be made when the bot next starts, while the race is still ahead.

## Superseding and clean-up

### One forecast at a time
- [WTH-STD-001] A division shall hold only one forecast for a round at any time. Each forecast, once posted, shall supersede whichever earlier forecast of the round still stands.
- [WTH-STD-002] The superseded forecast shall be deleted only once the new one is posted, so that a forecast that cannot be posted leaves the earlier one standing.
- [WTH-STD-003] An invalidation notice shall be deleted once the round's next forecast, of whichever phase, or its mystery round's notice is posted, and never before. A forecast that Discord refuses, or that a league admin discards, shall leave it up.

### A day after the round
- [WTH-STD-004] 24 hours after a round's scheduled start, whatever still stands of its forecasts, its mystery round's notice and its invalidation notice shall be deleted.
- [WTH-STD-005] This holds too for a round that ended cancelled because every session of it was entered as not held, unless its division or its season is cancelled first.
- [WTH-STD-006] It shall not be done for a round called off, nor for a round of a cancelled division, whose posts come down as set out under Cancellations.
- [WTH-STD-007] It shall be done after the season has been completed as before it, while the module is on.
- [WTH-STD-008] A mystery round's notice so deleted is not owed again.

### How a post is deleted
- [WTH-STD-009] Each deletion shall be a job of its own on the change queue.
- [WTH-STD-010] A post shall be deleted from the channel it was posted in, even where the division's forecast channel has since been changed, and a forecast posted in several messages shall be deleted whole.
- [WTH-STD-011] A deletion Discord refuses shall stop the change queue and be tried again, the post and its record standing meanwhile.
- [WTH-STD-012] A message already gone from Discord shall count as deleted.
- [WTH-STD-013] A post whose deletion a league admin discards shall be named, with its link, to be deleted by hand.
  - [WTH-STD-014] Where it is a forecast in several messages, each message left standing shall be named.
- [WTH-STD-015] Where what is discarded is the whole of a round's clean-up a day after it, before any deletion was tried, it shall be done when the bot next starts.
- [WTH-STD-016] Every message about a deletion shall name the phase deleted. A mystery round's notice shall be named as the mystery round notice, and an invalidation notice as the invalidation notice, never as a phase.

## Mystery rounds
- [WTH-MYS-001] No weather shall be drawn for a mystery round: there is no Phase 1, 2 or 3, no chance of rain is calculated, and no calculation is written to the log channel.
- [WTH-MYS-002] At the Phase 1 horizon the bot shall post, in the division's forecast channel, a fixed notice that the conditions are unknown to all and that the weather will be determined by the game at race time.
  - [WTH-MYS-003] It shall mention no role and notify nobody.
  - [WTH-MYS-004] It shall carry no phase's title.
  - [WTH-MYS-005] Nothing shall be posted at the horizons of Phases 2 and 3.
- [WTH-MYS-006] Whether a round is a mystery round shall be judged as each phase falls due, by the round's format as it then stands.
- [WTH-MYS-007] Where an amendment or a re-arming finds the Phase 1 horizon of a mystery round passed and its notice not yet posted, the notice shall be posted at once, while the race is ahead and the module is on. This holds for a round the amendment made a mystery round too.
- [WTH-MYS-008] A notice already posted shall not be posted again while the round stays a mystery round.
- [WTH-MYS-009] A notice Discord refused and a league admin discarded shall be dropped for good. No amendment, re-arming or restart shall post it.
  - [WTH-MYS-010] Where the job discarded is the recording that comes before the post, the notice shall be posted when the bot next starts, while the race is still ahead.
- [WTH-MYS-011] A mystery round may be amended to another format, with a circuit given in the same amendment, whether or not its notice has been posted. The weather of a mystery round is never revealed by amending it.
  - [WTH-MYS-012] Its notice shall then be deleted, whether the module is on or off.
  - [WTH-MYS-013] Its phases shall then be given as any other round's are: each whose horizon has passed at once, while the race is ahead, Phase 1 first, and the rest at their horizons.
  - [WTH-MYS-014] No invalidation notice shall be posted for it, no forecast having been withdrawn, unless one of an earlier amendment still stands, as [WTH-AMD-027] has it.
  - [WTH-MYS-015] Where it is later amended back to a mystery round, it is owed its notice again.

## A round amended

### What may be amended
- [WTH-AMD-001] A round's circuit shall not be amended while a Phase 1 draw of it will still stand after the amendment, nor its format while a Phase 2 draw will.
  - [WTH-AMD-002] The league's remedy is to move the round in the same amendment, far enough that the draw is withdrawn.
- [WTH-AMD-003] A forecast counts as drawn, for what an amendment refuses or withdraws, where its draw stands, whether or not it was posted. A mystery round's notice counts for none.

### What an amendment withdraws
- [WTH-AMD-004] Each phase of an amended round shall be judged by one question: would it have been given already, had the round always stood at its new moment?
  - [WTH-AMD-005] Where it would, its draw and its forecast shall stand.
  - [WTH-AMD-006] Where it would not, its draw shall be withdrawn, the phase counting as not yet given, its forecast shall be deleted, and the phase shall be given at its new horizon.
- [WTH-AMD-007] A phase that would have been given already, and was not, shall be given at once, while the race is ahead.
- [WTH-AMD-008] The phases of an amended round shall be given at the league's own deadlines, not at the packaged ones.
- [WTH-AMD-009] The forecast a division holds for the round shall be the latest whose draw stands. Where none stands, the division shall hold none until the next is given.
- [WTH-AMD-010] Withdrawing a draw and deleting its forecast shall be done whether the module is on or off. Giving a phase and posting a notice shall be done only while it is on.

### How an amendment is carried out
- [WTH-AMD-015] The confirmation "round amend" asks for shall name each forecast the amendment withdraws, and say that each will be given again only while the module is on. Where forecasts were drawn and none is withdrawn, it shall say that they stand. Where none was drawn, it shall say nothing of forecasts.
- [WTH-AMD-016] Which forecasts are withdrawn shall be judged as the amendment is saved, and which phases are given at once as the round's timed work is armed again. A phase whose horizon passed while the amendment stood stopped is therefore given at once, whether or not the amendment was saved.
- [WTH-AMD-017] Each deletion, the invalidation notice, and each phase given at once shall be a job of the amendment's own, and one Discord refuses shall stop the change queue until it is retried or discarded.
- [WTH-AMD-018] Forecasts and notices whose deletion a day after the round fell due meanwhile shall be deleted then.
- [WTH-AMD-019] "round rearm" and "season rearm" shall arm a round's phases and its clean-up again by these same rules: a phase whose horizon has passed and that was never given is given at once, and nothing already given is given twice. A re-arming withdraws nothing.

### The invalidation notice
- [WTH-AMD-020] Where an amendment withdraws any forecast, the bot shall post in the division's forecast channel a notice that the forecasts posted for the round no longer stand.
  - [WTH-AMD-021] It shall name the round by the number it bears after the amendment, and its circuit.
  - [WTH-AMD-022] It shall list what the amendment changed of the circuit, the date and the format, each old and new, and nothing else. An empty value shall read "not set". A circuit cleared by making the round a mystery round shall not be listed.
  - [WTH-AMD-023] It shall say that an updated forecast will be posted automatically. For a round made a mystery round it shall say instead that none will be, and once the race has passed it shall say neither.
  - [WTH-AMD-024] It shall begin with a mention of the division's role and notify that role alone. Where the division has no role set it shall mention and notify nobody.
  - [WTH-AMD-025] It shall be text, whatever the league's picture settings.
- [WTH-AMD-026] Where no forecast has been withdrawn, no notice shall be posted, save as the next rule has it.
- [WTH-AMD-027] Where a round is amended again while its invalidation notice stands and no forecast of the round stands beside it, a new notice shall be posted if the amendment changes the circuit, the date or the format. It shall give the latest change and mention the role again.
  - [WTH-AMD-028] The earlier notice shall be deleted only once the new one is posted.
  - [WTH-AMD-029] A mystery round that stays one, and whose own notice is posted, shall get no new notice, and the earlier one shall stay.
- [WTH-AMD-030] A mystery round moved, and staying one, shall keep its own notice as it stands: nothing is deleted and nothing posted again.
- [WTH-AMD-031] An invalidation notice Discord refuses shall stop the change queue. One a league admin discards shall be named in the outcome of the amendment, and not posted later.

## Cancellations

### The cancellation note
- [WTH-CAN-001] Where a round, a division or a season is cancelled, the bot shall post, in the forecast channel of each division told, a note that no forecast will be posted for that round, or that no further forecasts will be posted for that division or that season.
  - [WTH-CAN-002] It shall be posted silently, mentioning nobody and notifying nobody.
  - [WTH-CAN-003] It shall be posted only while the module is on.
- [WTH-CAN-004] A note Discord refuses, or whose channel is set but no longer on the server, shall stop the change queue until it is retried or discarded.

### A round called off
- [WTH-CAN-005] Every phase of the round still to come shall be cancelled, save its first forecast, Phase 1 or a mystery round's notice, which is kept to bring the note.
- [WTH-CAN-006] Where nothing of the round stands in the forecast channel, the note shall be posted at the moment the first forecast would have been, while the race is still ahead.
- [WTH-CAN-007] Where a forecast, a mystery round's notice or an invalidation notice of the round stands, the note shall be posted at once and each then deleted. The first forecast's moment shall then bring nothing.
- [WTH-CAN-008] A note due while the bot was stopped shall be posted late only while the race is still ahead.
- [WTH-CAN-009] A note still owed once the season has been completed, or its division cancelled, shall not be posted.
- [WTH-CAN-010] A note posted at the first forecast's moment that finds no forecast channel set, or that a league admin discards, shall be named in the log channel alone. One posted with the cancellation shall be named in the command's reply as well. Where the channel is not set, the command that sets it shall be given.
- [WTH-CAN-011] The note of a cancelled round shall be deleted 24 hours after the round's scheduled start, as its forecast would have been. The note of a cancelled division or season shall stay.

### A round not held
- [WTH-CAN-012] A round that ends cancelled because every session of it was entered as not held shall have its note posted as it ends. Its forecasts shall stay until 24 hours after its scheduled start, as [WTH-STD-005] has it.

### A division or a season cancelled
- [WTH-CAN-013] Every forecast, mystery round's notice and invalidation notice standing in a division told shall be deleted, after the note. The note shall be posted whether or not any stands.
  - [WTH-CAN-014] This holds for a round already raced, and for one that ended cancelled because every session of it was entered as not held, without waiting out their 24 hours.
- [WTH-CAN-015] A post whose deletion a league admin discards shall be named, to be deleted by hand, a mystery round's notice and an invalidation notice as such.

## What is recorded

### The calculation of a phase
- [WTH-LOG-001] Each phase shall be drawn, recorded and written to the log channel in one step, before its forecast is posted.
- [WTH-LOG-002] The line of a calculation, and that of a blocked Phase 1, shall name the round by its number and division, as in "round 3 in **Pro**", and never by a database id.
- [WTH-LOG-003] The calculation written to the log channel shall give the circuit, the chance of rain, and:
  - [WTH-LOG-004] for Phase 1, the distribution, its `μ`, `σ`, `α` and `β`, and the value drawn before it was rounded;
  - [WTH-LOG-005] for Phase 2, how many rain, mixed and sunny entries the pool held, and the slot type of each session;
  - [WTH-LOG-006] for Phase 3, the slot type of each session, its number of slots, and the weather of each in order.
- [WTH-LOG-007] Where every slot of a session has the same weather, the calculation shall give that weather and every slot drawn, as in "Clear (draws: Clear, Clear)", so that the log shows what the forecast shortens.
- [WTH-LOG-008] It shall carry no database id, the core specification's rule on what a log line shows holding for the whole of it.
- [WTH-LOG-009] A withdrawn draw shall be kept, marked as invalidated, and not erased.

### What the commands record
- [WTH-LOG-012] "weather channel" shall be written to the log channel, whatever its outcome, as the core specification has every command that changes something.
- [WTH-LOG-013] So shall each of the three deadline commands, one carried out giving all three deadlines, and one that changed nothing saying so.
- [WTH-LOG-014] "weather config view" shall not be written to the log channel.
- [WTH-LOG-015] A deadline changed, a forecast channel changed, and the module switched on or off shall each be recorded as an audit entry, a deadline and a channel from the old value to the new.
- [WTH-LOG-016] A withdrawal made by switching the module off shall be written to the log channel as the outcome "Forecasts withdrawn" of that command, where anything stood.

### The status of a season
- [WTH-LOG-017] "season status" shall show, for each round, under the heading "Forecasts", each phase, or a mystery round's notice, and the clean-up a day after the round, as done, in hand, still to come or passed over. While the module is off it shall show none of them.

## When the bot restarts, moves or is reset
- [WTH-RST-001] On starting, the bot shall give each phase, and each mystery round's notice, whose horizon passed while it was stopped and which was not given, for every round of a season whose placements are confirmed and which is neither completed nor cancelled.
  - [WTH-RST-002] It shall do so only for a round whose scheduled start is still ahead, and never for a cancelled round or a round of a cancelled division.
  - [WTH-RST-003] It shall judge the horizons by the league's own deadlines, not by the packaged ones.
  - [WTH-RST-004] It shall take the rounds one by one, the earliest race first.
- [WTH-RST-005] On starting, the bot shall delete each forecast, mystery round's notice and invalidation notice whose deletion a day after its round fell due while it was stopped. None shall be deleted so for a round called off or a round of a cancelled division.
- [WTH-RST-006] Both shall be done only while the module is on.
- [WTH-RST-007] A round that cannot be recovered shall stop none of the others. The log channel shall name each that failed.
- [WTH-RST-008] A pack shall leave every forecast already posted where it is, and the bot shall no longer hold a record of any. The draws shall be kept with their rounds.
- [WTH-RST-009] A factory reset shall clean the forecast channel of every division, as it does every channel the bot posts to.

<!-- Below: the former text, until every section above is in place. -->

- The weather module may be enabled via a "module enable" command akin to other modules. May only be used by league admins.
- The weather module may be disabled via a "module disable" command akin to other modules. May only be used by league admins.
- The weather module is disabled by default.
- The weather module shall not be enabled once the season's placements have been confirmed. It may be enabled while the server holds no active season, or while its season's placements are yet to be first confirmed.
- Enabling the weather module shall check each division's forecast channel it kept while disabled, as the core specification's Modules section says: one no longer on the server, or given to another setting meanwhile, shall be named for the league to set again, and the latter cleared from the module; one the bot cannot see or post in, or cannot attach a file to where a forecast picture could be posted, shall keep the module disabled, the reply naming what it lacks. Decided 2026-11-17 (#449).
- Upon being disabled, all scheduled weather jobs for the server shall be cancelled. Phase results already recorded, division forecast channels and the configured phase deadlines shall all be retained.
    - Every forecast message already posted for the running season, a mystery round's notice, an invalidation notice and the forecasts of rounds already raced included, shall be withdrawn: each division holding one shall be told, in its forecast channel, that the weather module has been switched off, that the forecasts posted there are no longer valid and that no further forecasts will be posted this season, and each forecast shall then be deleted, every part of one with it, from the channel it was posted in. The note is posted silently, pinging nobody, once for the division and before anything is deleted, even where only an invalidation notice stands there; a division with nothing standing shall get none. A division whose forecast channel is no longer set shall have its forecasts deleted with no note, and the log channel shall name it and the command that sets the channel. A deletion Discord refuses shall stop the change queue and be tried again, and one a league admin discards shall be named, for deletion by hand. The reply to the command shall say so where a forecast stands, and the log channel shall record the withdrawal as the command's own outcome, "Forecasts withdrawn". The module cannot be enabled again before the season ends, so the withdrawal is final for the season. Decided 2026-12-08 (#801).
- Weather module activation status shall be displayed in the configuration review and the placements review.
- This module must work with the fake driver rosters used in test mode.

## Concepts
- Phase: one of the three forecasts generated for a round, each posted at its own horizon and each replacing the one before it.
- Horizon: the interval before a round's scheduled start at which a phase is published.
- Rain probability (Rpc): the likelihood of rain at a round, drawn once in Phase 1 and used as the input to Phases 2 and 3.
- Slot type: the character of a session's weather as a whole, being one of rain, mixed or sunny.
- Weather slot: a discrete stretch of a session carrying one concrete weather.

## Configuring the weather module
### Channels
- A "weather channel" command shall be available to league managers, which shall have as input a division name and a channel on which weather forecasts for that division shall be posted by the bot.
    - If a forecast channel is not configured for a division while the weather module is enabled, then the season shall fail validation and confirming its placements shall be refused, the offending divisions being named.
    - Each division's forecast channel shall be displayed in the placements review much alike other division channels like results, standings, attendance, etc.
    - A forecast channel shall be one the bot can post in: View Channel and Send Messages, and Attach Files where the weather forecast could be posted as a picture. Confirming a season's placements shall name a division whose forecast channel lacks any, with what it lacks, as it names one that is gone. The command setting it shall refuse one lacking any, as the core specification's Channels sets out.
    - A division created by duplicating another shall not inherit the source division's forecast channel.
- The bot shall output weather forecasts only in the forecast channel configured for the division of the round, and shall record the calculations behind each phase only in the server log channel.
- Every forecast shall mention the division's configured role. The mystery round notice is the sole exception.
    - The mention shall notify the role, in a forecast posted as text as in one posted as a graphic. Decided 2026-10-13.

### Phase deadlines
- A "weather config phase-1-deadline" command shall be available to league managers, which shall have as input an integer standing for a number of days. This command configures the number of days before a round at which point Phase 1 shall be published.
    - By default, this value shall be set to 5.
- A "weather config phase-2-deadline" command shall be available to league managers, which shall have as input an integer standing for a number of days. This command configures the number of days before a round at which point Phase 2 shall be published.
    - By default, this value shall be set to 2.
- A "weather config phase-3-deadline" command shall be available to league managers, which shall have as input an integer standing for a number of hours. This command configures the number of hours before a round at which point Phase 3 shall be published.
    - By default, this value shall be set to 2.
- All three commands shall be rejected while the weather module is disabled.
- All three commands shall reject any value below 1.
- The input from all commands shall be validated against the current settings so that Phase 1 always precedes Phase 2, and Phase 2 always precedes Phase 3. Ergo, the configuration shall follow the rule Phase1\*24 > Phase2\*24 > Phase3. A rejection shall state both offending values converted to hours.
- If the season's placements have been confirmed, all three commands must be rejected.
- Each successful command shall report the resulting values of all three deadlines, and shall be written to the log channel.
- A command given the value its deadline already holds shall change nothing and shall say so, the log channel recording that nothing changed. Every rejection above is made before it. Decided 2026-10-01.
- The deadlines in force for a season shall be those stored at the moment the season's placements were first confirmed.
- A season holding a round whose Phase 1, Phase 2 or Phase 3 deadline has already passed shall fail validation. The placements review shall report it and shall withhold the button confirming placements; the confirmation shall refuse it again, with nothing committed.
    - The report shall name the latest offending round of a division and the earliest-due of that round's elapsed deadlines, and shall say when it was due. It shall not name every offending round, nor every deadline of the round it names: the round named bounds the division's calendar, and the deadline named bounds how far that round must move.
    - Both shall read one and the same evaluation, so that the review and the confirmation cannot disagree. The confirmation shall evaluate it afresh rather than trust the review, a round being able to cross a window while the review stands.
    - A deadline falling exactly at the moment of confirmation counts as having passed.
    - A cancelled round shall not be considered, holding no work to lose.
    - The league's remedy is to reschedule the round or to shorten the deadline, both being decisions only the league can make.
- The three deadlines shall be displayed in the configuration review and the placements review.
- A "weather config view" command shall be available to league managers, which shall display the three deadlines currently stored.
    - It shall be rejected while the weather module is disabled.
    - It shall be available whatever the state of the season, and while no season exists. While a season's placements are confirmed, the deadlines it displays are those in force for that season.
    - It shall not be written to the log channel.

### Track parameters
- Each circuit carries a mean rain probability (μ) and a dispersion (σ), both packaged with the bot and identical for every league.
- Neither value shall be configurable by a league manager, and no command to override them shall be provided.
- A "track list" command shall be available to league managers, returning the identifier, circuit name and Grand Prix name of every circuit the bot carries.

## Generation of weather
- Weather shall be generated per round and posted per division. The three phases shall fire automatically; no command to generate a forecast on demand shall be provided.
- Nothing shall be generated before the season's placements are first confirmed.
- Each phase shall be performed at most once per round. A phase already performed shall be skipped.
- A phase, or the notice of a Mystery round, falling due for a cancelled round, or for a round of a cancelled division, shall do nothing: nothing shall be drawn, recorded or posted for it, however it came to fall due. Decided 2026-10-08. The one exception is the first forecast of a round called off, Phase 1 or a mystery round's notice, which posts the note of the round's cancellation in its place while the round's race is still ahead and the note is not yet given, and still draws nothing; a round of a cancelled division, and Phases 2 and 3 of any cancelled round, still do nothing. Decided 2026-12-04 (#757).
- A round of the Mystery format shall be treated as set out under Mystery rounds below.

**Phase 1 - Initial calculation of rain percentage**
- At the Phase 1 horizon, the bot shall draw the rain probability <Rpc> for the round from a Beta distribution parameterised by the μ and σ of the round's circuit.
- The distribution parameters shall be derived as ν = μ(1 − μ)/σ² − 1, α = μν and β = (1 − μ)ν.
- The draw shall be clamped to the interval [0, 1] and rounded to two decimal places.
- σ shall satisfy 0 < σ < √(μ(1 − μ)). Where it does not, the derived parameters are non-positive and the draw is impossible: Phase 1 shall be blocked for that round, and the reason written to the log channel.
- Where the round's circuit cannot be resolved, Phase 1 shall likewise be blocked and the reason written to the log channel.
- The value determined in Phase 1 shall be remembered for later use in Phases 2 and 3.
- The bot shall post to the division's forecast channel a message stating the round's circuit and the likelihood of rain, and indicating that a more detailed forecast follows. The percentage expressed in the message shall be rounded half-up to the nearest integer, taking into account the conversion from expression of probability from fractional to percentual.

**Phase 2 - Determining the type of session**
- At the Phase 2 horizon, the rain percentage calculated in Phase 1 is used to determine the nature of the weather in each of the sessions. The nature of the weather is defined by slots, of which there are three types as follows:
    - Rain slots
    - Mixed weather slots
    - Sunny weather slots
- Where Phase 1 has not been performed for the round, it shall be performed first.
- A 1000-entry map is to be filled with these three slots for a randomized drawing.
- The number of slots taken up by each of the three shall be calculated as follows:
    1. The number of rain slots (<Ir>) shall be equal to "((1000 \* <Rpc>) \* (1 + <Rpc>) ^ 2) / 5", rounded down to the nearest integer. To note that <Rpc> shall use the fractional representation of probability.
    2. The number of mixed weather slots (<Im>) shall be equal to "(1000 \* <Rpc>) - <Ir>", clamped to a minimum value of 0.
    3. The number of sunny slots (<Is>) shall be equal to "1000 - <Im> - <Ir>".
- If the three do not add up to 1000, mixed weather slots shall be added until the 1000-entry map is filled.
- From these 1000 slots, 1 shall be taken at random for each of the sessions configured to take place in the round, which shall be remembered for later use in Phase 3.
- The bot shall post to the division's forecast channel a message stating the round's circuit and, for each session of the round in order, the type of weather expected in it. The message shall be appropriate to the number of sessions in the round.

**Phase 3 - Generating the final weather slots for each session**
- At the Phase 3 horizon, the final layout of weather for each session shall be generated. The following concrete weather types are available:
    - Clear
    - Light Cloud
    - Overcast
    - Wet
    - Very Wet
- The number of weather slots in-game, <Nslots>, is to be decided randomly, with the maximum number dictated by the number of available weather slots for each of the session types, and the minimum number being 1. However, if a session is determined to be mixed weather, it will obligatorily have a minimum of 2 slots, save where the session type permits fewer.
- A session whose type was not determined in Phase 2 shall be treated as sunny.
- For determining the concrete weather for each slot of a given session, a map shall be populated with the various outcomes; the number of entries for each outcome being determined by the following formulas (where <Prain> is the chance of rain calculated in Phase 1, and sunny/mixed/rainy session are as determined in Phase 2):
    - Clear
        - If sunny session - 60 - (60 \* <Prain> ^ 0.8)
        - If mixed session - 20 - (20 \* <Prain> ^ 0.4)
        - If rainy session - 0
    - Light Cloud
        - If sunny session - 25 + (25 \* <Prain> ^ 2)
        - If mixed session - 40 + (20 \* <Prain>) - (70 \* <Prain> ^ 1.2)
        - If rainy session - 0
    - Overcast
        - If sunny session - 15 + (80 \* <Prain> ^ 4)
        - If mixed session - 40 + (30 \* <Prain>) - (70 \* <Prain> ^ 1.7)
        - If rainy session - 0
    - Wet
        - If sunny session - 0
        - If mixed session - (80 \* <Prain>) - (40 \* <Prain> ^ 2)
        - If rainy session - 100 - (40 \* <Prain> ^ 2) - (13 \* <Prain> ^ 4)
    - Very Wet
        - If sunny session - 0
        - If mixed session - (10 \* <Prain> ^ 1.5) + (35 \* <Prain> ^ 3)
        - If rainy session - (5 \* <Prain> ^ 2) + (40 \* <Prain> ^ 0.8)
- The result of all the equations above shall be clamped to a minimum value of 0.
- For each of the <Nslots> slots of a session, a random draw from the map generated above shall be performed, and the weather slots for that session recorded. This shall be performed for each one of the sessions in the round; maps will be cleared and deleted after the weather slots for a session are determined.
- To note, it is possible that a session that was determined to be "mixed" may be fully populated by wet weather slots (Wet, Very Wet), or dry weather slots (Clear, Light Cloud, Overcast). This is by design; in real life, sessions projected to be mixed are unpredictable, and weather is very touch and go until their start time.
- The bot shall post to the division's forecast channel a message stating the round's circuit and, for each session of the round in order, the sequence of weather it shall meet. The message shall be appropriate to the number of sessions in the round.
- A session's sequence shall be rendered as follows:
    - A session of a single slot shall show that slot's label alone.
    - A session whose slots are all identical shall show that label alone, and not the repetition.
    - Any other session shall show its slots in order, separated by an arrow, each emphasised.

## Mystery rounds
- If a round is configured as a Mystery Round, no weather shall be generated for it: Phases 1, 2 and 3 shall not be performed, no rain probability shall be calculated, and nothing shall be written to the logging channel for that round.
- At the horizon of Phase 1, the bot shall post to the weather forecast channel of the division a fixed notice stating that the weather of the round is not pre-generated and shall be determined by the game at race time. That notice shall carry no mention of the division role, the conditions being unknown to every participant alike, and shall stand in the place of the Phase 1 message for such a round. Nothing shall be posted at the horizons of Phases 2 and 3.
- Whether a round is of the Mystery format shall be determined at the moment a phase fires, so that a round whose format changed after being scheduled behaves according to its current format.
- A mystery round whose date is amended and which stays a mystery round keeps its notice as it stands: nothing shall be deleted, nothing posted again and no invalidation notice posted, the notice being no forecast and so withdrawn by no amendment. Where that notice is posted, no invalidation notice is posted even where one of an earlier amendment still stands beside it, and the earlier one stays. Where it is not yet posted, an invalidation notice still standing is replaced as any other (below). Decided 2026-11-14; the invalidation notice, 2026-12-25.
- A mystery round whose notice has not been posted, and which an amendment or a re-arming finds with the horizon of Phase 1 passed, a round amended to a mystery round included, has its notice posted at once, as an overdue phase is performed, while its race is ahead and the module is enabled. A notice already posted, the round staying a mystery round, is not posted again. Where a league admin discards a notice Discord refused, it is dropped for good: no amendment, re-arming or restart posts it. Decided 2026-12-25 (#958).
- A mystery round amended to another format, with a circuit given in the same amendment, is allowed whether or not its notice has been posted. The notice shall come down as a job of the amendment, whatever the module's state, and the round shall then be armed as any other round is: each phase whose horizon has passed is performed at once while the race is ahead, Phase 1 first, and the rest at the league's horizons. No invalidation notice shall be posted for it, no forecast having been withdrawn, save where an invalidation notice of an earlier amendment still stands (below). A notice Discord refuses to delete stops the queue until it is retried or discarded, and is named in every message as the mystery round notice. A mystery round is never revealed by amending it: the game decides its weather on the day. Decided 2026-11-14.
- A round amended to a mystery round whose forecasts are withdrawn is told so by the invalidation notice, which promises no updated forecast (below). The mystery round notice, once posted, takes the invalidation notice down as an updated forecast would. Decided 2026-12-23 (#917); the taking down, 2026-12-25.

## How a forecast names itself
- Each phase's forecast, drawn as a message or as a graphic alike, shall be titled by the description of its phase: "Initial chance of rain" for Phase 1, "Initial session forecast" for Phase 2 and "Final session forecast" for Phase 3. The message and the graphic shall carry the same description. The notice of a mystery round carries no such description, standing for no phase's forecast.
- No forecast shall state the horizon at which it was posted, the horizon of any other phase, or the number of the phase it stands for. A horizon is configurable and a forecast that named one would be wrong for every league that had changed it.
- The Phase 1 and Phase 2 messages shall each indicate that a further forecast follows later, and the Phase 2 message shall indicate that the forecast following it is an accurate one. Neither shall say when it follows. The Phase 3 message, being the last a round receives, shall indicate no forecast to follow.

## Supersession and cleanup
- Each phase's message shall supersede the previous phase's, so that a division holds only one forecast for a round at any time.
    - A forecast too long for one message is posted in parts, and every part shall be recorded with it and deleted with it, from the channel it was posted in, even after that channel has been changed for the division. Decided 2026-10-13.
- The superseded message shall be deleted only once the new message has been posted, so that a failure to post leaves the previous forecast standing. The deletion of the superseded message is a job of its own on the change queue: one Discord refuses stops the queue and is tried again, the earlier forecast and its record standing meanwhile. Decided 2026-10-10.
- Each phase shall be drawn and recorded, and its calculation written to the log channel, in one step, and its forecast posted in a step after it; a forecast Discord refuses, or whose forecast channel is unset or gone, stops the change queue, saying which in plain words (that the forecast channel is no longer on the server where it is gone, that Discord refused or failed a request from the bot for any other refusal), and is tried again as text. A forecast a league admin discards is not posted: its draw stands, recorded and logged. A phase or forecast whose turn on the queue comes after its round's race time is dropped, nothing drawn or posted for it. Decided 2026-10-10, 2026-10-11, 2026-10-26.
    - Each phase's calculation line, and a Phase 1 blocked line, shall name the round as a league reads it, by its number and division ("round 3 in **Pro**"), never by its database id. Decided 2026-11-14.
- The invalidation notice of an amended round shall be deleted once the updated forecast is posted, whichever phase's it is, or once the round's mystery round notice is posted, as a job of its own on the change queue after the forecast it follows. It shall never be deleted before: a forecast Discord refuses, or a league admin discards, leaves it up. A deletion Discord refuses stops the queue until it is retried or discarded, and every message describing it names it as the invalidation notice, never as a phase. Decided 2026-12-23 (#917).
- 24 hours after a round's scheduled start, whichever of the round's Phase 1, 2 and 3 messages still stands shall be deleted from every division's forecast channel, each deletion a job on the change queue: a Phase 3 message that was never posted, or was dropped because the race had been run, thus leaves no earlier forecast standing for good. A mystery round's notice is deleted then too, as a forecast is, and so is an invalidation notice still standing. Every message describing such a deletion, a reply, a stop notice, an outcome or a log line, shall name the phase it deletes, or, for a mystery round's notice or an invalidation notice, name it as the mystery round notice or the invalidation notice, never as a phase. The notice having been deleted does not make it owed again: a mystery round amended later is not posted its notice a second time. Decided 2026-10-10, 2026-10-12; the notice, 2026-11-19 (#595).

## Changes to a round after generation
- A round's track shall not be amended while the Phase 1 forecast drawn for it still stands, and its format shall not be amended while the Phase 2 forecast drawn for its sessions still stands. What was forecast was forecast for that circuit and those sessions and cannot be unsaid. The league's remedy is to amend the round's moment as well, which puts the phases back in question.
- Where a round is amended, each phase shall be judged by one question: would it have been performed already, were the round always to have stood at its new moment?
    - Where it would not, its result shall be marked invalidated, the slot type and weather slots it recorded cleared, the phase marked as not performed, the message posted for it deleted, and the phase armed again for its new horizon.
    - Where it would, its result shall stand, its recorded slots shall stand, and the message posted for it shall stand with it.
- A phase that would have been performed under the round's new moment but never was shall be performed at once.
- Where the round is amended on the change queue, the deletion of each such message, the notice and each phase performed at once shall each be a job of its own. A deletion or a notice Discord refuses stops the queue until it is retried or discarded; a phase performed at once is drawn, posted and supersedes the forecast before it in jobs of the amendment's own, a post or a deletion Discord refuses stopping the queue. Decided 2026-10-10, replacing 2026-10-08. Which forecasts are withdrawn shall be judged when the amendment is saved, and which phases are performed at once when the round is armed again, so that a phase whose horizon passed while the amendment stood stopped is performed at once, as a restart performs it, whether or not the amendment was saved, and a forecast due to be deleted a day after the round meanwhile is deleted then. Decided 2026-10-09.
- The forecast a division holds for the round shall be the latest phase that stands. Where no phase stands, the division shall hold none until the next is performed.
- A forecast counts as drawn, for what an amendment refuses or withdraws, when its result stands recorded; a mystery round's notice is no forecast and counts for none. The confirmation of `/round amend` names each forecast withdrawn, promising the redraw only while the module is enabled; where no forecast is drawn for the round it says nothing about forecasts.
- Where any forecast has been withdrawn, the bot shall post a notice informing drivers that the forecasts posted for that round no longer stand. It shall name the round, by the number it bears after the amendment and its circuit, and shall list only what the amendment changed of the circuit, the date and the format, each old and new, an empty value reading "not set"; a circuit cleared by making the round a mystery round is not listed. It shall say that an updated forecast will be posted automatically only where one will follow: for a round made a mystery round it shall say instead that none will be, and where the race has passed when it is posted it shall say neither. Decided 2026-12-23 (#917). The notice shall begin with a mention of the division's configured role and shall notify that role alone, as a forecast does; where the division has no role set it shall mention and notify nobody. It is text whatever the image toggle says. Decided 2026-11-18 (#452). Where none has been withdrawn no notice shall be posted, the forecast the division holds being still the one that stands, save as below.
- A round amended again while the invalidation notice stands, no forecast of the round standing beside it, shall have a new notice, where the amendment changes its circuit, date or format, save a mystery round whose own notice is posted and which stays a mystery round: it names the latest change and mentions the division's role again, and the old notice is deleted, as a job of its own, only once the new one is posted, so that a post Discord refuses leaves the old one up. Decided 2026-12-25.
- The phases of an amended round shall be armed at the league's own configured horizons, not at the packaged ones.
- The notice, the scheduling and the performance of phases are this module's own output and shall happen only while the module is enabled.
- The invalidation of a withdrawn phase's result, the clearing of its slots, the marking of it as not performed and the deletion of the message posted for it shall happen whatever the module's state, since a forecast that no longer stands is wrong however the module stands, and so that enabling the module later does not find that phase already performed.
- Where a round is called off, all its scheduled phases but the first shall be cancelled; Phase 1, or a mystery round's notice, is kept to post the note below at its own moment. Forecasts already posted, a mystery round's notice already posted and an invalidation notice still standing shall be deleted, and the note posted at once, that first phase then doing nothing when it falls due. Decided 2026-12-04 (#757); the invalidation notice, 2026-12-25 (#917). A round that ended cancelled because every session of it was entered as not held was not called off: its forecasts come down 24 hours after its scheduled start, as any round's do (decided 2026-10-23, "Day after, as usual"), unless its division or season is cancelled first (below).
- Where a round, a division or a season is cancelled, the bot shall post to the division's forecast channel a note that no forecast shall be posted for that round, or no further forecasts for that division or season. The note shall be posted silently, mentioning nobody and notifying nobody. For a round called off it is posted at the moment its first forecast would have been posted, or at once where a forecast already stands (above), and a note due while the bot was down is posted late only while the round's race is still ahead; a note owed once its season has been completed is not posted. Where a note posted at the round's moment finds no forecast channel set, or a league admin discarded it, it is named in the log channel alone, there being no reply to carry it, and for a channel not set with `/weather channel`; a note posted at once with the cancellation is named in the command's reply and the log channel. It is this module's own output and shall be posted only while the module is enabled; a league running without weather is told nothing here. Decided 2026-09-19 (#175).
- Where a division or a season is cancelled, every forecast, mystery round's notice and invalidation notice then standing in a division told shall be deleted, after the note, which is posted whether or not any stands. Those of a round already raced, or ended cancelled because every session of it was entered as not held, are deleted with them, without waiting out their 24 hours. Each deletion is a job on the change queue: one Discord refuses stops the queue until it is retried, and once a league admin discards it, the message is named, a mystery round's notice and an invalidation notice as such, to be removed by hand. Decided 2026-12-24 (#918).

## Recovery
- Upon starting, the bot shall perform any phase of any round of a season whose placements have been confirmed, and which is not yet completed or cancelled, whose horizon has passed and which has not yet been performed.
- It shall do so only for a round still to be run. No phase shall be performed on starting for a cancelled round, for a round of a cancelled division, or for a round whose scheduled race time has passed.
- The horizons it shall judge those phases by are the league's own configured ones, not the packaged ones, so that a restart, the confirmation of placements and an amendment cannot disagree about a round.
- Upon starting, the bot shall also post the notice of a mystery round whose Phase 1 horizon has passed, where it has not been posted, only while the round's race is still ahead, as it performs any other phase; and shall delete whichever forecast, mystery round notice or invalidation notice of a round still stands whose deletion fell due while it was stopped, 24 hours after its round's scheduled start, while the module is enabled. No message shall be deleted so for a round called off or a round of a cancelled division. Decided 2026-09-24 (#425); the notice of a mystery round, 2026-10-11.
- The phases and notices owed on starting shall be asked round by round, the round racing earliest first. Decided 2026-11-14.

## Image generation
- Where the image module is enabled and its weather output switched on, each forecast shall be posted as a graphic in place of its text, on a message carrying the division role mention and nothing besides.
- The graphic shall be produced only after the draw has been performed, recorded and logged, so that it can gate nothing. Should the graphic fail to be produced for any reason, the textual forecast shall be posted exactly as it otherwise would, and the reason recorded in the log channel alone. Every reason a graphic was due but the forecast went out as text shall be so recorded: a drawing file that is invalid, a switch or a round that cannot be read, and any fault in the drawing. Where the league has switched pictures off no graphic was due, and nothing shall be recorded. The line shall name the round as a league reads it, by its number and division ("round 3 in **Pro**"), and its phase, and where the round cannot be read, its phase alone; a mystery round's notice is named as the mystery round notice, never as a phase, whether or not its round can be read. Decided 2026-11-14.
- Six templates shall serve the module: one for Phase 1, one for the mystery notice, and one apiece for Phases 2 and 3 in each of the sprint and non-sprint formats. The template shall be selected by the phase and the round's format, and by nothing else.

## Test mode
- The test mode "advance" command shall fire the next pending weather phase or mystery round notice immediately, cancelling the scheduled job for it so that it cannot fire twice, and posting its output to the configured forecast and log channels.
- It shall likewise fire the deletion of a round's forecast, of its mystery round notice or of its invalidation notice, in its turn. Decided 2026-09-24 (#425).
- A weather step it fires shall be asked of the change queue, and its reply shall say so; the forecast follows as soon as the queue reaches it. A weather step of a round whose race has been run shall not be fired: the command shall pass over it to the next step, its reply naming each step passed over before the step it fires, every time it is run, or saying that nothing else is due where only such steps are left, so that rehearsing weather in test mode needs rounds dated in the future; where the queue drops a step the command has asked for, the reply shall say it was not due. Decided 2026-10-10, 2026-10-12.
- Disabling test mode shall delete the forecast messages, invalidation notices included, posted while it was active, each deletion a job on the change queue.
