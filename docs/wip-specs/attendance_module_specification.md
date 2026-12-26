# Attendance module
- [ATT-MOD-001] The attendance module asks the drivers of a division, before each round, whether they will race it. It places reserves in the seats left open, charges attendance points to those who did not answer or did not race, and moves to Reserve or sacks a driver whose points reach the league's limit.
- [ATT-MOD-002] Seasons, divisions, rounds, teams, seats, drivers, reserves, the change queue, the log channel and test mode are specified in [the core specification](core_specification.md); results, penalty reviews, amendments and verdicts in [the results module specification](results_module_specification.md); and the pictures a call, a sheet or an announcement may be posted as in [the image module specification](image_module_specification.md). This document cites them and does not restate them.
- [ATT-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them. A league admin may do whatever a league manager may.

## Switching the module on and off
- [ATT-MOD-004] The module shall be switched on by "module enable attendance" and switched off by "module disable attendance", each a league admin's command.
- [ATT-MOD-005] The module shall be off until a league admin first switches it on.
- [ATT-MOD-006] The module shall not be switched on once the season's placements have been confirmed, until that season ends.
- [ATT-MOD-007] It shall not be switched on while the results module is off. The refusal shall name the results module.
- [ATT-MOD-008] Switching on the module when it is already on, and switching it off when it is already off, shall be refused.
- [ATT-MOD-009] It may be switched off at any time, save while the season is Pending completion, when it shall be refused.
- [ATT-MOD-010] Each refusal shall be judged when the command is given and again as the change queue carries it out.

### Switching on
- [ATT-MOD-011] The first time the module is switched on, it shall start from the default values of [ATT-SET-013]. Every later time it shall find its settings and each division's channels as they were left.
- [ATT-MOD-012] Switching it on shall check the check-in channel and the attendance channel it kept for each division, as the core specification's "Modules" has it:
  - [ATT-MOD-013] one no longer on the server shall be named, for the league to set again;
  - [ATT-MOD-014] one another setting has taken meanwhile shall be cleared from the module and named, for the league to set again; and
  - [ATT-MOD-015] one the bot cannot use as [ATT-SET-008] or [ATT-SET-009] requires shall keep the module off, the reply naming what the bot lacks there.

### Switching off
- [ATT-MOD-016] Once the season's placements have been confirmed, switching the module off on its own shall first tell the league admin what it costs, and shall write nothing until it is confirmed:
  - [ATT-MOD-017] that check-ins stop, and that the calls still posted are withdrawn;
  - [ATT-MOD-018] that no further attendance points are charged;
  - [ATT-MOD-019] that pardons staged in an open review are dropped; and
  - [ATT-MOD-020] that the module cannot be switched on again until the season ends.
- [ATT-MOD-021] At any other time it shall be carried out without asking.
- [ATT-MOD-022] Switching off the results module shall switch the attendance module off with it. That module's own specification says what the league is told first and when it is asked to confirm.
  - [ATT-MOD-023] Where attendance is on, the league shall be told that attendance goes with it and what that costs, the check-in calls still posted being replaced by a note among it. Where attendance is already off, nothing shall be said of it.
  - [ATT-MOD-024] The reply shall name both modules as switched off.
- [ATT-MOD-025] Switching the module off shall stop every check-in call, last notice, deadline and placing of reserves still to come, for the rest of the season, however it would be reached: by its timer, by a restart, by a button on a call still posted, or by a test mode command.
  - [ATT-MOD-026] The season's scheduled work shall stay armed, and shall do nothing while the module is off.
- [ATT-MOD-027] Switching the module off, on its own or with the results module, shall keep its settings and each division's check-in and attendance channels.
- [ATT-MOD-028] It shall keep every answer already recorded,
  - [ATT-MOD-029] and every attendance, attendance point, pardon granted and sanction applied.
- [ATT-MOD-030] The attendance sheet standing in each division shall not be taken down.
  - [ATT-MOD-031] The next sheet the division receives, once the module is on again, shall not replace it.
- [ATT-MOD-032] Pardons staged in a review still open, an amendment's included, shall be dropped, and the review's prompt drawn again without them, the review carrying on.

### Withdrawing the calls
- [ATT-MOD-033] Switching the module off, on its own or with the results module, shall withdraw every check-in call standing in the season. The withdrawal is final for the season, since the module cannot be switched on again before it ends.
  - [ATT-MOD-034] The calls of rounds already raced or called off are withdrawn with the rest.
  - [ATT-MOD-035] Each division with a call standing shall first be told, once, in its check-in channel: that the attendance module has been switched off; that the check-in calls posted there are no longer valid; that there is nothing further to answer this season; and that no further attendance points will be charged.
  - [ATT-MOD-036] That note shall be posted silently, notifying nobody. A division with no call standing shall get none.
  - [ATT-MOD-037] Each call shall then be deleted, with its last notice and its reserve announcement, each from the channel it was posted in.
  - [ATT-MOD-038] A division whose check-in channel is no longer set shall have its calls deleted with no note, the log channel naming the division and the command that sets the channel.
  - [ATT-MOD-039] A deletion Discord refuses shall stop the change queue and be tried again. One a league admin discards shall be named, for deletion by hand.
  - [ATT-MOD-040] A note Discord refuses, or whose channel is set but no longer on the server, shall stop the change queue. Where a league admin discards it, the calls shall be deleted all the same.
  - [ATT-MOD-041] The reply to the command shall say that the calls still posted will be replaced by a note, where any stands.
- [ATT-MOD-042] Switching the module off shall withdraw in the same way, with the same note, every call of a completed season still standing. This holds whether or not another season has been started since.
- [ATT-MOD-043] The notice of a cancelled round still standing shall be deleted at once, with the calls. A division with no more than such a notice standing shall not be told that the module has been switched off.

## What the module needs of a season
- [ATT-MOD-044] While the module is on, confirming a season's placements shall be refused where a division has no check-in channel or no attendance channel set.
- [ATT-MOD-045] It shall be refused too where either channel is no longer on the server, or is one the bot cannot use as [ATT-SET-008] or [ATT-SET-009] requires, naming the division and what the bot lacks there.
- [ATT-MOD-046] While auto-reserve is on, a Reserve team holding no role shall refuse the confirmation of the season's configuration, the placements review and the season's approval. The refusal shall name both ways out: giving the Reserve team a role, or setting auto-reserve to 0.
- [ATT-MOD-047] The first confirmation of a season's placements shall be refused where a round's call, last notice or deadline has already fallen due, nothing being confirmed.
  - [ATT-MOD-048] One falling exactly at the moment of confirmation counts as passed.
  - [ATT-MOD-049] A cancelled round shall not be considered.
  - [ATT-MOD-050] The refusal shall name, for each division, the latest round with one passed, the earliest due of that round's that have passed, and when it was due. It shall name no other round and no other moment.
  - [ATT-MOD-051] The league's remedy is to move the round or to shorten the notice. The bot shall neither post the call late nor confirm the placements without it.
- [ATT-MOD-052] The placements review shall report this, and shall withhold the button that confirms the placements while it stands.
- [ATT-MOD-053] The review and the confirmation shall judge it by the same rule, and the confirmation shall judge it afresh.

## What the reviews show
- [ATT-MOD-054] The configuration review, and the placements review made before the season's first confirmation, shall each show whether the module is on.
- [ATT-MOD-055] While the module is on, both shall show its three timings, its three penalties and its two limits, saying where the last notice or a limit is off.
- [ATT-MOD-056] While the module is on, that placements review shall show each division's check-in channel and attendance channel beside its other channels,
  - [ATT-MOD-057] or that it has none.
- [ATT-MOD-058] The review of placements made again mid-season shall show none of these.
- [ATT-MOD-059] The module switched on or off, a setting changed or a division's channel changed after a review was made shall count as a change to the season, so that the review can no longer be confirmed, as the core specification's "The evidence placements are confirmed upon" has it.

## Concepts
- [ATT-CON-001] Check-in, or RSVP - The asking of a division's drivers, before a round, whether they will race it, and all that follows from it until the round's check-in is over.
- [ATT-CON-002] Call - The post in a division's check-in channel that asks for the answers, with the buttons that give them.
- [ATT-CON-003] Last notice - The post that reminds the full-time drivers who have not answered.
- [ATT-CON-004] Deadline - The moment before a round at which the answers of full-time drivers are locked and the reserves are placed.
- [ATT-CON-005] Answer - What a driver told a call: accepted, tentative or declined. A driver who was called and has given none has not answered.
- [ATT-CON-006] Record - What the module holds of a driver for a round: their answer, the seat they held, whether they raced, and what they were charged. It is opened by the call, or by the driver's first answer.
- [ATT-CON-007] Standing - Of a post, still in the channel and on the bot's record.
- [ATT-CON-008] Over - Of a round's check-in, ended, so that no call is posted for the round again.
- [ATT-CON-009] Attendance points - Points charged to a driver for not answering a call, or for not racing a round.
- [ATT-CON-010] Total - The sum of a driver's attendance points in a division over the season. It is kept as at each round.
- [ATT-CON-011] Limit - The number of attendance points at which a driver is moved to Reserve (auto-reserve) or sacked (auto-sack).
- [ATT-CON-012] Sanction - The move to Reserve or the sack a limit brings.
- [ATT-CON-013] Subject round - The round a change concerns, as [ATT-SAN-010] has it.
- [ATT-CON-014] A division's last round - Its highest-numbered round that is not cancelled, as [ATT-SAN-016] has it.
- [ATT-CON-015] Called off - Of a round, cancelled by a command. A round that ended cancelled because every session of it was entered as not held was not called off.
- [ATT-CON-016] "Job", "stop", "Retry" and "Discard" are to be understood as the core specification's "How a change is carried out" has them.

## Configuring the module
- [ATT-SET-001] Every command of this section is a league manager's.
- [ATT-SET-002] Each shall be refused while the module is off.
- [ATT-SET-003] A command given the value its setting already holds shall change nothing and shall say so.

### Channels
- [ATT-SET-004] "attendance channel rsvp" shall set a division's check-in channel, in which its calls are posted, taking the division's name and the channel.
- [ATT-SET-005] "attendance channel attendance" shall set a division's attendance channel, in which its attendance sheet is posted, taking the same.
- [ATT-SET-006] The division shall be one of the season being built or raced, a season Pending completion included. Its name shall be matched whatever its capitals.
- [ATT-SET-007] Each shall be refused, in this order: where the module is off; where no season is live; where the season has no such division; where another setting uses the channel, naming it; and where the bot lacks a permission it needs there, naming each.
- [ATT-SET-008] The bot needs of a check-in channel View Channel, Send Messages, Embed Links and Read Message History, and Attach Files where the call could be posted with a picture. The command shall refuse a channel lacking any, as the core specification's "Channels" sets out.
- [ATT-SET-009] The bot needs of an attendance channel View Channel, Send Messages and Read Message History, and Attach Files where the sheet could be posted as a picture. The command shall refuse a channel lacking any, in the same way.
- [ATT-SET-010] Both commands shall be carried out even while the change queue is stopped, so that a lost channel can be put right.
- [ATT-SET-011] Changing a check-in channel shall leave a call already posted where it stands. It can still be answered there, and is deleted from there in its turn.
- [ATT-SET-012] Changing an attendance channel shall leave the sheet standing where it is. The next sheet shall be posted in the new channel, and the earlier one then deleted from the old.

### The settings
- [ATT-SET-013] The module's eight settings shall be these, each set by the "attendance config" command of its name:

| Command | What it sets | Lowest | Default | 0 means |
|---|---|---|---|---|
| `rsvp-notice` | how many days before a round its call is posted | 1 | 5 | not allowed |
| `rsvp-last-notice` | how many hours before a round its last notice is posted | 0 | 24 | no last notice is posted |
| `rsvp-deadline` | how many hours before a round its deadline falls | 0 | 2 | the deadline is the round's scheduled start |
| `no-rsvp-penalty` | the points charged for not answering the call | 0 | 1 | nothing is charged |
| `absent-penalty` | the points charged for not racing without having accepted | 0 | 1 | nothing is charged |
| `no-show-penalty` | the points charged for not racing after having accepted | 0 | 1 | nothing is charged |
| `autosack` | the limit at which a driver is sacked | 0 | 0 | auto-sack is off |
| `autoreserve` | the limit at which a driver is moved to Reserve | 0 | 0 | auto-reserve is off |

- [ATT-SET-014] A value below its lowest shall be refused.
- [ATT-SET-015] The settings are the league's, and shall stand from one season to the next.
- [ATT-SET-016] Each shall be a change on the queue: acknowledged at once, and the acknowledgement updated with the reply.
- [ATT-SET-017] Its rules shall be judged when the command is given and again as its change starts. A setting changed, or a season confirmed, while it waited shall refuse it then, nothing being saved.
- [ATT-SET-018] "attendance config show" shall show the settings to the one who asks alone, in any season or none: the timings, the penalties and the limits, a limit or a last notice that is off being shown as disabled.

#### The timings
- [ATT-SET-019] The call shall always come before the last notice, and the last notice before the deadline: the notice in days × 24 shall be more than the last notice in hours, which shall be more than the deadline in hours. A value that would break this shall be refused.
  - [ATT-SET-020] Where the last notice is 0, the call shall still come before the deadline.
- [ATT-SET-021] The three timings shall be refused from the moment the season's placements are confirmed
  - [ATT-SET-022] until that season ends, Pending completion included.
- [ATT-SET-023] A timing shall be refused, in this order: where the module is off; where placements are confirmed; where the value is too low; and where the order of the timings would be broken.

#### The penalties
- [ATT-SET-024] A penalty may be changed at any time.
- [ATT-SET-025] A penalty changed while the season is in one of its three ongoing stages shall apply to the whole season, as "attendance sync" given each division's first round whose penalties have been approved would apply it.
  - [ATT-SET-026] Every such round of every division shall be recalculated at the new value in the same save as the value.
  - [ATT-SET-027] A cancelled division shall be left as it stands.
  - [ATT-SET-028] Each division recalculated shall have its sheet posted again for its latest such round, and the sanctions then owed applied and announced, as after a sync.
  - [ATT-SET-029] A driver the new value takes to a limit at an earlier round shall be sanctioned once, at the latest round, save as [ATT-SAN-017] has it. A sanction already applied shall never be undone by a lowered penalty.
  - [ATT-SET-030] Its sanction announcements shall stand beneath a heading as the sync's do, as [ATT-SYN-014] has it.
- [ATT-SET-031] The change shall be refused, nothing being changed, wherever the sync of a division it recalculates would be refused: while an amendment of a round's results is open in it, or where a channel the recalculation posts to cannot be used.
- [ATT-SET-032] Its sanction announcements, lineups and sheets shall stop the queue where Discord refuses them, as the sync's do.
- [ATT-SET-033] The reply shall say that the attendance was recalculated, naming the divisions, and shall report the sanctions applied and not applied as the sync does.
- [ATT-SET-034] With no season in an ongoing stage, or no round whose penalties have been approved, the value alone shall be saved.

##### Asking first
- [ATT-SET-035] A penalty command that would recalculate the season shall ask the league manager first, on a private panel with "⚖️ Change the penalty" and "Keep it". One that would save the value alone shall not ask.
- [ATT-SET-036] The panel shall open "Changing the no-show penalty to 4 recalculates the season and would sanction:", naming the penalty and the value, and shall then name each driver the new value would sanction, as [ATT-SAN-024] has it.
  - [ATT-SET-037] Where it would sanction nobody, it shall read "Changing the no-show penalty to 4 recalculates the season and would sanction nobody."
- [ATT-SET-038] A panel too long for one message shall be sent as several, the buttons on the last, nothing being cut.
- [ATT-SET-039] "⚖️ Change the penalty" shall close the panel, reading "✅ Confirmed. The outcome follows.", and carry the change out.
- [ATT-SET-040] "Keep it" shall close it, reading "↩️ Kept. Nothing was done from this confirmation.", and change nothing. A panel left to lapse shall change nothing, and shall say so and that the command is to be run again if it is still needed.
- [ATT-SET-041] The panel is advice: the change shall be judged again as it is carried out.

#### The limits
- [ATT-SET-042] Auto-sack and auto-reserve shall never both be on. Setting one to more than 0 while the other is on shall be refused, naming the command that switches the other off.
- [ATT-SET-043] A limit may be changed at any time. Changing it shall sanction nobody by itself, and post nothing: the new limit applies from the next approval, penalty change or sync that judges the division.
- [ATT-SET-044] Auto-sack shall remove a driver from every seat they hold in every division, whichever division's points brought them to the limit. A league that wants a driver moved to Reserve only where they missed rounds shall use auto-reserve.
  - [ATT-SET-045] The reply to setting it to more than 0 shall say so, and shall name auto-reserve as the setting that acts upon one division alone.
- [ATT-SET-046] Setting auto-sack is a league manager's, although sacking a driver by command is a league admin's.
- [ATT-SET-047] Auto-reserve shall move a driver from their seat to the Reserve team of the same division. It shall not act upon a driver already in the Reserve team.
  - [ATT-SET-048] In a league that runs without reserves, as the core specification's "Running without reserves" has it, a value other than 0 shall be refused.

## The check-in call

### Posting the call
- [ATT-CAL-001] As many days before each round as "rsvp-notice" sets, the bot shall post the round's call in the check-in channel of its division, asking its drivers whether they will race.
- [ATT-CAL-002] The call asks every driver holding a confirmed seat in the division, those of the Reserve team included. Posting it shall open a record for each, showing no answer.
- [ATT-CAL-003] A driver whose placement is not yet committed shall receive no call, shall not be listed on one, shall not be placed as a reserve, and shall be charged no attendance points.
- [ATT-CAL-004] A mystery round shall be called as any other.
- [ATT-CAL-005] No call shall be posted for a round whose results have begun to be entered, whose division is cancelled, whose check-in is over, or which has a call standing.
- [ATT-CAL-006] A call Discord refuses, or whose check-in channel is not set or no longer on the server, shall stop the change queue. [ATT-CAL-036] and what follows it say what is then told.
- [ATT-CAL-007] Posting a round's call shall delete no message of another round, so that the calls of two rounds close together stand side by side.

### What the call shows
- [ATT-CAL-008] The division's role shall be mentioned above the call, and notified. A division with no role recorded shall get the call alone. No other mention in the call notifies anybody.
- [ATT-CAL-009] The call shall be titled "Season N Round N — " and the name of the round's circuit, or "Mystery" for a mystery round.
- [ATT-CAL-010] It shall then show:
  - [ATT-CAL-011] "📅 Date", the round's scheduled start, shown to each reader in their own time zone;
  - [ATT-CAL-012] "📍 Location", the circuit's name, or "Mystery";
  - [ATT-CAL-013] "🏁 Event Type", the round's format; and
  - [ATT-CAL-014] "🧑‍🤝‍🧑 Driver Roster", the drivers of each team, with the answer of each beside them.
- [ATT-CAL-015] The teams shall stand in the order the core specification lists teams, the Reserve team last and marked "*(Reserve)*". Within a team, drivers shall stand by seat.
- [ATT-CAL-016] A team with nobody seated shall read "*(no drivers)*".
- [ATT-CAL-017] A league that runs without reserves shall have no Reserve heading on its calls.
- [ATT-CAL-018] Each driver shall be shown as a mention, a test driver with their test name beside it.
- [ATT-CAL-019] The answer beside a driver shall be "()" where they have not answered, "(✅)" where they accepted, "(❓)" where they are tentative and "(❌)" where they declined.
- [ATT-CAL-020] Three buttons shall stand below the call: "✅ Accept", "❓ Tentative" and "❌ Decline".
- [ATT-CAL-021] Whenever the call is drawn it shall list the division as it is then seated. A driver placed in the division after the call went out is therefore listed on it, showing no answer until they give one,
  - [ATT-CAL-022] and one who has left the division is no longer listed.
- [ATT-CAL-023] A call posted for a round that already holds answers shall show them.
- [ATT-CAL-024] A call whose picture could not be drawn, or was drawn without part of it, shall still be posted, as text or drawn without that part. The log channel shall be told, naming the division, the round and what fell back.
- [ATT-CAL-025] A call tried again after a stop shall be posted as text.

### The last notice
- [ATT-CAL-026] As many hours before the round as "rsvp-last-notice" sets, the bot shall post a last notice, reminding the full-time drivers who have not answered.
- [ATT-CAL-027] It shall be posted only where the round's call stands, and in the division's check-in channel as it is set when the notice is posted.
- [ATT-CAL-028] It shall name the drivers who have not answered team by team, in the order the core specification lists teams, and by seat within a team.
- [ATT-CAL-029] It shall name and notify only drivers who were called, hold a full-time seat and have not answered. A driver in the Reserve team shall never be named.
- [ATT-CAL-030] It shall say how long is left until the race, in a form Discord keeps current.
- [ATT-CAL-031] Where nobody is to be reminded it shall be posted all the same, asking the drivers to review their attendance, and shall notify nobody.
- [ATT-CAL-032] A notice whose moment came while the bot was running shall be posted however long the change queue takes to reach it. One whose moment came while the bot was stopped is dealt with by [ATT-RST-005].
- [ATT-CAL-033] It shall be a job of the change queue, and one Discord refuses shall stop the queue.
  - [ATT-CAL-034] So shall one whose check-in channel is not set or is no longer on the server.
- [ATT-CAL-035] A call shall have one last notice at most.

### Where a call cannot be posted
- [ATT-CAL-036] Wherever a call fails to post, by its timer, a restart, a command or an amendment, whether Discord refuses it or the connection fails, the bot shall say what is really left for the round, in the notice of the stop:
  - [ATT-CAL-037] that the earlier call still stands, and that the answers given to it count;
  - [ATT-CAL-038] that no call stands but answers to an earlier call are kept, which count if a call is posted before the deadline, and that the call is to be posted by hand with "attendance post-check-in"; or
  - [ATT-CAL-039] that there are no answers either, and that the round will count nothing against anyone until its call is posted.
- [ATT-CAL-040] Where the post timed out, it shall say that it may have landed, that the bot posts the call again on its next try, and that a second copy is to be deleted by hand.
- [ATT-CAL-041] The log line of a call that could not be posted shall give "attendance post-check-in" with the division and the round already filled in.
- [ATT-CAL-042] Where a round's deadline passes with no call standing, whether or not the bot restarts, the round shall count nothing against anyone and its check-in shall be over.
  - [ATT-CAL-043] The answers kept for it from an earlier call, and the reserves placed on them, shall be cleared, and the log channel shall be told so.
- [ATT-CAL-044] No call shall be posted for a round once its check-in is over, one that was waiting on the queue included.
- [ATT-CAL-045] A round's check-in is over once its deadline passes with no call standing, its call is given up, its posts are taken down a day after the round, or the notice of its cancellation is given.

### Taking the call down
- [ATT-CAL-046] 24 hours after a round's scheduled start, its call, its last notice and its reserve announcement shall be deleted, each from the channel it was posted in, whichever channel is set by then.
  - [ATT-CAL-047] This holds whatever has become of the season, a completed one included.
- [ATT-CAL-048] The answers recorded for a round shall be kept, whatever becomes of its messages.
- [ATT-CAL-049] A deletion Discord refuses shall stop the change queue. One a league admin discards shall be named in the log channel, for deletion by hand.
  - [ATT-CAL-050] A message already gone from Discord shall count as deleted.
- [ATT-CAL-051] The job that marks the round's check-in over shall not be discarded.
- [ATT-CAL-052] Wherever a call is taken down, its last notice and its reserve announcement shall be taken down with it.
- [ATT-CAL-053] Where Discord refuses to delete any message of a call being taken down, the log channel shall name it, for a league admin to delete by hand, unless the change that took it down names it itself.

### Posting a call by hand
- [ATT-CAL-054] "attendance post-check-in", a league manager's command, shall post the call of a round, taking the division's name and the round's number. It shall post it as the bot would have, opening the round's records with it.
- [ATT-CAL-055] It is a last resort, for a call the bot should have posted and did not. A round never called holds no records, and charges nobody.
- [ATT-CAL-056] It shall be refused, nothing being changed:
  - [ATT-CAL-057] where the module is off;
  - [ATT-CAL-058] where the season is not in one of the three ongoing stages;
  - [ATT-CAL-059] where the division or the round is not found;
  - [ATT-CAL-060] where the round is cancelled, there being no check-in to answer;
  - [ATT-CAL-061] where the round's check-in is over, saying so;
  - [ATT-CAL-062] where a call for the round is already standing, saying that amending the round is what posts a call again;
  - [ATT-CAL-063] before the moment the call falls due; and
  - [ATT-CAL-064] once the round's deadline has passed. Where the deadline is 0, that is the round's scheduled start.
- [ATT-CAL-065] The last two shall each give the moment judged against.
- [ATT-CAL-066] A round shall never carry two calls. Where the bot posts the call while the command is waiting, the command shall post nothing and shall say so.
- [ATT-CAL-067] The command shall be acknowledged as under way, and the acknowledgement updated, once the queue has run it, with whether a call stands.
- [ATT-CAL-068] The run shall be written to the log channel either way.

## Answering

### Who may answer
- [ATT-ANS-001] Only a driver holding a confirmed placement in the round's division may answer its call. Anybody else who presses one of its buttons shall be told why they may not, and nothing shall be recorded:
  - [ATT-ANS-002] one who is no driver of the league, that they are not registered as a driver; and
  - [ATT-ANS-003] one whose placement is not committed, or whose seat is in another division, that they are not a member of the division.
- [ATT-ANS-004] Who can see the channel a call is posted in is the league's to set. The bot shall not manage it.
- [ATT-ANS-005] A driver placed in the division after its call went out may answer it, and their answer shall be recorded as any other driver's is. They hold no record for the round until they do.
  - [ATT-ANS-006] Where they never answer, they shall hold no record for the round: they are not charged for not answering, the round adds nothing to their total, and they do not appear on its sheet on account of it.
  - [ATT-ANS-007] A full-time driver who has not answered by the deadline shall all the same be counted on not to race, whenever they were seated, and their seat shall be open to a reserve, as [ATT-RSV-015] has it.
- [ATT-ANS-008] An answer given on the call of a cancelled round shall be refused and not recorded.
- [ATT-ANS-009] An answer given while the module is off shall be refused, saying that nothing was recorded.

### When an answer is locked
- [ATT-ANS-010] A full-time driver may change their answer until the deadline, and not after.
- [ATT-ANS-011] A driver in the Reserve team who has not accepted may answer, and change their answer, until the round's scheduled start.
- [ATT-ANS-012] One who has accepted is locked at the deadline, as a full-time driver is, and stays locked whatever they press afterwards, however soon.
- [ATT-ANS-013] Where the deadline is 0, every driver may answer until the round's scheduled start.
- [ATT-ANS-014] An answer shall be judged by the moment it was pressed, and never by the moment it is saved. One pressed in time shall never be refused because the change queue ran late.
- [ATT-ANS-015] A reserve who accepts after the deadline shall be recorded, and shall not be placed.

### What a press does
- [ATT-ANS-016] Every press shall be acknowledged at once, to the presser alone, as under way, one after the lock included.
- [ATT-ANS-017] The acknowledgement shall then be updated with what became of it:
  - [ATT-ANS-018] "✅ Your RSVP has been updated to **✅ Accepted**.", or the answer given;
  - [ATT-ANS-019] "ℹ️ You are already marked as **✅ Accepted**.", where the driver already held that answer;
  - [ATT-ANS-020] where a lock bars it, that the deadline has passed, that they have already accepted and the deadline has passed, or that the round has started;
  - [ATT-ANS-021] that the check-in is no longer open, where the round has been cancelled or its call taken down; or
  - [ATT-ANS-022] where it could not be recorded, that it was not, that they are to tell a league manager, and that they are not to assume they are signed up for the round.
- [ATT-ANS-023] A press for the answer the driver already holds shall change nothing, however soon after another press, and shall leave the time a reserve accepted as it was.
- [ATT-ANS-024] The saving of an answer and the redrawing of the call shall be jobs of the change queue. The call shall be redrawn once for the answers that wait together.
- [ATT-ANS-025] A redraw Discord refuses shall stop the queue.
  - [ATT-ANS-026] Where a league admin discards it, the answer shall stand, the call showing the old one until it is next redrawn.
- [ATT-ANS-027] A driver shall never be told their answer was recorded where it was not.

### Looking up the answers
- [ATT-ANS-028] Every answer a driver gives shall be kept with the moment it was pressed, beside the answers before it and not in their place, so that a dispute over what was answered, and when, can be settled.
  - [ATT-ANS-029] The answers set with "attendance test rsvp" shall be kept in the same way, each at the time the form was read.
- [ATT-ANS-030] A press a lock bars, or for the answer already held, shall be kept too, with why it was refused: the deadline had passed; they had already accepted and the deadline had passed; the round had started; or it was already their answer.
  - [ATT-ANS-031] One a lock bars shall be kept with the moment it was judged against.
- [ATT-ANS-032] A press refused for any other reason shall not be kept, and nor shall one refused of a driver who holds no record for the round.
- [ATT-ANS-033] The answers kept go with the round's records: cleared with them where the call is given up, carried with them where the call is posted again, and discarded with them where the round or the driver is deleted.
- [ATT-ANS-034] "attendance answers", a league manager's command, shall list the answers of a round, taking the division's name and the round's number.
- [ATT-ANS-035] It shall be available from the confirmation of the season's placements until the season ends, Pending completion included. The answers of a completed season are not looked up.
- [ATT-ANS-036] It shall be refused while the module is off, where no such season is running, and where the division or the round is not found.
- [ATT-ANS-037] It shall list each driver who has pressed a button of the round's call, in the order of their first press, with:
  - [ATT-ANS-038] the answer standing, or that there is none, where every press of theirs was refused; and
  - [ATT-ANS-039] every press in the order it was made, with its date and time and, where it was refused, why and the moment it was judged against.
- [ATT-ANS-040] It shall then name the drivers who hold a record for the round and never pressed a button, as having never answered.
- [ATT-ANS-041] Where the round holds no records, it shall say that no check-in was recorded for it, its call never having been posted or having been given up.
- [ATT-ANS-042] The answers of a cancelled round shall be listed as any other's.
- [ATT-ANS-043] The reply shall be seen by the asker alone, and divided between messages where it is long, never inside one driver's presses.
- [ATT-ANS-044] It shall record nothing, and shall not wait on the change queue.

## Placing reserves

### At the deadline
- [ATT-RSV-001] At the deadline of a round, as many hours before it as "rsvp-deadline" sets, the reserves who have accepted shall be placed in the seats left open.
- [ATT-RSV-002] They shall be placed on the answers as they stood at the deadline, and against the seats as they stood at the deadline, however late the bot comes to it.
- [ATT-RSV-003] The deadline shall do three things, each a job of the change queue: place the reserves; lock the call; and announce who races for whom.
  - [ATT-RSV-004] The first shall not be discarded.
  - [ATT-RSV-005] Locking the call shall take its buttons away from those who may no longer answer.
- [ATT-RSV-006] The seat each driver holds in the division at the deadline shall be recorded, as [ATT-PTS-010] has it.
- [ATT-RSV-007] In a league that runs without reserves when the deadline falls, the deadline shall record the seats and lock the call, and shall place nobody and post nothing.
  - [ATT-RSV-008] A role given to the Reserve team, or taken from it, after the deadline fell shall change nothing of this, however late the bot comes to it.
  - [ATT-RSV-009] That job shall not be discarded either, and shall be named for closing the check-in.
  - [ATT-RSV-010] Full-time drivers are charged attendance points as ever.
- [ATT-RSV-011] A call deleted by hand before its deadline shall not stop it. The reserves shall be placed and announced, the log channel saying that the call was gone.

### Which seats are open
- [ATT-RSV-012] The seats of a team open to a reserve are those that are empty and those whose full-time driver has declined, is tentative or has not answered. The seat of a driver who accepted is never open.
- [ATT-RSV-013] A team shall be given no more reserves than it has seats open.
- [ATT-RSV-014] A seat held on a placement not yet committed shall count as empty.
- [ATT-RSV-015] A full-time driver placed after the call went out who has not answered shall count as an empty seat, as a driver who declined leaves one.
- [ATT-RSV-016] A team whose seats are all filled by drivers who have accepted shall be given no reserve.
- [ATT-RSV-017] The seat of a tentative driver may be given to a reserve, after every other. The tentative driver is not told.

### In what order
- [ATT-RSV-018] Teams shall be given reserves in this order:
  - [ATT-RSV-019] teams with no full-time driver seated at all;
  - [ATT-RSV-020] teams with a driver who has declined;
  - [ATT-RSV-021] teams with a driver who has not answered;
  - [ATT-RSV-022] teams with an empty seat beside at least one full-time driver;
  - [ATT-RSV-023] teams that have already been given a reserve for this round; and
  - [ATT-RSV-024] teams whose only open seat is that of a tentative driver.
- [ATT-RSV-025] A team of the first four shall fall to the fifth as soon as it is given a reserve, so that none is given a second while another still needs one.
- [ATT-RSV-026] Between teams level in that order:
  - [ATT-RSV-027] the one lowest in the division's Constructors' Championship comes first, a team with no standing yet, as before the first round of a season, coming after every team that has one; and
  - [ATT-RSV-028] then by the team's name, in alphabetical order.
- [ATT-RSV-029] Reserves shall be placed in the order in which they accepted, the first to accept being the first placed.
  - [ATT-RSV-030] The time of a reserve who accepts again, after another answer, is that of the last acceptance.
- [ATT-RSV-031] A reserve who accepted and for whom no seat is left is on standby.

### The announcement
- [ATT-RSV-032] The placings shall be announced in the division's check-in channel, as it is set then, mentioning each reserve who accepted:
  - [ATT-RSV-033] one who was placed, with the team they race for; and
  - [ATT-RSV-034] one on standby, with that, so that they are ready to race should somebody not turn up.
- [ATT-RSV-035] It shall name each team still short once the reserves are placed: one with more seats empty, declined or not answered for than reserves placed in it. A tentative driver leaves no team short.
- [ATT-RSV-036] Where no reserve accepted, it shall say that none was placed and name the teams still short, or, where none is, that every seat is filled.
- [ATT-RSV-037] It shall notify the reserves it names and nobody else.
- [ATT-RSV-038] The reserves shall be named in the order of their seats in the Reserve team.
- [ATT-RSV-039] A reserve is named with the team placed for them against the seats at the deadline, whatever has become of a seat since.
- [ATT-RSV-040] An announcement Discord refuses shall stop the queue. One a league admin discards shall be named, and shall not be posted again; the placings stand.

## Changes to a round
- [ATT-CHG-001] Where a round is amended while the module is on, its call, last notice and deadline shall be cancelled and armed again for the round as it then stands.
  - [ATT-CHG-002] Only an amendment, "round rearm" and "season rearm" arm them again. A round whose check-in is not armed asks nobody whether they are racing, places no reserves and charges nobody.
- [ATT-CHG-003] Each of the three shall be judged by one question: would it have been posted already, had the round always stood as it now does?
  - [ATT-CHG-004] Where it would not, it shall be armed for its new moment.
  - [ATT-CHG-005] Where it would, its moment shall not be honoured late and nothing shall be posted in its place, the call excepted, as the table below has it.
- [ATT-CHG-006] What becomes of the check-in shall depend on where the round, as amended, leaves it:

| Under the amended round | The round is moved | Only its circuit or format is corrected |
|---|---|---|
| The call's moment is still ahead | Allowed. A call standing is taken down, and the call is posted at its new moment. | Allowed. The call is posted at its moment, showing the correction. |
| The call's moment has passed; the last notice is ahead and has not been posted | Allowed. The call is posted at once where none stands, and posted again at once where one does. | Allowed, with the same result. |
| The last notice's moment has passed, or it has been posted; the deadline is ahead | Refused. | Allowed. The call is posted at once where none stands, and posted again at once where one does. |
| The deadline has passed | Refused. | Allowed. Nothing is posted and nothing is taken down. Every answer stays, and so does every reserve placed. |

- [ATT-CHG-007] Where the last notice is set to 0 the round has none, and only the call and the deadline shall be judged.
- [ATT-CHG-008] A round moved so far that its call's moment is ahead again shall be allowed even after its last notice has been posted.
- [ATT-CHG-009] A refusal shall say why, and the remedy:
  - [ATT-CHG-010] where the last notice's moment has passed, to move the round further out or to shorten the last notice;
  - [ATT-CHG-011] where the last notice has been posted, to move the round far enough out that its call is still to come, a shorter last notice being no remedy; and
  - [ATT-CHG-012] where the deadline has passed, to move the round further out or to shorten the deadline.
- [ATT-CHG-013] The confirmation of the amendment shall say whether the call will be posted at once, or posted again at once keeping every answer.

### The answers and the reserves
- [ATT-CHG-014] Where a call is posted again at once, every answer already recorded shall be carried over, and drivers may change them as usual until the deadline.
  - [ATT-CHG-015] A driver of the division with no answer recorded shall be recorded as not having answered.
  - [ATT-CHG-016] An answer recorded for a driver no longer of the division shall be discarded.
- [ATT-CHG-017] Where a call is taken down to be posted afresh later, the answers given to it shall be kept, shown on the call when it is posted, and count.
- [ATT-CHG-018] Where a call is posted again, or taken down to be posted later, the reserves already placed for the round shall be placed afresh at its new deadline.

### Posting the call again
- [ATT-CHG-019] A call posted again shall carry what changed, the circuit, the format and the moment being named on it.
- [ATT-CHG-020] Taking the old call down and posting the new shall each be a job of the change queue. A message Discord refuses to delete shall stop the queue, and so shall a call it refuses, or one whose check-in channel is not set or is gone. A stopped post shall be tried again whole.
- [ATT-CHG-021] Where the earlier call still stands, it shall be taken down only once the call that replaces it has been posted.
- [ATT-CHG-022] Where posting it again fails, the earlier call shall stand, with its answers, which count, those of drivers no longer of the division excepted. The log channel and the notice of the stop shall say so.
- [ATT-CHG-023] Where the earlier call cannot be seen either, its message deleted or its channel gone, what is left of it shall be deleted or named and its answers kept, which count if a call is posted before the deadline. The log channel and the amendment's reply shall say that no call can be seen and that it is to be posted by hand with "attendance post-check-in", and never that the call was kept.
- [ATT-CHG-024] Where a league admin discards the post, the amendment's reply shall say what is left for the round, the earlier call with its answers or none that can be seen, and that the call is to be posted by hand with "attendance post-check-in".
  - [ATT-CHG-025] The reply shall likewise name anything else of the check-in a discard left undone: buttons not taken off, an announcement not posted, or a message to be deleted by hand, with its link.

### An amendment that waited
- [ATT-CHG-026] Whether the call is to be posted shall be judged as the job that posts it runs. A round armed again, by an amendment or by command, after its change waited or stood stopped shall have what fell due meanwhile made good, as a restart does, under test mode too:
  - [ATT-CHG-027] a call whose moment has passed shall be posted, where none stands and the deadline is still ahead;
  - [ATT-CHG-028] where the deadline has passed with no call standing, none shall be posted: the round's check-in shall be closed, the log channel told, and the answers and the reserves placed that an amendment left behind cleared, so that the round counts nothing against anyone;
  - [ATT-CHG-029] a deadline that passed with the call standing shall be carried out; and
  - [ATT-CHG-030] a check-in due to be taken down a day after its round shall be taken down.
- [ATT-CHG-031] A call shall be posted only where none has been since the amendment took the old one down, or since the round was armed again, and where the check-in is not over. None shall be given up while one stands, one whose taking down was discarded included, or once the check-in is over.

## Cancellations
- [ATT-CAN-001] What this section asks shall be done only while the module is on.

### The notice
- [ATT-CAN-002] Where a round, a division or a season is cancelled, the bot shall post, in the check-in channel of each division told, a notice that it has been cancelled and that there is no check-in, or no further check-in, to answer.
  - [ATT-CAN-003] A round's shall also say that nobody is charged for it.
- [ATT-CAN-004] The notice of a division or a season shall mention the division's role and notify it. It is the one notification such a cancellation carries.
- [ATT-CAN-005] The notice of a round shall be posted silently, mentioning nobody.
- [ATT-CAN-006] A notice Discord refuses, or whose channel is set but no longer on the server, shall stop the change queue until it is retried or discarded.
- [ATT-CAN-007] The notice of a round shall be deleted 24 hours after the round's scheduled start, as its call would have been. The notice of a cancelled division or season shall stay.
  - [ATT-CAN-008] Where the module or test mode is switched off, or a season ends under test mode, before then, it shall be deleted at once.

### A round called off
- [ATT-CAN-009] Where the round's call stands, the notice shall be posted at once and the call taken down.
- [ATT-CAN-010] Where no call stands, the notice shall be posted at the moment the call would have been, in its place, while the deadline is ahead.
  - [ATT-CAN-011] Where that moment has already passed, the notice shall be posted at once, while the deadline is ahead.
  - [ATT-CAN-012] Once the deadline has passed, it shall not be posted at all, and the round's check-in shall be closed.
- [ATT-CAN-013] A notice due while the bot was stopped shall be posted late on the same terms.
- [ATT-CAN-014] Once the notice is given the round's check-in is over, and its call's moment shall bring nothing.
- [ATT-CAN-015] A notice posted at the call's moment that finds no check-in channel set, or that a league admin discards, shall be named in the log channel alone. One posted with the cancellation shall be named in the command's reply as well. Where the channel is not set, the command that sets it shall be given.

### Every session entered as not held
- [ATT-CAN-016] A round that ends cancelled because every session of it was entered as not held shall have its notice posted as it ends, in the same words.
- [ATT-CAN-017] Its call, its last notice and its reserve announcement shall stay until 24 hours after its scheduled start, unless its division or season is cancelled first. An answer given on the call meanwhile shall be refused.
- [ATT-CAN-018] The round shall add nothing to any total.

### Taking the calls down
- [ATT-CAN-019] The call of each round a cancellation calls off shall be taken down after the notice, with its last notice and its reserve announcement, whether or not the notice could be posted.
- [ATT-CAN-020] The answers recorded for the round shall be kept.
- [ATT-CAN-021] A message Discord refuses to delete shall stop the queue until it is retried. One a league admin discards shall be named to them, to be deleted by hand.
- [ATT-CAN-022] Where a division or a season is cancelled, the call still standing of a round already raced, or of one that ended cancelled because every session of it was entered as not held, shall be taken down in the same way, without waiting out its 24 hours.
  - [ATT-CAN-023] Its answers shall be kept and its check-in be over.
  - [ATT-CAN-024] One left standing because its taking down was discarded when its own round was cancelled shall not be tried again, and stays to be deleted by hand.

### The record of the check-in
- [ATT-CAN-025] The check-in of each round a cancellation calls off, and of one that ends cancelled because every session of it was entered as not held, shall be written to the log channel beneath the entry of the cancellation or of the round's ending. It shall be read before the round's call is taken down.
  - [ATT-CAN-026] It shall name every driver it recorded, grouped by accepted, tentative, declined and no answer and, where the reserves have been placed, each reserve with the team they were sent to or that they were on standby.
  - [ATT-CAN-027] A round whose call was never posted shall not be written,
  - [ATT-CAN-028] and nor shall one already raced when its division or season is cancelled.

### The sheet
- [ATT-CAN-029] Where a round, a division or a season is cancelled, and where a round ends cancelled because every session of it was entered as not held, the attendance sheet of each division told that has one standing shall be posted again:
  - [ATT-CAN-030] for its latest round scored; or
  - [ATT-CAN-031] where none has been, as the opening sheet, listing the drivers seated full-time when it is posted, on no attendance points.
- [ATT-CAN-032] Either shall show every cancelled round as cancelled, as a picture or as text.
- [ATT-CAN-033] It shall be posted at once with the cancellation, after the division's notice where that is posted at once, and shall never wait for a notice that waits for its call's moment.
- [ATT-CAN-034] The earlier sheet shall be deleted once the new one stands.
- [ATT-CAN-035] Where no attendance channel is set, or Discord refuses it, the sheet shall stop the queue, the notice of the stop naming, for a channel not set, the command that sets one. A retry shall post the text.
- [ATT-CAN-036] One a league admin discards shall be named in the reply and the log channel, with what puts it right:
  - [ATT-CAN-037] "attendance sync", while the season is being raced;
  - [ATT-CAN-038] amending the round again, while the season is Pending completion; or
  - [ATT-CAN-039] nothing, the earlier sheet standing, under a season's cancellation and for an opening sheet.
- [ATT-CAN-040] The deletion of an earlier sheet a league admin discards shall be named, and so shall a part of the new sheet left standing, with its channel and its messages, each to be deleted by hand.

## Attendance and points

### Who attended
- [ATT-PTS-001] A driver listed in any session of a round has attended it,
  - [ATT-PTS-002] whatever the outcome given them: one who did not start, did not finish or was disqualified has attended.
- [ATT-PTS-003] Attendance shall be recorded, and points charged, in the save that approves the round's penalty review, and not before, so that no driver is sanctioned for having been left out of the results by mistake.
- [ATT-PTS-004] Three things shall record it again from the round's results, and may set a driver recorded as attending back to absent:
  - [ATT-PTS-005] "attendance sync";
  - [ATT-PTS-006] an amendment of the round's results, a driver it removes from them not having attended; and
  - [ATT-PTS-007] a penalty changed while the season is being raced.
- [ATT-PTS-008] A cancelled round shall charge nobody.
- [ATT-PTS-009] A round that holds no records, its call never having been posted or having been given up, shall charge nobody.

### Who is charged
- [ATT-PTS-010] A round shall charge each driver by the seat they held for it, and not by the one they hold now: the seat recorded as their record was opened, taken again as the seats stood at the deadline, and standing from then on.
  - [ATT-PTS-011] A driver in a full-time seat shall be charged as set out below.
  - [ATT-PTS-012] A driver in the Reserve team shall be charged only where they accepted and were placed for the round,
    - [ATT-PTS-013] and then only the no-show penalty, where they did not race.
  - [ATT-PTS-014] A driver who holds no seat in the division by the deadline shall keep their record and their answers, and shall not be charged.
  - [ATT-PTS-015] A driver full-time at the deadline and moved or sacked before the race shall be charged as full-time.
- [ATT-PTS-016] Recalculating a round shall charge the same drivers in the same way. One moved to Reserve, sacked or moved out of the division since shall have the round corrected with the rest, their pardons included, and one promoted since shall not be charged for a round they sat out as a reserve.
- [ATT-PTS-017] Attendance points shall be counted apart in each division a driver races in.

### What is charged
- [ATT-PTS-018] A driver in a full-time seat shall be charged:

| | Attended | Did not attend |
|---|---|---|
| Did not answer | the no-RSVP penalty | the no-RSVP penalty and the absent penalty |
| Accepted | nothing | the no-show penalty |
| Tentative or declined | nothing | the absent penalty |

- [ATT-PTS-019] What a pardon waives shall not be charged, as [ATT-PAR-001] has it.
- [ATT-PTS-020] A round shall never charge less than nothing.
- [ATT-PTS-021] A round shall be charged at the penalties set when it is scored.

### Totals
- [ATT-PTS-022] The total recorded for a round shall be the driver's total as at that round: the points of every earlier round of the division whose penalties have been approved, and that round's own. It is not the season's, so that a figure that looks wrong can be traced round by round.
- [ATT-PTS-023] Recalculating a round shall carry the new totals through every later round of the division whose penalties have been approved.
- [ATT-PTS-024] A round approved after a later one shall count in the later round's total, and a driver it brings to a limit shall be judged as [ATT-SAN-010] has it.
- [ATT-PTS-025] A driver with no total recorded at a round has their latest up to it, whether or not they raced it.
- [ATT-PTS-026] A division's current total stands at its latest round whose penalties have been approved.

### A total set at a return
- [ATT-PTS-027] A driver sacked by auto-sack, and seated again in the division the sack came through, shall have their total there set to the lower of what the sheet shows and one less than the auto-sack limit then set.
  - [ATT-PTS-028] A driver moved to Reserve by auto-reserve, and given a full-time seat again in that division, shall have theirs set in the same way against the auto-reserve limit.
- [ATT-PTS-029] It shall be set by the placement that seats them again: a confirmation of placements, a seat confirmed at once, or a move into the division.
- [ATT-PTS-030] The points of every round raced before that placement shall count within that figure and never take the driver past it, whether the round was approved before it or after. A round counts as raced once its moment has passed or its results have begun to be entered.
- [ATT-PTS-031] Only rounds raced after it shall add to it.
- [ATT-PTS-032] Recalculating an earlier round shall score the total again within that figure.
- [ATT-PTS-033] Nothing shall be set for a driver sacked by command, for one seated again in another division only, or where the limit is off at that moment.
- [ATT-PTS-034] A second return shall never raise a figure set by an earlier one.
- [ATT-PTS-035] The change shall be recorded in the audit and stated in the placement's log line.
  - [ATT-PTS-036] It shall post nothing of its own. The next sheet shows it.

## Pardons
- [ATT-PAR-001] A pardon waives one of the three penalties a round would charge a driver. The driver shall not be charged that penalty,
  - [ATT-PAR-002] and shall be charged any other they owe.
- [ATT-PAR-003] There are three kinds, each judged against the driver's answer and the round's results as they stand:
  - [ATT-PAR-004] "No-RSVP", for a driver who never answered the call;
  - [ATT-PAR-005] "Absence", for one who did not accept and did not race; and
  - [ATT-PAR-006] "No-show", for one who accepted and did not race.
- [ATT-PAR-007] A driver may be given more than one for a round, so that not answering and not racing may both be waived.
  - [ATT-PAR-008] The same kind shall not be given to a driver twice.
- [ATT-PAR-009] A pardon's kind and a driver's answer shall reach a manager only by these names and by "accepted", "tentative", "declined" and "no answer", never by a code of the bot's own.
- [ATT-PAR-010] Who may give a pardon to whom, themselves included, is the results module specification's to say.

### Giving one
- [ATT-PAR-011] "Attendance Pardon", on the prompt of a round's penalty review, shall open a form at once, asking for the driver, the kind of pardon and the justification. The appeals review shall offer none.
  - [ATT-PAR-012] A round whose check-in holds no records shall open no form. The press shall be refused, saying so, and recorded.
- [ATT-PAR-013] The driver shall be chosen from a list of the drivers the round's check-in holds a record of, by name and in the order of names, a test driver by their test name.
  - [ATT-PAR-014] Where there are more than 25, the driver shall be typed instead: an account name, a test driver's test name, or a mention of any account the driver has held.
  - [ATT-PAR-015] A typed user ID, a name that matches nobody and a name that matches more than one driver shall be refused, the last asking for a mention instead.
- [ATT-PAR-016] The kind shall be chosen from a list of the three.
- [ATT-PAR-017] The justification shall be shown only in the log channel.
  - [ATT-PAR-018] It is required, and may be up to 300 characters long.
  - [ATT-PAR-019] One holding a role mention, "@everyone" or "@here", in any case, an emoji, or Discord markup shall be refused, saying why. A mention of a driver may stand.
- [ATT-PAR-020] A pardon that does not fit the driver's answer or the round's results, or that is already staged for that driver, shall be refused, naming the driver, the pardon and why.

### Until the review is approved
- [ATT-PAR-021] Staged pardons shall be shown with the staged penalties, on the review's prompt and on its approval message. A review that holds nothing but pardons is approved through that message, and approving it grants them.
- [ATT-PAR-022] Each staged pardon shall carry its own button removing it, until the penalty review is approved.
- [ATT-PAR-023] Giving the round's results again shall discard the staged pardons with the staged penalties, and the log channel shall name both.
- [ATT-PAR-024] Once the penalty review is approved, no pardon shall be given for the round, save by amending it.

### Amending a round
- [ATT-PAR-025] The report stage of an amendment shall show the pardons the round already carries. Each may be kept or removed, changed by removing it and giving another, and further ones may be given, on the same terms, in that stage alone.
- [ATT-PAR-026] Once the amendment is approved the round shall carry exactly the pardons that stage held. One removed in it shall be removed from the round.
- [ATT-PAR-027] A pardon kept shall keep who gave it and when.

## The attendance sheet
- [ATT-SHT-001] The attendance sheet of a division lists its drivers with their totals, in the division's attendance channel. A division has one sheet standing at a time, save as [ATT-SHT-042] has it.

### Who is on it
- [ATT-SHT-002] The sheet shall list every driver seated full-time in the division, and every driver with a total recorded in it this season, whether or not they still hold a seat.
  - [ATT-SHT-003] A driver of the Reserve team shall be listed from the round they were first placed for, and shall stay listed.
  - [ATT-SHT-004] A driver who left the division before any round of theirs was scored shall not be listed.
- [ATT-SHT-005] Drivers shall be listed from most attendance points to least.
- [ATT-SHT-006] Drivers level on points shall be ordered by team, then by name, then by their Discord user ID,
  - [ATT-SHT-007] teams standing in alphabetical order, whatever their capitals, with the Reserve team after them and drivers who hold no seat after that.
- [ATT-SHT-008] Wherever the sheet orders drivers by name, it shall order them by the name the pictures draw for them, so that the text and the picture agree. A driver the server does not show, a test driver or one who has left, shall be ordered by the name the bot holds for them.

### The marks
- [ATT-SHT-009] The sheet shall mark every driver against whom a sanction still stands, by its kind, on every sheet of the division, the final sheet included. The mark is "Moved to Reserve" or "Sacked".
- [ATT-SHT-010] "Moved to Reserve" shall stand for a driver whom auto-reserve moved to the Reserve team of this division, until they hold a full-time seat in it again.
- [ATT-SHT-011] "Sacked" shall stand for a driver whom auto-sack removed from every seat, through any division of the season, until they hold any seat in this division again, one in the Reserve team included.
  - [ATT-SHT-012] Only a seat in the division of the sheet clears that sheet's mark.
- [ATT-SHT-013] A driver moved to Reserve and then sacked shall be marked "Sacked" while they hold no seat in the division, and "Moved to Reserve" once they are seated in its Reserve team, until they hold a full-time seat in it.
- [ATT-SHT-014] The marks shall be judged on the seats held as the sheet is posted, a placement not yet committed being no seat.
- [ATT-SHT-015] A driver moved or sacked by command shall carry no mark of it. One sanctioned, seated again and then removed by command shows the mark of the sanction again.
- [ATT-SHT-016] As a picture, the sheet shall also mark a driver whose total has reached the limit, as the image module specification has it, one who reached it at the division's last round and is not sanctioned included.

### As text
- [ATT-SHT-017] As text the sheet shall be headed "Attendance Standings".
- [ATT-SHT-018] It shall give one driver to a line, as "@driver — 3 attendance points",
  - [ATT-SHT-019] a test driver with their test name, and the mark, where they carry one, at the end of the line.
- [ATT-SHT-020] It shall close with the line of the limit that is on:
  - [ATT-SHT-021] "Drivers who reach N points will be moved to reserve."; or
  - [ATT-SHT-022] "Drivers who reach N points will be removed from all driving roles in all divisions."
  - [ATT-SHT-023] Where neither is on, it shall close with neither.
- [ATT-SHT-024] As text it notifies the drivers it lists. As a picture it carries no text and notifies nobody.

### When it is posted
- [ATT-SHT-025] Once a round's penalty review is approved, the sheet shall be posted with the updated totals.
- [ATT-SHT-026] The sheet that follows a penalty review, the approval of an amendment or a change to a season's points shall be a job of the change queue, posted after the verdicts, where there are any, and before the results and the standings.
  - [ATT-SHT-027] The sanctions come after it, so a sheet that stops the queue holds them back until it is posted or discarded. They are delayed, and never passed over.
  - [ATT-SHT-028] Where a sanction is then applied, the sheet shall be posted again after it, carrying the mark.
- [ATT-SHT-029] A recalculation shall post the sheet of the division's latest round whose penalties have been approved, and not of the round it was asked for.
  - [ATT-SHT-030] So shall the amendment of a round's results, which recalculates the round's attendance with the pardons it then carries.
- [ATT-SHT-031] The sheet of every other division a sacked driver sat in shall be posted again too,
  - [ATT-SHT-032] save one that has no round scored, whose opening sheet is left as it stands.
- [ATT-SHT-033] The earlier sheet shall be deleted once the new one is posted, by a job of its own. A deletion Discord refuses shall stop the queue, and one a league admin discards shall be named, for deletion by hand.
- [ATT-SHT-034] A sheet a league admin discards shall be named in the log channel and in the reply to the change that asked for it, with the "attendance sync" command, naming the division where it is another's.

#### The opening sheet
- [ATT-SHT-035] When a season's placements are first confirmed, each division shall be posted an opening sheet, listing every driver seated full-time in it on no attendance points.
  - [ATT-SHT-036] It shall be ordered by the name of the team, and by the name of the driver within a team.
  - [ATT-SHT-037] As text it shall be headed "Attendance — Opening Classification".
- [ATT-SHT-038] The sheet of the first round scored shall replace it.
- [ATT-SHT-039] It shall not keep the placements from being confirmed, and one division's shall not keep back another's. Each is a job of the queue: one Discord refuses stops the queue, and one a league admin discards shall be named by the confirmation.

#### The final sheet
- [ATT-SHT-040] When a season is completed, each division shall be posted a final sheet, holding the record as it stands at its latest round scored.
  - [ATT-SHT-041] As text it shall be headed "Attendance — Final Classification".
- [ATT-SHT-042] It shall be posted beside the sheet of the last round, and both shall stand.
- [ATT-SHT-043] A cancelled division shall have none,
  - [ATT-SHT-044] and neither shall one with no round scored.
- [ATT-SHT-045] It shall not keep the season from being completed, and one division's shall not keep back another's. Each is a job of the queue: one Discord refuses stops the queue, and one a league admin discards shall be named in the completion's reply and in the log channel.
- [ATT-SHT-046] Neither sheet is about a round, so a cancelled round shall keep neither from being posted.

#### Where it cannot be drawn or read
- [ATT-SHT-047] A sheet whose picture could not be drawn, or was drawn without part of it, shall still be posted, as text or drawn without that part. The log channel shall be told, naming the division and what fell back.
- [ATT-SHT-048] A sheet whose rounds or whose division's seats cannot be read shall not be posted at all. The sheet standing shall be left as it is, and the job shall stop the queue.

## Sanctions

### Reaching a limit
- [ATT-SAN-001] A driver reaches a limit when their total is equal to it or above it.
- [ATT-SAN-002] A driver holding a full-time seat who reaches the auto-reserve limit shall be moved to the Reserve team of the same division, as the command moving a driver moves them.
- [ATT-SAN-003] A driver holding a confirmed seat in the division who reaches the auto-sack limit shall be sacked: removed from every seat in every division, full-time or Reserve, and from the driver role with them.
  - [ATT-SAN-004] A placement not yet committed is no seat, and is not judged.
- [ATT-SAN-005] A driver in the Reserve team shall be sacked as any other is, and shall lose the Reserve team's role with the seat.
  - [ATT-SAN-006] So shall one auto-reserve moved there whose total stands at an auto-sack limit set afterwards, though they earned no further point.
- [ATT-SAN-007] The total judged is the driver's latest, so that a driver who sat out the round judged is sanctioned as if they had raced it.
- [ATT-SAN-008] Every driver who has reached a limit shall be judged, whatever befell the driver before them.
- [ATT-SAN-009] The bot shall be recorded as the one who made the move or the sack.

### At which round
- [ATT-SAN-010] The sanctions shall be judged at the round the change concerns, its subject round:
  - [ATT-SAN-011] the round a penalty review approves;
  - [ATT-SAN-012] the round an amendment corrects;
  - [ATT-SAN-013] the round "attendance sync" names;
  - [ATT-SAN-014] for a changed penalty, each division's first round recalculated; and
  - [ATT-SAN-015] for a change to a season's points, the division's latest round.
- [ATT-SAN-016] A division's last round is its highest-numbered round that is not cancelled. Where every later round is cancelled, a round is the last.
- [ATT-SAN-017] Where the subject round is the division's last round, nobody shall be sanctioned, a driver who had already reached a limit before it included. This holds for auto-sack even where the driver races on in another division.
- [ATT-SAN-018] Where it is an earlier one, a driver shall be sanctioned where their total reaches the limit at the latest approved round that is not the last, a driver whose sanction was discarded before included.
  - [ATT-SAN-019] A correction to an earlier round made after the last round is approved shall therefore still sanction, and a driver who first reaches the limit at the last round never shall be sanctioned.
- [ATT-SAN-020] A sanction shall be applied and announced now, at that latest round, and not at the round where the limit would first have been reached.
- [ATT-SAN-021] A correction shall never undo a sanction already applied.

### Warning of them
- [ATT-SAN-022] Every approval that can sanction shall first say whom it will. After its pardons or its corrections staged, the penalty review's prompt and approval message, and the appeals' prompt of an amendment, shall carry a warning headed "Attendance limits reached on approval (N):", with a line for each driver the approval will bring to a limit.
- [ATT-SAN-023] It shall count the pardons staged and, on an amendment, the corrected results.
- [ATT-SAN-024] Each line shall name the driver, their points, the limit and the sanction, as in "@driver — 7 points, limit 6: approving moves them to Reserve." or "approving sacks them from every seat in every division."
  - [ATT-SAN-025] On the panel of a penalty it shall read "the change" for "approving", and a move to Reserve shall name the division.
- [ATT-SAN-026] At a division's last round it shall say instead that no sanction applies, this being the division's last round.
- [ATT-SAN-027] It shall not name a driver who will not be sanctioned: one in the Reserve team where auto-reserve is concerned, one no longer signed up, or one whose placement is not committed.
- [ATT-SAN-028] Nothing shall be added where the module is off, no limit is on or nobody reaches one, nor in the report stage of an amendment, which sanctions nobody.
- [ATT-SAN-029] The panel of "results amend review" shall carry the same warning of a change to a season's points, one for each division, its heading naming the division: "Attendance limits reached on approval in Pro (N):".
- [ATT-SAN-030] The warning is advice, so that a pardon may be given first. The approval shall judge again as it is carried out.

### Carrying them out
- [ATT-SAN-031] After a penalty review, the approval of an amendment or a change to a season's points, each driver's sanction shall be a job of its own on the change queue, and so shall the change of their roles and the announcement.
  - [ATT-SAN-032] A move to Reserve shall first be checked by a job of its own: that the division has a Reserve team, and that the team can take the driver.
  - [ATT-SAN-033] A test driver holds no roles, and has none changed.
- [ATT-SAN-034] A sanction that does not apply, or whose roles Discord refuses to change, shall stop the queue until it is retried or discarded, and the drivers after it shall wait.
  - [ATT-SAN-035] A division with no Reserve team stops it for each driver owed a move, and none is passed over in silence.
  - [ATT-SAN-036] While the bot still tries it, the notice of the stop shall name the driver, the sanction and the reason, and no "attendance sync" command, a sync applying what the retry would.
- [ATT-SAN-037] A retry shall apply only what is still owed. A driver already sacked shall never be sacked again, nor one already moved to Reserve moved again.
- [ATT-SAN-038] Where a role change stopped the queue, the sanction is already saved. A retry shall change the roles and post the announcement.
  - [ATT-SAN-039] The roles shall be changed even where the module has been switched off meanwhile.
  - [ATT-SAN-040] A driver who has left the server shall be passed over. One the bot cannot fetch for another reason, or a role that is gone from the server, shall stop the queue.
- [ATT-SAN-041] The lineup of every division the sanction touched shall be posted again.

#### Where one is discarded
- [ATT-SAN-042] A sanction a league admin discards shall go unapplied, and the others shall go ahead.
- [ATT-SAN-043] The log channel and the reply to the approval shall name the driver and the sanction, with the "attendance sync" command that applies what is owed, naming the subject round.
  - [ATT-SAN-044] Where the season is Pending completion, they shall name amending the round again instead, the sync being refused.
- [ATT-SAN-045] One whose role change was discarded is applied. It shall be named as applied, with the roles still to take from the driver and to give them by hand, notifying nobody. Its announcement shall still be posted, and no sync named for it.
- [ATT-SAN-046] One whose announcement was discarded shall be named as applied and not announced.
- [ATT-SAN-047] A lineup that was discarded shall be named, as one to be posted with the next change to that division's drivers.
- [ATT-SAN-048] Where any sanction did not apply or could not be announced, the approval shall be written to the log channel as `Incomplete`, and its reply shall no longer read as a plain success.
- [ATT-SAN-049] Where the job that works out who is owed a sanction is discarded, it shall be named in the same way, with the "attendance sync" command.

#### Where the record is wrong
- [ATT-SAN-050] No sanction shall be applied on a round whose attendance could not be recorded or whose points could not be charged. After a penalty review these are saved with the penalties, so that where they fail the approval fails whole.
- [ATT-SAN-051] A post that fails does not make the record wrong. It shall delay the sanctions behind it, and shall not pass them over.

### The announcement
- [ATT-SAN-052] Each sanction shall be announced once, in the verdicts channel of the division whose points brought it, notifying the driver. No other division a sack reaches is told.
  - [ATT-SAN-053] After an approval it shall stand beneath the heading of the round approved. After a sync or a changed penalty, it shall stand beneath that of the latest round recalculated.
- [ATT-SAN-054] A move to Reserve shall be titled "Moved to Reserve", described as "Moved to Reserve due to accumulation of attendance points." and read: "<driver> has reached the N attendance point limit in order to be removed from their full-time seat. Therefore, they have been demoted to a reserve driver effective immediately, and their current full-time seat will be offered to another driver."
- [ATT-SAN-055] A sack shall be titled "Sacked", described as "Sacked due to accumulation of attendance points." and read: "<driver> has reached the N attendance point limit in order to be removed from their full-time seat. Therefore, they have been removed from all driving seats effective immediately, and their current full-time seat will be offered to another driver."
- [ATT-SAN-056] The sack of a driver in the Reserve team of that division, one full-time elsewhere included, shall read instead: "<driver> has reached the N attendance point limit in order to be removed from all driving seats. Therefore, they have been removed from all driving seats effective immediately."

## Resynchronising attendance
- [ATT-SYN-001] "attendance sync", a league manager's command, shall recalculate a division's attendance from a round onwards, taking the division's name and the round's number.
- [ATT-SYN-002] It shall be refused, nothing being changed:
  - [ATT-SYN-003] where the module is off;
  - [ATT-SYN-004] where the season is not in one of the three ongoing stages;
  - [ATT-SYN-005] where the division or the round is not found;
  - [ATT-SYN-006] while a round of the division has an amendment of its results open, naming that round and its channel;
  - [ATT-SYN-007] where the round's penalties have not been approved; and
  - [ATT-SYN-008] where a channel the recalculation posts to cannot be used: an attendance channel or a verdicts channel no longer on the server, or lacking a permission the bot needs there.
- [ATT-SYN-009] It shall be a change on the queue: acknowledged at once, naming what it does, and the acknowledgement updated with its reply.
- [ATT-SYN-010] It shall recalculate, from their results, every round of the division from the one given onwards whose penalties have been approved, and apply the sanctions owed, in one save that lands whole or not at all.
  - [ATT-SYN-011] Rounds before the one given shall be left alone.
  - [ATT-SYN-012] The sanctions shall be judged as [ATT-SAN-010] has it. A sync given the division's last round applies none.
- [ATT-SYN-013] It shall then post, each a job of its own: the heading over the sanctions applied; the announcement of each; each lineup a sanction touched; the sheet of the latest of those rounds; and the sheet of each other division a sack reached.
  - [ATT-SYN-014] The heading shall be posted only where the round's own does not stand last in the division's verdicts channel.
  - [ATT-SYN-015] Any of them that Discord refuses shall stop the queue.
  - [ATT-SYN-016] Once the save is made, a stop, a restart or a Retry shall finish the posts and never repeat the save.
- [ATT-SYN-017] It shall be safe to run again: a sanction already applied shall be neither applied nor announced a second time.
- [ATT-SYN-018] A sanction that cannot be applied shall be named, and shall stop neither the others, nor the recalculation, nor the queue.
  - [ATT-SYN-019] One whose roles Discord refuses to change stays applied, the refusal being noted in the host's log.
- [ATT-SYN-020] The reply shall say that the attendance was recalculated, naming the division and the round, and shall list the sanctions applied, or say that none was owed, and any still not applied, each with its reason.
- [ATT-SYN-021] The run shall be written to the log channel in one entry: the division, the round and how many sanctions were applied and, where any did not apply, each driver, sanction and reason, with the "attendance sync" command that finishes the job.

## What is recorded
- [ATT-LOG-001] What is recorded, and in what words, is the core specification's "The record of what changed" to say. This section says what the module's own acts leave behind. An audit entry gives who made the change and, where a value changed, the old value and the new.

| What is done | In the log channel | In the audit |
|---|---|---|
| The module is switched on | naming each channel to be set again | yes, with one for each channel cleared |
| The module is switched off | yes; and then "Check-in calls withdrawn", as [ATT-LOG-002] has it | yes |
| A division's check-in or attendance channel is set | naming the division, the channel and the one it replaced | yes |
| A setting is changed | naming the new value and the old | yes |
| A penalty is changed and the season recalculated | the same, with the divisions recalculated and the sanctions applied and not applied | yes, and for each sanction |
| A driver presses a button of a call | naming the round, the division, the answer and the one it replaced, or why it was refused | no |
| A call is posted when it is due | nothing, unless its picture fell back | no |
| A call is posted late | saying so, and when the deadline is | no |
| A call could not be posted, or was given up | why, and what is left for the round | no |
| The last notice, the placing of reserves and its announcement | nothing, unless something was discarded or the call was gone | no |
| "attendance post-check-in" | naming the division and the round | no |
| "attendance test rsvp" | naming the division, the round, each answer set and each line passed over | no |
| A pardon is staged | naming the driver, the round, the kind and the justification | no |
| A staged pardon is removed | naming the driver and the kind | no |
| A sanction is applied | naming the driver, the total and the limit | yes, as the move or the sack it is |
| "attendance sync" | as [ATT-SYN-021] has it | for each sanction |
| A total is set at a return | beneath the line of the placement | yes |

- [ATT-LOG-002] The withdrawal of the calls shall be written to the log channel as the outcome "Check-in calls withdrawn" of the command the league admin ran, the attendance module's own or the results module's that took it with it. Beneath it shall stand the check-in of each call withdrawn: every driver, grouped by answer, and the reserves placed.
- [ATT-LOG-003] A refused command that would have changed something shall be written to the log channel with its reason. "attendance config show" and "attendance answers" shall record nothing.
- [ATT-LOG-004] "season status" shall show, for each round not called off, under the heading "Check-in", whether its check-in is not called yet, open, closed or cleared, with each of its steps: the call, the last notice, where there is one, the deadline and the clean-up. How it marks each step is the core specification's to say. While the module is off it shall show none of them.

## When the bot restarts
- [ATT-RST-001] A call that fell due while the bot was stopped shall be posted when it next starts, provided the round's deadline is still ahead. Drivers shall answer it in the time left.
  - [ATT-RST-002] The log channel shall say that it was posted late, and when the deadline is.
- [ATT-RST-003] Where the deadline has passed as well, it shall not be posted, a call nobody could answer recording every driver as not having answered. The round's check-in shall be given up as [ATT-CAL-042] has it, and the log channel shall say that the round has no check-in.
- [ATT-RST-004] A round whose results have begun to be entered, or whose check-in is already over, shall be left as it stands.
- [ATT-RST-005] A last notice that fell due while the bot was stopped shall be posted when it next starts while the deadline is still ahead, and dropped after.
  - [ATT-RST-006] Where the round's call fell due then too and has not yet been posted, the notice shall wait and be posted once the call stands.
- [ATT-RST-007] A deadline that passed while the bot was stopped shall be carried out when it next starts.
  - [ATT-RST-008] This holds while test mode is on too.
- [ATT-RST-009] So shall a check-in that fell due to be taken down.
- [ATT-RST-010] The buttons of every call standing shall answer again.
- [ATT-RST-011] These shall be done only while the module is on.
- [ATT-RST-012] A round that cannot be recovered shall stop none of the others. The log channel shall name each that failed.
- [ATT-RST-013] A pack shall leave every call, notice and sheet already posted where it is, and the bot shall no longer hold a record of any. Answers, attendance and points shall be kept with their rounds.
- [ATT-RST-014] A factory reset shall clean the check-in channel and the attendance channel of every division, as it does every channel the bot posts to.
- [ATT-RST-015] Completing or cancelling a season shall keep its answers, attendance, points, pardons and sanctions. Deleting a round or a driver shall delete theirs. Where two driver records are merged, as the core specification has it, the attendance of the one absorbed shall pass to the one kept.

<!-- Below: the former text, until every section above is in place. -->

- <COMMAND CHANGE> The attendance module may be enabled via a "module enable" command akin to other modules. May only be used by league admins.
- <COMMAND CHANGE> The attendance module may be disabled via a "module disable" command akin to other modules. May only be used by league admins.
- The attendance module is disabled by default.
- The attendance module may not be enabled once the season's placements have been confirmed.
- Due to being dependent on the results module, the attendance module cannot be enabled while the results & standings module is disabled.
- If the results & standings module is disabled, then the attendance module shall be disabled as well. Where the attendance module is enabled, disabling the results & standings module shall first warn the league that attendance will go with it and what that costs, which includes the check-in calls still posted being replaced by a note, and shall write nothing until the league confirms; the reply that follows shall name both modules as disabled. Where the attendance module is already disabled, no warning of the cascade shall be given — the results & standings module's own specification governs what it warns of in its own right.
- Disabling the attendance module shall stop every check-in call, reminder, deadline and reserve distribution still to come, for the remainder of the season, however that work is reached — a scheduled job, a restart, a button on a check-in call already posted, or a test mode command.
    - A check-in call already posted shall be withdrawn, whether the module is disabled directly or with the results & standings module: each division holding one shall be told, in its check-in channel, that the attendance module has been switched off, that the check-in calls posted there are no longer valid, that there is nothing further to answer this season and that no further attendance points will be charged, and each call shall then be deleted, with its last notice and its reserve distribution announcement, each from the channel it was posted in. The note is posted silently, pinging nobody, once for the division and before anything is deleted; a division with no call standing shall get none. A division whose check-in channel is no longer set shall have its calls deleted with no note, and the log channel shall name it and the command that sets the channel. A deletion Discord refuses shall stop the change queue and be tried again, and one a league admin discards shall be named, for deletion by hand. The reply to the command shall say so where a call stands, and the log channel shall record the withdrawal as the outcome of the command the admin ran, attendance's own or the results & standings one it cascaded from, "Check-in calls withdrawn", with each withdrawn call's check-in, every driver grouped by answer and the reserves placed, beneath it. The answers already recorded are kept, and the module cannot be enabled again before the season ends, so the withdrawal is final for the season. Decided 2026-12-08 (#801).
    - The attendance sheet standing in each division shall not be taken down. Decided 2026-11-13.
    - The season's scheduled work shall not be destroyed by the disabling, so that nothing is lost that only confirming a season's placements could create again.
- Disabling the attendance module shall keep its settings and each division's check-in and attendance channels, whether it is disabled directly or with the results & standings module, and enabling it again shall find them as they stood, save the check of those channels below. Only the first time it is enabled shall it start from the values given below. Decided 2026-09-25 (#282).
- Enabling the attendance module shall check each division's check-in and attendance channels it kept while disabled, as the core specification's Modules section says: one no longer on the server, or given to another setting meanwhile, shall be named for the league to set again, and the latter cleared from the module; one the bot cannot use as the module needs, which includes reading its history, shall keep the module disabled, the reply naming what it lacks. Decided 2026-11-17 (#449).
- Attendance module activation status shall be displayed in the configuration review and the placements review.
- This module must work with the fake driver rosters used in test mode.

## Concepts
- RSVP or check-in: Confirmation of round attendance to all members of a division in a configured channel to mark their presence or absence.
- Attendance points: Points gained upon failing to RSVP or showing up for a round.

## Configuring the attendance module
### Channels
- <NEW COMMAND> An "attendance channel rsvp" command will be made available to league managers, which shall have as input a division name and a channel on which RSVP polls shall be posted by the bot.
    - If a RSVP channel is not configured for a division in the placements review, then the season will fail validation.
    - Each division's RSVP channel will be displayed in the placements review much alike other division channels like results, standings, weather, etc.
    - The RSVP channel shall be one the bot can post an embed in: View Channel, Send Messages, Embed Links and Read Message History, since the call is read back to redraw it after an answer and to take its buttons off at the deadline, and Attach Files where the check-in call could be posted with a picture. The command setting it shall refuse one lacking any, as the core specification's Channels sets out.
- <NEW COMMAND> An "attendance channel attendance" command will be made available to league managers, which shall have as input a division name and a channel on which attendance for each one of the rounds will be posted by the bot.
    - If an attendance channel is not configured for a division in the placements review, then the season will fail validation.
    - Each division's attendance channel will be displayed in the placements review much alike other division channels like results, standings, weather, etc.
    - The attendance channel shall be one the bot can post in and take its own sheet down from: View Channel, Send Messages and Read Message History, and Attach Files where the attendance sheet could be posted as a picture. The command setting it shall refuse one lacking any, as the core specification's Channels sets out.
    - Confirming a season's placements shall name a division whose RSVP or attendance channel lacks a permission it needs, with what it lacks, as it names one that is gone.

### RSVP notices
- <NEW COMMAND> An "attendance config rsvp-notice" command will be made available to league managers, which shall have as input an integer standing for a number of days. This command configures the number of days before a round at which point RSVP notices will be sent out too all drivers of a division to mark their attendance for that round.
    - By default, this value will be set to 5.
- <NEW COMMAND> An "attendance config rsvp-last-notice" command will be made available to league managers, which shall have as input an integer standing for a number of hours. This command configures the number of hours before a round at which point the bot will notify users who have not RSVP'd until then. A value of 0 means that no "last notice" announcement will be sent out to users who have no RSVP'd.
    - By default, this value will be set to 24.
    - The last notice shall be posted only where a round's call stands, and in the division's check-in channel as it is set when the notice is posted. A notice that falls due while the bot is off or the change queue is stopped shall be posted late, when the bot starts again or the queue runs, while the deadline is still ahead, and dropped after; where the round's call fell due then too and has not yet been posted, the notice shall wait behind it and be posted once the call stands. Decided 2026-11-12. Under test mode a restart shall post no late last notice, as it posts no late call; the advance posts it in its turn. A notice whose timer fired while the bot was running shall be posted however long the queue takes to reach it. Decided 2026-11-13. It is a job of the queue, and a post Discord refuses stops the queue.
    - The last notice shall name the drivers who have not answered team by team, in the order the core specification lists teams, and by seat within a team. Decided 2026-12-25 (#909).
- <NEW COMMAND> An "attendance config rsvp-deadline" command will be made available to league managers, which shall have as input an integer standing for a number of hours. This command configures the number of hours before a round at which point users can no longer alter their RSVP status. A value of 0 means that the deadline lasts up until the scheduled time of the round, which no alterations permitted beyond that point.
    - By default, this value will be set to 2.
- The input from all commands shall be validated against the current settings so that the RSVP Deadline always happens after the RSVP Notice and the RSVP Last Notice, and the RSVP Last Notice always happens after RSVP Notice. Ergo, the configuration shall follow the rule Notice\*24 > LastNotice\*24 > Deadline.
- If the season's placements have been confirmed, all three commands must be rejected.
- Each of the eight "attendance config" settings commands shall be a change on the queue: acknowledged at once, and the acknowledgement updated with the reply the command has always given. The rules above are judged when the command is given and again as its change starts, so that a setting changed, or a season confirmed, while it waited refuses it then, nothing saved. Decided 2026-11-12.
- Any configuration command of this module given the value its setting already holds shall change nothing and shall say so. Decided 2026-10-01.
- A season holding a round whose RSVP Notice, RSVP Last Notice or RSVP Deadline has already passed shall fail validation. The placements review shall report it and shall withhold the button confirming placements; the confirmation shall refuse it again, with nothing committed.
    - The report shall name the latest offending round of a division and the earliest-due of that round's elapsed windows, and shall say when it was due. It shall not name every offending round, nor every window of the round it names: the round named bounds the division's calendar, and the window named bounds how far that round must move.
    - Both shall read one and the same evaluation, so that the review and the confirmation cannot disagree. The confirmation shall evaluate it afresh rather than trust the review, a round being able to cross a window while the review stands.
    - A window falling exactly at the moment of confirmation counts as having passed.
    - A cancelled round shall not be considered, holding no work to lose.
    - The league's remedy is to reschedule the round or to shorten the window, both being decisions only the league can make. The bot shall not post the notice late, nor confirm the placements without it.

### Attendance points
- <NEW COMMAND> An "attendance config no-rsvp-penalty" command will be made available to league managers, which shall have as input an integer standing for the number of attendance points gained upon failing to RSVP up for a round.
    - By default, this value will be 1.
- <NEW COMMAND> An "attendance config absent-penalty" command will be made available to league managers, which shall have as input an integer standing for the number of attendance points gained upon failing to show up for a round without having accepted the check-in. A driver who accepted and then did not show pays the no-show penalty below instead, never this one.
    - By default, this value will be 1.
- <NEW COMMAND> An "attendance config no-show-penalty" command will be made available to league managers, which shall have as input an integer standing for the number of attendance points gained upon failing to show up for a round after having accepted the check-in.
    - By default, this value will be 1.
- A penalty changed while the season is in one of its three ongoing stages shall apply to the whole season, exactly as the "attendance sync" command from each division's first round whose penalties have been approved would apply it (see Resynchronising attendance). Decided 2026-11-13.
    - Every such round of every division shall be recalculated at the new value in the same save as the value, so that the value is never seen saved without the figures.
    - Each division recalculated shall have its sheet posted again against its latest such round, and the sanctions that round then owes applied and announced, as after the sync. The sanctions are judged as the sync judges them, from that first round (see Resynchronising attendance): a driver whom the new value takes over a limit at an earlier round shall be sanctioned once, at the latest round, except where the division's last round has been approved (see Updating attendance sheets, the last round), and a sanction already applied shall never be undone by a lowered penalty. The sanction cards go beneath the round's banner where it stands last in its verdicts channel, and raise one of their own where it does not, as the sync's do (decided 2026-12-14).
    - The change shall be refused, with nothing changed, wherever the sync of a division it recalculates would be refused: while an amendment of a round's results is open in it, or where a channel the recalculation posts to cannot be reached.
    - The reply shall say that the attendance was recalculated, naming the divisions. The sanctions applied and not applied shall be reported as the sync reports them, the log channel's entry ending, where any did not apply, with the "attendance sync" command for each division with a failure.
    - Its sanction announcements, lineups and sheets shall stop the queue where Discord refuses them, as the sync's do, though the change is a setting (core specification, How a change is carried out).
    - **A penalty command that would recalculate the season shall ask the league manager first**, on a private panel with **⚖️ Change the penalty** and **Keep it**. Decided 2026-12-04 (#722). It opens "Changing the no-show penalty to 4 recalculates the season and would sanction:" and names each driver the new value would sanction, with their points, the limit and the sanction, a move to Reserve naming the division ("- @driver (name) — 7 points, limit 6: the change moves them to Reserve in Pro."), or ends "and would sanction nobody." A panel too long for one message shall be sent as several, the buttons on the last, and nothing cut. **⚖️ Change the penalty** closes the panel reading "✅ Confirmed. The outcome follows." and carries the change out; **Keep it**, which closes it reading "↩️ Kept. Nothing was done from this confirmation.", and a panel left to lapse, which says that nothing was done from it and to run the command again if it is still needed (#979), change nothing, and each is recorded in the log channel as any confirmation's is. The panel is advisory: the change judges again when it runs.
    - With no season in an ongoing stage, or no round whose penalties have been approved, the value alone shall be saved, with no panel.
- <NEW COMMAND> An "attendance config autosack" command will be made available to league managers, which shall have as input an integer standing for the number of attendance points upon which a driver will be automatically sacked from all team seats. A value of 0 means that the autosack functionality is disabled.
    - Autosack shall remove a driver from every seat they hold in every division, whichever division's points carried them over the threshold. A league wanting a driver dropped to reserve only in the division where they missed rounds shall use autoreserve.
    - The reply to setting a threshold other than 0 shall state that autosack removes a driver from every seat in every division, and shall name autoreserve as the setting that acts upon one division alone.
    - A driver removed by an auto-sack and seated again in the division the sack came through shall have their total there set, by the placement that seats them again (a confirmation of placements, a seat confirmed at once, or a move into the division), to the lower of their total as the sheet shows it and the auto-sack limit then set, less one. The points of every round raced before that placement, one whose moment had passed or whose results had begun, approved before it or after, count within that figure and never take the driver past it; only the rounds raced after it add to it. Recalculating an earlier round re-scores the total within that figure. A driver removed by the sack command is not concerned, nor is a driver seated again in another division only, and where the limit is off at that moment nothing is set. The change shall be recorded in the audit and stated in the placement's log line. Decided 2026-12-15 and 2026-12-16 (#840).
    - It is a league manager's though sacking a driver by command is a league admin's, the setting being the configuration of a module and undone by setting it back. What follows from it is a sanction the league has published in advance and which a driver earns by their own absences, and not a command destroying what a league is built from.
    - By default, this value will be false (disabled).
- <NEW COMMAND> An "attendance config autoreserve" command will be made available to league managers, which shall have as input an integer standing for the number of attendance points upon which a driver will be unassigned from their current seat and assigned to the reserve team of the same division. A value of 0 means that the autoreserve functionality is disabled.
    - By default, this value will be false (disabled).
    - The autoreserve functionality is only applied to drivers not in the reserve team.
    - Without reserves (core specification, Running without reserves), a value other than 0 shall be refused. While the module is enabled and autoreserve is on, a Reserve team holding no role shall also refuse the confirmation of a season's configuration, the placements review and the season's approval, naming both ways out: giving the Reserve team a role, or setting autoreserve to 0. Decided 2026-12-22 (#746).

## RSVPing
- A driver whose placement is not yet committed shall receive no check-in call, shall not be listed upon one, shall not be distributed as a reserve, and shall accrue no attendance points.
- The check-in call, whether a timer, a restart or the post-check-in command posts it, shall be a job of the change queue. A call Discord refuses, or whose check-in channel is unset or gone, shall stop the queue, the stop notice saying what is left for the round, as set out under Changes to a round; the post-check-in command remains the by-hand way. Decided 2026-10-13.
- Days before a round is scheduled to happen, the exact number of which configured via the "attendance config rsvp-notice", the bot shall post an announcement via an embed, in the configured RSVP channel for the division of the round, asking drivers if they are attending the round.
    - The embed shall be titled "Season <X> Round <X> - <Grand Prix Name of track>
    - The text of the embed shall contain:
        - Time: <Datetime of the event as a dynamic discord timestamp>
        - Location: <Location of the circuit where the event is configured to take place at> - Mystery if event type is Mystery
        - Event type: Normal/Sprint/Mystery/Endurance
        - A mini-list for each one of the teams in the division (plus reserves, where the league runs with them: without reserves the call carries no Reserve heading, decided 2026-12-22, #746), containing the display name of the drivers in that team plus an indicator of their RSVP status (if the driver has not checked-in, then it will be just "()").
    - Three buttons distributed horizontally will be placed below the embedded:
        - "Accept" with the green checkmark emoji
        - "Tentative" with default background and the white question mark emoji
        - "Decline" with the red cross mark emoji
- 24 hours after a round's scheduled start, its check-in call, its last notice and its reserve distribution announcement shall be deleted, each from the channel it was posted in, whichever channel the division's check-in is set to by then. A deletion Discord refuses shall stop the change queue, and one a league admin discards shall be named, for deletion by hand. Posting a round's call shall delete no other round's messages, so that the calls of two rounds close together stand side by side. The answers recorded for a round shall be kept whatever becomes of its messages: the job that marks the round's check-in over shall not be discarded, for a restart would otherwise delete the answers (decided 2026-10-23). Decided 2026-09-24 (#425).
- A check-in call that came due while the bot was not running shall be posted when the bot next starts, provided the round's check-in deadline is still ahead, and drivers shall answer it in the time left. Where the deadline has passed as well, the call shall not be posted, a call nobody could answer recording every driver as not having answered; the log channel shall say that the round has no check-in. Decided 2026-09-24 (#429). Any answers left for the round, given to a call taken down since, and the reserve placements made on them, shall be cleared with it, so that the round counts nothing against anyone. A round whose results are in, or whose check-in is already over, shall be left as it stands, its call neither posted nor given up and its attendance untouched. Decided 2026-10-09.
- When a driver picks any of the three options above, the RSVP status indicator in the embed shall change:
    - Green checkmark emoji within the brackets if accepted (will race)
    - White question mark emoji within the brackets if tentative (uncertain)
    - Red cross mark emoji within the brackets if declined (won't show up)
- Only a driver holding a confirmed placement in the division of the round may answer its check-in call. Anybody else pressing one of the buttons shall be told they are not a member of the division and nothing shall be recorded, whether they hold an unconfirmed placement, a seat in another division, or no driver profile at all.
    - Who may see the channel a call is posted in is the league's own to set and the bot shall not manage it.
- A driver of the division may answer a check-in call standing for one of its rounds whether or not they were of the division when it was posted, and their answer shall be recorded as any other driver's is. A driver assigned, moved or confirmed into a division after its call has gone out holds no attendance record for that round until they answer.
    - Where such a driver never answers, they shall hold no attendance record for that round at all: no failure to RSVP is recorded against them, they accrue no penalty for the round, they count towards neither sanction threshold, and they do not appear upon its attendance sheet. This is deliberate, and it is the fair outcome — the call went out before they were of the division, so they may never have been asked.
    - They shall nonetheless be listed upon the standing call itself, showing no answer, since the call is drawn from the division's roster as it stands rather than from the answers recorded. A driver shown upon a call with no attendance record behind them is therefore expected, not a fault.
- A driver's answer shall be acknowledged at once and judged against the deadline at the press: an answer pressed before the deadline counts though its save and the call's redraw come after it. The save and the redraw are jobs of the change queue, the call being redrawn once for the answers that wait together, and a redraw Discord refuses stops the queue. Decided 2026-10-13. Every press is acknowledged as under way, a press after the lock included: it is judged when its save runs, against the moment it was pressed and never the moment the save runs, and a press the lock bars is then refused in the same words as before, while a press made in time is never refused for the queue having run late. Such a refusal waits with the queue, so it comes later than the acknowledgement, and during a catch-up or while the lane is stopped it waits as the rest do. Decided 2026-12-04 (#725).
- Full-time drivers will be allowed to change their chosen option until the RSVP deadline is met. After that point, the choices are locked.
- Reserve drivers will be allowed to change their chosen option until the time of the round, provided they have NOT accepted the check-in. After that point, the choices are locked.
- A reserve who has accepted the check-in is locked at the deadline, like a full-time driver, and stays locked whatever presses follow it, however soon after the accept. Decided 2026-10-01.
- A press for the answer the driver already holds shall change nothing and say so, however soon after another press, and shall leave a reserve's accept time as it was. Decided 2026-10-01. It is kept all the same, as a refused press (see Looking up a round's check-in answers). Decided 2026-12-04 (#725).
- A driver shall never be told their answer was recorded where it was not.
- RSVP status shall be persisted under the round data entries in the database, as they will be necessary later.

### Looking up a round's check-in answers
- Every answer a driver gives to a check-in call shall be kept with the moment it was pressed, each change beside the answers before it and not in place of them, so that a dispute over what a driver answered, and when, can be settled. The answers set with the test-mode "attendance test rsvp" command are kept the same, each at the time the form was read. Decided 2026-11-25 (#725).
- A press refused at the lock, or repeating the answer the driver already holds, shall be kept too, marked as refused with its reason: the deadline had passed; already accepted and the deadline had passed; the round had started; or already their answer. It shall be kept with the lock moment it was judged against: the check-in deadline, or for a reserve who has not accepted the time of the round. A press refused for any other reason (the pressing driver not being a member of the division, the round being cancelled, the call being closed, the module being off) shall not be kept, and neither shall one by a driver who holds no attendance record for the round, such as a driver placed after the call went out, who is given no record by it. Decided 2026-12-04 (#725).
- The answers kept for a round go with the round's attendance records: they are cleared with them where the call is given up, carried with them where the call is posted again, and discarded with them where the round or the driver is deleted.
- <NEW COMMAND> An "attendance answers" command shall be made available to league managers, which shall have as input a division name and a round number. Decided 2026-11-25 and 2026-12-04 (#725).
    - It shall be available only while the season is running, from its placements being confirmed until it is pending completion, and shall be refused otherwise: the answers of a completed season are not looked up.
    - It shall be refused, with nothing changed, while the attendance module is disabled, where there is no running season, and where the division or the round is not found.
    - It shall list, for each driver who has pressed a button of the round's call, in the order of their first press: the driver, the answer standing, and every press in the order it was made, with its date and time and, where it was refused, the reason and, for a press the lock barred, the moment it was judged against. A driver whose every press was refused is listed with their presses and no answer standing.
    - It shall then name the drivers who hold a record for the round and never pressed one, as having never answered.
    - Where the round holds no attendance records, the reply shall say that no check-in was recorded for it, its call never having been posted or having been given up.
    - A cancelled round's answers, being kept, shall be listed.
    - The reply shall be seen by the asker alone, divided between messages where it is long and never inside a driver's presses. It shall record nothing, in the log channel or elsewhere, and it shall not wait on the change queue.

### Distribution of reserves
- In a league that runs without reserves (core specification, Running without reserves) when the deadline falls, the deadline shall close the check-in, recording the seats, locking the answers and taking the buttons off the call, and shall place nobody and post nothing, so that no team still short is named. Full-time drivers are charged attendance points as ever. A role set or cleared after the deadline fell, however late the deadline runs, changes nothing of this. The job that closes the check-in shall be named for that, and shall not be discarded. Decided 2026-12-22 (#746).
- Once the RSVP deadline is reached, reserves that have confirmed their presence with "accepted", as their answers stood at the deadline, and against the seats as they stood at the deadline, however late the distribution runs, will be distributed by teams according to the following priority:
    1. Teams with no full-time drivers seated at all;
    2. Teams in which drivers have declined the check-in;
    3. Teams in which drivers have failed to RSVP;
    4. Teams with a physically vacant seat, having some full-time drivers seated, a seat held on a placement not yet committed counting as vacant;
    5. Teams that have already received a reserve for this round. A team at priorities 1 to 4 shall drop to this priority once it receives its first reserve, so that no team receives a second reserve while another team still needs one;
    6. Teams in which drivers have marked themselves as tentative.
- Teams whose full-time drivers have all accepted and whose seats are all filled shall not be candidates.
- If there are two or more teams that fit the same priority, the following tie-breakers will be used, in order:
    - Lowest positioned team in the Constructors' Championship of that division. Teams with no standings snapshot yet, such as before the first round of a season, shall be placed after every ranked team.
    - Alphabetical order of team name.
- Reserves shall be picked according to the time they confirmed their attendance; first ones to accept the check-in shall be the first to be placed in a team.
    - Every time a reserve changes RSVP status to accepted, the time will be updated. So flip-flopping on attendance is bad.
- After distribution of reserves, any reserves that have confirmed attendance but remain without a seat for the round will be considered as being "on standby".
- After standbys are determined, the post shall post a message on the check-in channel of the division mentioning the Discord users and informing them of the team they are racing for, each named against the team they held at the deadline. The standby reserve drivers shall also be informed of their standby status, to be ready to jump into the race in case someone no-shows. The post shall name each team still short once the reserves are placed: a team with more drivers who declined or did not answer, and physically vacant seats (a seat held on a placement not yet committed being vacant), than reserves placed in it. A tentative driver is not a gap, so a team whose only gap is a tentative driver is not named. Where no reserve accepted, so none is placed, the post says so and names the teams still short; where none is short either, it says every seat is filled. Decided 2026-11-30 (#709). The announcement is a job of the change queue, posted in the division's check-in channel as it is set then. One a league admin discards shall be named, and shall not be posted again, the placements standing. Placing the reserves, the job that comes before it, shall not be discarded, the reserves otherwise never being placed (decided 2026-10-23).

## Changes to a round
- Where a round is amended, the check-in work already armed for it shall be cancelled and armed again against the round's new moment, and only while the module is enabled. Nothing else arms it: a round amended and not armed again asks nobody whether they are racing, opens no attendance records, distributes no reserves, charges nobody, and is recorded afterwards as perfect attendance for the whole division.
- The call, the last notice and the deadline shall each be judged by one question: would it have been posted already, were the round always to have stood at its new moment?
    - Where it would not, it shall be armed for its new moment.
    - Where it would, a moment already past shall not be honoured retroactively and nothing shall be posted in its place, the call excepted: where the call's moment has passed and the deadline has not, the call shall be posted at once where none stands, and posted again where one does (below). The confirmation shall say which. Decided 2026-11-24 (#606).
    - Where the amendment moves the round, so that the call's moment has passed, it shall be refused where the last notice's moment has passed under the new moment, or where the last notice has already been posted: drivers cannot be expected to answer a call in good time so late. The refusal shall say why and the remedy: where the last notice's moment has passed, that the round is to be moved further out or the last notice shortened; where the last notice has been posted, that the round is to be moved far enough out that its call is still to come, shortening the last notice being no remedy. Where the last notice is set to 0 hours the round has none, and only the call and the deadline are judged. A round moved so far that the call's moment is ahead again is allowed even after its last notice has been posted. An amendment that leaves the round's moment as it is, a circuit or format corrected, shall not be refused for the last notice. Decided 2026-11-24 (#606).
- The check-in call already posted for an amended round shall be treated as follows.
    - Where its window would have passed under the round's new moment and the deadline has not, the call shall be posted again carrying what changed. The call names the circuit, the sessions and the moment, and an amendment may have changed all three under it.
    - Where its window is ahead again, the call standing shall be taken down and the armed call shall post afresh at its new moment.
    - Where the deadline computed from the round's new moment has passed, nothing shall be posted and nothing taken down.
    - On the change queue, the call taken down is a job that stops the queue where Discord refuses to delete a message, and the call posted again is a job of its own after it, which stops the queue where Discord refuses it or its check-in channel is unset or gone, and is tried again whole; once a league admin discards it, the amendment's outcome says what is left for the round (the earlier call with its answers, or none that can be seen) and that the call is to be posted by hand with the post-check-in command. Decided 2026-10-10, replacing 2026-10-08. Whether the call is posted again shall be judged when that job runs, and a round armed again after the amendment stood stopped, saved or not, shall have its call posted where it fell due meanwhile, none stands and the deadline is still ahead, as a restart posts it, under test mode too. Where the deadline has passed by then, the call shall not be posted: the log channel shall be told and the round's check-in closed, as a restart gives up a missed call, and where the amendment took the old call down, the answers given to it and the reserve placements made on them shall be cleared in the same save, so that the round counts nothing against anyone. A call shall be posted only where none has been posted since the amendment took the old one down, or since the round was armed again, and the check-in is not over, both judged when that job runs; and none shall be given up while one stands or once the check-in is over, a take-down a league admin discarded included. A deadline that passed meanwhile with the call standing shall be run then, and a check-in due to be taken down a day after the round taken down then, as a restart does. Decided 2026-10-09.
- Where the call is posted again, every answer already recorded shall be carried over and drivers may change them as usual until the deadline. A driver of the division holding no recorded answer shall be recorded as not having answered, and an answer recorded for a driver no longer of the division shall be discarded.
- Where a call still standing is posted again, it shall be taken down only once the call posted in its place has been posted. Where posting it again fails, Discord refusing it or the check-in channel gone, the earlier call shall stand with its answers, which count, those of drivers no longer of the division excepted, and the log channel shall say so: the amendment's job stops the change queue until it is retried or discarded, and its stop notice says so. Where the earlier call cannot be seen either, its own message deleted or its channel gone, its record shall be dropped, what is left of it deleted or named, its answers kept, which count if a call is posted before the check-in deadline, and the log channel shall say that no call can be seen and that it is to be posted by hand with the post-check-in command once the cause is cleared or the check-in channel is set; an amendment's outcome shall say the same, and never that the call was kept. Decided 2026-10-09.
- Wherever a check-in call fails to post, by its timer, a restart, a command or an amendment, whether Discord refuses it or the connection to Discord fails (a post that timed out being said to have perhaps landed, the channel to be checked and the call, if it is there, deleted before it is posted again), the log channel shall say what is really left for the round: the earlier call still standing with its answers, which count; or, with no call standing, answers to an earlier call kept for the round, which count if a call is posted before the check-in deadline, the call to be posted by hand with the post-check-in command; or, with no answers either, that no attendance rows were opened and the round will count nothing against anyone until the call is posted. For a call, which stops the change queue, the stop notice says it, and a send that timed out says that the bot posts the call again on its next try and that any second copy is to be deleted by hand. Decided 2026-10-09, 2026-10-11.
- Once a round's check-in deadline passes with no call standing, the answers kept for it from an earlier call, and the reserve placements made on them, shall be cleared, its check-in marked over and the log channel told that the round counts nothing against anyone, whether or not the bot restarts. Once a round's check-in is over, by its deadline with no call standing, a give-up or the clean-up a day after the round, no call shall be posted for it, a post that was waiting meanwhile included. Decided 2026-10-09.
- Where a call is taken down and Discord refuses to delete any of its messages, the log channel shall name them, for a league admin to delete by hand, unless the change that took it down names them itself. Decided 2026-10-09.
- The last notice and the distribution announcement posted for the round shall be taken down with the call they belong to, so that a division is never left reading a reminder or a distribution for a round that has since changed.
- Where a round, a division or a season is cancelled, the bot shall post to the division's check-in channel a notice that the round, the division or the season has been cancelled and that there is no check-in to answer for it. The notice of a division or a season shall mention the division's role, as the check-in call does: it is the one notification such a cancellation carries, the weather and results modules posting only silent notes and core posting nothing. The notice of a round, called off or ended cancelled for every session being not held, shall mention nobody, and be posted silently, informing the drivers being the league's to do. It shall be posted only while the module is enabled. Decided 2026-09-19 (#175), 2026-12-04 (#757).
    - A round called off keeps its check-in call's moment to carry its notice: where no call stands, the notice is posted at that moment, in the call's place, while the check-in deadline is ahead, and not at all once it has passed, the round's check-in being closed; one due while the bot was down is posted late on the same terms, and under test mode is left to `/test-mode advance`. Where a call stands when the round is called off, the notice is posted at once, and the call taken down. Once the notice is given the round's check-in is over and the call's moment does nothing. A notice posted at the call's moment that finds no check-in channel set, or that a league admin discarded, is named in the log channel alone, there being no reply to carry it, and for a channel not set with the command that sets it; one posted at once with the cancellation is named in the command's reply and the log channel. Decided 2026-12-04 (#757).
    - The check-in call posted for each round the cancellation calls off shall then be taken down, together with its last notice and its distribution announcement, whether or not the notice could be posted. The answers recorded for the round shall be kept. Taking the call down shall be a job on the change queue, for a round, a division and a season alike: a message Discord refuses to delete stops the queue until it is retried, and once a league admin discards it, the message is named to the league admin, to be removed by hand. Decided 2026-10-09.
    - Where a division or a season is cancelled, the call, last notice and distribution announcement still standing for a round of a division told that was already raced, or ended cancelled because every session of it was entered as not held, shall be taken down in the same way, without waiting out their 24 hours. Its answers are kept and its check-in is marked over. Its check-in is not written to the log channel beneath the cancellation's entry, that record being of the rounds the cancellation calls off. A call left standing because a league admin discarded its take-down when its own round was cancelled shall not be taken down again, and stays to be deleted by hand. Decided 2026-12-24 (#918).
    - An answer given on the call of a cancelled round shall be refused and not recorded.
- Where a round, a division or a season is cancelled, and where a round ends cancelled for every session being not held, the bot shall also post again the attendance sheet of each division told that has a sheet standing: where a round's attendance was scored, drawn against that latest round; where none was, the opening sheet, listing the drivers seated when it is posted, upon nought attendance points (decided 2026-12-25, #930). Either shows every round recorded as cancelled as cancelled, whether the posting is a picture or text: the switch decides which, never whether. It is posted anew and the earlier sheet deleted once the new stands. It is made at once with the cancellation, after the division's check-in notice where that is posted at once, and never waiting for a notice that waits for the call's moment, and only while the module is enabled. Where no attendance channel is set the repost stops the queue, naming the command that sets one, as every sheet job does. A repost that fails to land stops the queue until it is retried, the retry posting the text. A repost a league admin discards shall be named in the reply and the log channel, with what puts it right: `/attendance sync` while the season is being raced, re-running the round's amendment while it is pending completion, and, under a season's cancellation, that the earlier post stands; a discarded repost of the opening sheet says that the earlier post stands, whatever the season's stage, and names no command, none posting it again; the deletion of an earlier sheet a league admin discards is named, the message left for deletion by hand. A part of a repost left standing once a league admin discards it shall be named too, with its channel and messages, to be deleted by hand. Decided 2026-12-08 (#814).
    - A round that ends cancelled because every session of it was entered as not held shall be told the same, in the same words, and its check-in written to the log channel beneath its ending's entry. Its call is not taken down at once: it, its last notice and its distribution announcement come down 24 hours after the round's scheduled start, as any round's do, unless its division or season is cancelled first, and until then an answer on it is refused. The round counts nothing towards any total. Decided 2026-10-23, "Day after, as usual" and "Write the record".
    - The check-in of each such round shall be read before its call is taken down, and written to the log channel beneath the cancellation's own entry: every driver it recorded, grouped by their answer, and, where the reserves have been distributed, each reserve with the team they were sent to or their standby. A round whose call was never posted is not written. Decided 2026-10-08.
    - Both shall happen only while the module is enabled. Decided 2026-09-19.

## Attendance
- Once the initial round results are submitted, the attendance sheet of the round will be filled. Being listed in any of the sessions of the round will be enough to count as having attended.
- A driver recorded as having attended a round shall not be recorded absent again by any later recording from that round's results. The record errs in the driver's favour, they having had no opportunity to justify themselves.
    - Two things rebuild a round from its results outright, and may set a recorded attendance back: the "attendance sync" command, and the amendment of the round's results. Decided 2026-09-21 (#345): an amendment corrects what the round was, and a driver it removes from the classification did not attend it.
- Drivers who are reserving for that division are ignored.
- A round charges each driver by the seat they held for it: the seat recorded when its check-in call opened their record, or, for a driver placed after the call, when they answered it, and taken again as the seats stood at the check-in's deadline, standing from then on. A driver in a full-time seat is charged by the rules below; a driver in the Reserve team only where they were distributed into a seat for the round and accepted; a driver called to the round who holds no seat in the division by the deadline keeps their record and their answers, and is not charged for it. A driver full-time at the deadline and moved or sacked before the round runs is charged as a full-timer. Recalculating a round charges the same drivers the same way, whatever seat they hold now: a driver moved to the Reserve team, sacked or moved out of the division since has the round corrected with everyone else, the pardons it carries included, and a driver promoted since is not charged for a round they sat out as a reserve. Decided 2026-12-16 (#840).
- A driver's attendance points shall be counted separately in each division they race in.
- Attendance points shall only be distributed once the post-race penalties results are finalized, to prevent erroneous automatic sackings due to omitting a driver on the results accidentally.
- Attendance points will be distributed as follows:
    - Failure to check-in, attended: no-rsvp-penalty points gained.
    - Failure to check-in, did not attend: no-rsvp-penalty + absent-penalty points gained.
    - Checked-in, attended: 0 points gained, whichever answer was given.
    - Accepted the check-in, did not attend: no-show-penalty points gained.
    - Answered tentative or declined, did not attend: absent-penalty points gained.
- A new button will be made available in the penalty wizard (NOT available in the appeal stage) for "attendance pardons". When pressed, a form shall open at once, requesting the driver, the type of attendance penalty excused and the justification. The driver is chosen from a list of the drivers the round's check-in holds a record for in the division, by name and in name order, a test driver by its test name. Where there are more than 25, the driver is typed instead, as the account name, a test driver's test name or a mention (of any account the driver has held), a bare user ID, a name matching nobody, or more than one driver, is refused, the last asking for a mention instead. Decided 2026-12-15 (#593). The type is chosen from a list: No-RSVP, Absence and No-show. A round the check-in holds no record for opens no form: the press is refused, saying so, and recorded. Decided 2026-12-08 (#720).
    - A pardon type or a check-in answer shall reach a manager only as its label or word (No-RSVP, Absence, No-show; accepted, tentative, declined, no answer), never as the code it is stored under, in the review, the approval question, the replies, the refusals and the log lines of a pardon staged and of one removed (#708).
    - The pardons attributed shall be validated against the check-in status (did check-in or not) and against the real attendance of the driver (current provisional round results).
    - The justification is merely for logging purposes, it shall not be displayed anywhere else but the logging channel. Privacy reasons.
    - A justification holding a role mention, "@everyone" or "@here", in any case, an emoji, or Discord markup, shall be refused, saying why, as a penalty's texts are. A mention of a driver shall stand. Decided 2026-09-21 (#204).
    - Multiple pardons may be attributed to the same driver (so that a "failure to check-in, did not attend" may be fully waived).
    - The attendance pardons shall be displayed together with the list of staged penalties.
        - On the approval message as on the review prompt: a review holding only pardons is committed through that message, and approving it grants them (#403).
    - Each staged pardon shall carry its own button removing it, as a staged penalty does, until the post-race penalties are approved (#356). A resubmission of the round's results shall discard the staged pardons with the staged penalties, and the log shall name both.
    - The drivers who had one of their attendance penalties waived by this process shall not receive attendance points for that reason.
- After the post-race penalties are approved, attendance pardons cannot be applied.
    - **Amending a round reopens them.** Decided 2026-09-20 (#345). An amendment replays the round's report stage, where the pardons it already carries shall be shown back, each able to be kept, changed or removed, and further ones added — on the same terms as the reports beside them, and in that stage alone.
    - The round shall carry exactly the pardons that stage held when it was approved. A pardon removed in the stage shall be removed from the round.

### Updating attendance sheets
- Once the post-race penalties are approved and posted, the updated attendance total shall be posted in the configured attendance channel for the division.
    - The post will be a list of drivers in descending order from most attendance points to least, mentioning each one in the form "@user - x attendance points".
    - Drivers level on attendance points shall be ordered as the standings' final tiebreak orders them: by team, then by driver, then by identifier.
    - The end of the post will always have the following text: "Drivers who reach <attendance config autoreserve> points will be moved to reserve.\nDrivers who reach <attendance config autosack> points will be removed from all driving roles in all divisions." (the \n stands for a line break)
- The sheet of a division shall list every driver currently seated in the division, and every driver who has held a seat in it during the present season, full-time or Reserve, whether or not they still hold it. A Reserve driver shall be listed from the round they were first placed into a seat for, and shall stay listed thereafter.
- **The sheet shall mark every driver against whom a sanction still stands, by its kind, on every sheet of the division, the final sheet included.** The mark is the words "Moved to Reserve" or "Sacked", after the driver's name on the textual sheet and in the sanction field of the drawn one. It is not only the sheet posted with the sanction that carries it. The bot keeps a note of each sanction's kind on the driver's record in the division, on the round carrying the total the sanction was judged on, and each sheet reads it back. The sanction itself is applied and announced at the division's latest round, which after a late correction is the last round, the sanction having been judged at the round before it.
    - The mark is judged on the seats the driver holds in the division when the sheet is posted, a placement not yet committed standing outside the seat (core specification, Ongoing placements). Every sheet is drawn at the division's latest round, so these are the seats as at the sheet's round. A sheet drawn for another division a sack reached, and the final sheet, are judged the same way, the final sheet being drawn before completing the season runs the driver pass.
    - **"Moved to Reserve"** stands for a driver moved to the Reserve team of this division by an auto-reserve, until they hold a full-time seat in this division again. **"Sacked"** stands for a driver removed from every seat by an auto-sack in any division of the season, until they hold any seat in this division again, a Reserve seat included. Only a seat in the division of the sheet clears that sheet's mark: a driver sacked and seated again in another division is still "Sacked" here.
    - A driver who is both at once, moved to Reserve and then sacked, through this division or another, is marked "Sacked" while they hold no seat in the division. The bot keeps both notes, so that a driver sacked and then seated again in this division's Reserve team is marked "Moved to Reserve" until they hold a full-time seat in it, whichever division the sack came through.
    - **A driver in the Reserve team of a division is sacked through that division, as any other driver is, where an auto-sack limit is set and their total reaches it:** the sack takes their Reserve seat with every other seat they hold, and with them the Reserve team's role. So is a driver already moved to Reserve, whose total stands at or over an auto-sack limit set after their move or raised to meet it, though they earned no further point: one rule judges every driver. The auto-reserve alone passes a driver in the Reserve team over. The card of a Reserve-team driver sacked reads "<driver> has reached the N attendance point limit in order to be removed from all driving seats. Therefore, they have been removed from all driving seats effective immediately.", and names no full-time seat; a full-time driver's card is unchanged, and a driver who is a reserve in the division the sack comes through and full-time elsewhere has the reserve card.
    - A driver sanctioned, seated again and then removed by hand shows the old mark again, the bot recording no more than the sanction applied. This is accepted.
- Wherever the sheet orders drivers by name within a team — on the opening sheet, and among drivers of one team level on attendance points after a round and on the final sheet — it orders them by the name the graphics draw for them (image specification, "The name of a person"), so that the text and the picture agree on the order. A driver the server does not show, a fake driver in test mode or one who has left, is ordered by the name the bot holds for them.
- To prevent misunderstandings, once a new attendance total is posted on the channel, the message containing the previous one shall be deleted, by a job of its own on the change queue after the new one is posted; one Discord refuses stops the queue, and once discarded is named for deletion by hand.
- Beyond the postings after each round, the sheet shall be posted on the two occasions that bracket a season:
    - Upon the season's placements being first confirmed, an **opening sheet** shall be posted, holding every driver holding a committed seat in the division upon nought attendance points. It is read from the seats of the division, the attendance record holding nothing at that moment, and is ordered alphabetically by the name of the team and alphabetically by the name of the driver within a team.
    - Upon the season completing, a **final sheet** shall be posted, holding the attendance record as it stands at the last round of the division for which results were posted.
- Neither sheet is about a round, so neither is prevented by a round recorded as cancelled. Where either is written out as text rather than drawn, it is headed by the phrase naming the occasion — "Attendance — Opening Classification" or "Attendance — Final Classification".
- The opening sheet takes the place of the previous sheet in the ordinary way, so that the sheet of the first round replaces it and the division is never left holding a stale opening sheet beside a live one. The **final sheet does not**: it is posted beside the sheet of the last round and both stand. This is the one exception to the rule above that only one attendance total stands in the channel at a time.
- A sheet whose graphic could not be drawn, or was drawn without part of it (the flags of its round headings, or the check-in deadline on a call), shall still be posted, as text or drawn without that part, and the log channel shall be told, naming the division and what fell back. A sheet whose round grid or whose division's seats cannot be read shall not be posted at all: the sheet already standing in the channel shall be left as it is, and the job shall stop for a retry, since a sheet posted with an empty grid would replace a good one.
- The failure of either shall never prevent a season's placements from being confirmed nor the season from completing, and the failure of one division shall not prevent the others. Upon confirmation the opening sheet of each division shall be a job on the queue: one Discord refuses stops the queue until it is retried, and once a league admin discards it the confirmation names it. Upon the season completing, the final sheet of each division shall be a job on the queue in the same way, a division cancelled having none, and one a league admin discards shall be named in the completion's reply and in the log channel. Decided 2026-10-09.
- **The sheet that follows a penalty review, an amendment's approval or the approval of a change to a season's points shall be a job on the queue like any other.** Decided 2026-10-05. It is posted after the verdicts, where the approval has any, and before the results and standings, in the order the results specification gives, and a sheet Discord refuses stops the queue and is tried again. The sanctions come after it, so a stopped sheet holds them back until it goes through or a league admin discards it: they are delayed, never skipped. A sheet a league admin discards shall be named in the log channel and in the approving manager's reply, ending with the "attendance sync" command, and, where it is the sheet of a division a sacked driver sat in, naming that division.
- The attendance sheet for a round must be recalculated in the case "results rounds amend" is used. The pardons the round carries after the amendment shall be taken into consideration as well. It charges the drivers the round charged, by the seat each held for it (see Attendance, above), whatever seat they hold now.
    - The sheet shall be reposted against the round the running totals stand at — the division's latest — and not against the round amended, there being one live sheet rather than one per round.
    - Any sanction the recalculation warrants shall be applied and announced at that latest round and no earlier one. A correction to an earlier round shall not undo a sanction already applied nor apply one retrospectively: the past is not rewritten. Decided 2026-09-20 (#345).
    - It follows that a driver whom the correction takes past a limit is sanctioned now, at the division's latest round, and not at the round where the limit would first have been crossed. Decided 2026-09-21.
    - **The sanctions are judged at the round the change concerns** (its "subject round": the round an approval approves, an amendment corrects, a sync names; a penalty change's, each division's first round recalculated; a points amendment's, the division's latest round). Decided 2026-12-04 (#722). Where the subject round is the division's last round, nobody is sanctioned, a driver already over a limit beforehand included. Where it is an earlier round, a driver is sanctioned where their total reaches the limit at the latest approved round that is not the last round, a driver whose sanction was discarded earlier included. A correction to an earlier round after the last round is approved is therefore a late correction still sanctioned, and a driver who first reaches the limit at the last round is never sanctioned. Until the last round is approved this is the division's latest round, as the sanctions were always judged.
    - **A division's last round** is its highest-numbered round that is not cancelled: where every later round is cancelled, the round is the last.
- Recalculating a round's attendance shall carry the new totals through every later round of the division whose penalties have been approved, so that no sheet later drawn against one of them — the final sheet of the season included — publishes a total the recalculation has superseded. A round approved after a later one shall count in the later round's total, and a driver it takes over a limit is judged as above.
- The total recorded against a round shall be the driver's total **as at that round**: the points of every earlier round of the division whose penalties have been approved, and that round's own. It shall not be the season's total, so that a figure which looks wrong can be traced round by round. A total set at a return after an auto-sack (see Configuring, autosack) holds it to the figure set, whatever re-scores it. **A driver's total at a round, where they have none recorded there, is their latest up to it, as the sheet shows it, whether or not they raced it:** a reserve's is recorded only for the rounds they were placed into a seat for, and the sanctions and the warning judge on that latest total, so a reserve who sat out the round judged, or whom a correction to an earlier round took to a limit, is sacked or named as if they had raced it.
- It follows that a division's current total stands at its latest such round. Where a recalculation carries totals forward, the sheet posted shall be that of the latest round it recalculated, not of the round it was asked to recalculate from, and the limits shall be verified at the round judged: the latest round until the division's last round is approved, the round before it afterwards, and at the last round itself none.
- After the attendance total is posted, it shall be verified whether any driver has crossed the autoreserve limits; if they are deemed to have done so, they will be moved to the reserve team of the same division, as the command moving a driver moves them.
- After the attendance total is posted, it shall be verified whether any driver holding a committed seat in the division has crossed the autosack limits (a placement not yet committed is not judged, core specification, Ongoing placements); if they are deemed to have done so, they will be sacked: removed from all their driving roles in all divisions, full-time or otherwise, losing their driver role (the one automatically given out when a signup is approved). The sheet of every division they held a seat in shall then be posted again.
- **No sanction shall be applied at a division's last round.** Decided 2026-11-25 and 2026-12-04 (#722). A limit reached there applies neither the autoreserve nor the autosack, a driver with no race left in the division having nothing to be moved from, and an autosack not reaching a driver in a division that is finished even where they race on in another. The sheet still marks the limit as reached and its closing text is unchanged.
- **Every approval that can sanction shall first say whom it will.** Decided 2026-11-25 and 2026-12-04 (#722). The penalty review's prompt and approval question, and the appeals prompt of an amendment, its last stage, shall carry, after the pardons or the staged corrections, a warning headed "Attendance limits reached on approval (N):" with a line for each driver the approval will carry to or over a limit, counting the pardons staged and, on an amendment, the corrected classification, naming their points, the limit and the sanction: moved to Reserve, or sacked from every seat in every division. At a division's last round the line says that no sanction applies, this being the division's last round. A driver already in the Reserve team, where an autoreserve is concerned, a signed-off driver and a driver whose placement is not yet committed are not named, as they are not sanctioned; an autosack names a driver in the Reserve team as any other. An amendment's report stage, which sanctions nobody, carries none, nor is anything added where attendance is off, no limit is set or nobody reaches one. The manager can pardon first; the warning is advisory, the approval judging again when it runs. The `/results amend review` panel and the penalty commands' panel carry the same warnings of the approval of a change to a season's points and of a change to a penalty; the `/results amend review` panel carries one for each division, its heading naming the division ("Attendance limits reached on approval in Pro (N):").

### Sanctions that do not apply
- Every driver over a threshold shall be attempted, whatever befell the driver before them, and a sanction already applied shall never be undone. Where the sanctions are run by the "attendance sync" command, a sanction that fails shall never stop the others.
- **After a penalty review, an amendment's approval or the approval of a change to a season's points, each driver's sanction shall be a job of its own on the queue, and so shall its announcement.** Decided 2026-10-05, "Each sanction is a job"; for a change to a season's points, 2026-10-06, "As a round amendment". A sanction is its save, then, except for a test driver, who holds no roles, the change of the driver's roles, each a job of its own, an autoreserve being checked first, by a job of its own, that the driver can be moved (a reserve team exists and the reserve block can take them). A sanction that does not apply, a division with no reserve team included, or that Discord refuses a role change for, stops the queue until it is retried or a league admin discards it, and the drivers after it wait. A refused role change stops the queue with the sanction already saved and its announcement waiting; a retry changes the roles and posts the announcement, the driver never being sanctioned a second time. The roles are changed even once attendance has been turned off meanwhile, a sanction saved being owed its roles. A driver who has left the server is passed over, while one the bot cannot fetch for any other reason, or a role that is gone from the server, stops the queue. The bot tries it again on the queue's own schedule, and a league manager or admin may press Retry at once. A retry applies only what is owed, a driver already sacked never being sacked a second time, nor one already moved to the reserve team moved there a second time. While the bot is still trying it, the stop notice shall name the driver and the sanction and the reason, and no "attendance sync" command, a sync applying what the retry would apply.
- **A sanction a league admin discards shall go unapplied and the others shall go ahead.** It shall be named, with the driver and the sanction, in the log channel and in the approving manager's reply, ending with the "attendance sync" command that applies whatever is owed, naming the round the change concerned and never the last round, which a sync applies nothing at. Where the season is pending completion, and the sync is refused, it names amending the round again instead, as a discarded repost's notice does (decided 2026-12-07, #722). An autoreserve whose check was discarded is left unapplied and named the same way. **A sanction whose roles were not changed because a league admin discarded that job is applied, and shall be named as applied but with the roles still to change by hand**: the roles to take from the driver and those to give them, shown without pinging anyone, the announcement still posting; no "attendance sync" command is named for it, the driver being no longer a candidate. A sanction applied but not announced, its announcement discarded, shall be named as applied but not announced, and the lineup that could not be refreshed shall be named, to be posted with the next change to that division's drivers.
- A division with no reserve team shall be a failure of the autoreserve of each driver owed one, not a sanction silently passed over.
- Where any sanction did not apply, or applied but could not be announced, the log channel shall be told in one entry naming each driver, the sanction and the reason, ending with the "attendance sync" command that finishes the job; where the sanctions followed a review, an amendment or a change to a season's points, that entry is the approval's own `Incomplete` line, naming each driver and sanction, the reason being in the stop notice. The league manager whose action set the sanctions off — the approval of a penalty review, of an amendment, or of a change to a season's points — shall be told the same in the reply to that action, which shall no longer report a plain success.
- A run of the sanctions that cannot begin at all, the league's server being unreachable or the run failing outright, shall be reported the same way. After a review, an amendment or a change to a season's points, a discarded job that works out who is owed a sanction is such a run, named in the approval's `Incomplete` line and reply with the "attendance sync" command.
- **The sanctions shall not run at all upon a round whose attendance record is known to be wrong.** Where recording the round's attendance, or awarding its points, failed, the totals the thresholds are read from are unsound, and a driver could be sacked upon a number the bot has already established it cannot trust. The run shall be deferred and reported as such, and the "attendance sync" command shall both repair the record and apply whatever is then owed. A failure merely to *post* — a sheet, an announcement — does not make the record wrong and shall not skip the run, but where it stops the queue it delays the sanctions behind it until it is cleared. After a penalty review the record is saved in the same save as the penalties and points, so a record that fails fails the approval whole and no sanction is run upon it.

### Resynchronising attendance
- <NEW COMMAND> An "attendance sync" command shall be made available to league managers, which shall have as input a division name and a round number.
    - It shall be available only while the season is in one of the three ongoing stages, and only for a round whose penalties have been approved. It shall be refused otherwise, with nothing changed.
    - It shall be refused, with nothing changed, where any channel the recalculation posts to cannot be reached, as the approval of an amendment is: its attendance channel and its verdicts channel are judged by the permissions each needs, Attach Files included where that channel's pictures are on.
    - It shall be refused, with nothing changed, while a round of the division has an amendment of its results open, naming the round being amended and its channel. The recalculation would otherwise read that amendment's corrections before they are approved, and its sheet and sanctions would stand were the amendment then abandoned. Decided 2026-09-21.
    - It shall be a change on the queue: acknowledged at once, naming what it is doing, and the acknowledgement updated with its reply. Decided 2026-11-12.
    - It shall recalculate the attendance of every round of the division from the one given onwards whose penalties have been approved, from their results, and apply the sanctions owed, in one save that lands whole or not at all, judged at the round given as any correction is (see Updating attendance sheets): a sync naming the division's last round applies none, and one naming an earlier round applies what is owed at the latest approved round that is not the last, a discarded sanction included. Rounds before the one given shall be left alone. Decided 2026-11-12 and 2026-12-04 (#722).
    - It shall then post, as later jobs of the change, the banner heading the sanctions applied, raised only where the round's own banner does not stand last in its verdicts channel (see the image module specification, Verdict banner image generation), and the verdict announcing each, each lineup a sanction touches, and the sheet of the latest of those rounds, with that of each other division an auto-sack reached; a sheet, an announcement or a banner Discord refuses, or a lineup whose text it refuses, stops the queue. Once the save is made a stop, a restart or a Retry finishes the posts and never repeats the save. Decided 2026-10-10, 2026-11-12 and 2026-12-14.
    - It shall be safe to run again: a driver already sacked shall not be sacked a second time, nor one already moved to the reserve team moved there a second time, nor announced again, so a second run applies only what the first did not.
    - A sanction that cannot be applied shall be named and never stop the others, nor the recalculation, nor the queue; a sanction applied whose roles Discord refuses to change stays applied, the refusal noted in the host's log.
    - The reply shall list the sanctions applied and any still not applied, and the run shall be written to the log channel in one entry naming the division, the round and the number of sanctions applied, ending, where any did not apply, with each driver, sanction and reason and the "attendance sync" command that finishes the job.

### Posting a check-in call by hand
- <NEW COMMAND> An "attendance post-check-in" command shall be made available to league managers, which shall have as input a division name and a round number. Decided 2026-09-20 (#123).
    - It shall post the check-in call of the round given, as the scheduled call would have posted it, opening the round's attendance records with it.
    - It is a last resort, for a call the bot should have posted and did not. A round whose call never went out opens no attendance records, and is afterwards recorded as perfect attendance for the whole division; this is what allows a league to repair that. A league needing it routinely has a cause that has not been fixed.
    - It shall be available only while the season is in one of the three ongoing stages, and shall be refused otherwise, with nothing changed.
    - It shall be refused, with nothing changed, where the round is cancelled, there being no check-in to answer for it.
    - It shall be refused, with nothing changed, where the round's check-in is over: closed at its deadline, its call given up, or taken down a day after the round. No call is posted once a check-in is over, and the reply shall say so rather than send the manager to a log channel that holds nothing of it. Decided 2026-10-09.
    - It shall be refused, with nothing changed, where a check-in call for the round is already standing. The reply shall say that amending the round is what posts a call again, that being the path which carries every answer already given across. A second call standing beside the first would divide a division's answers between two messages.
    - Where the scheduled call posts while the command is running, the command shall post nothing on top of it and shall say so. A round shall never carry two check-in calls: the second would leave the first answerable by drivers and tracked by nothing, so its answers would be lost and its buttons never closed at the deadline.
    - It shall be refused, with nothing changed, before the moment the call was due to be posted. The scheduled call is still to come, and posting earlier would override the notice period the league configured.
    - It shall be refused, with nothing changed, once the check-in deadline of the round has passed, a call posted after it being one nobody can answer. Where the deadline is set to zero, and so disabled, the moment of the round itself shall be the boundary: a call shall not be posted for a round already under way or run.
    - The command shall be acknowledged as under way, and the acknowledgement updated with whether a call is standing once the queue has run it, and not merely that the command was accepted; and the run shall be written to the log channel either way.
    - A check-in call whose graphic could not be drawn, or was drawn without part of it, shall still be posted, as text or drawn without that part, and the log channel shall be told, naming the division and the round.
    - Where a check-in call fails to post, the log entry reporting it shall name this command, with the division and round already filled in.

## Test mode
- An "attendance test rsvp" command shall be available to league admins, which will take as its parameter the name of a division (mandatory). This will serve to set the RSVP status of fake drivers in test mode, and it is refused while test mode is off.
    - The command shall require the division to belong to a season in one of the three ongoing states and to have a check-in call currently posted; it shall be refused otherwise.
    - Where the division has more than one call posted, the command shall act upon the earliest whose deadline has not yet run, or upon the latest where every deadline has. Decided 2026-09-24 (#425).
    - The statuses shall be given in bulk through a modal, one entry per line in the form "<mention>, <status>", the status being one of "accept", "tentative" or "decline".
    - A driver omitted from the entries shall keep the status they hold. No entry shall return a driver to not having checked in.
    - An entry naming a driver without a profile, or without an attendance record for the round, or carrying a status that cannot be read, shall be reported and passed over; the remaining entries shall still be applied.
    - The check-in call shall be redrawn once after the entries are applied, as a job of the change queue, and the change shall be written to the log channel.
    - Test mode, the module and the check-in call shall be checked again when the entries are submitted. Where test mode or the module was disabled while the form stood open, or the call it was opened on is no longer the one the command would act upon, nothing shall be set and the refusal shall say why. Decided 2026-10-01.
- The test mode "advance" command shall fire the deletion of a round's check-in messages in its turn, as it fires the call, the last notice and the deadline. Decided 2026-09-24 (#425). Each step is asked of the change queue, and the reply says that the step is on the queue. A step the command asks shall be judged by no clock, the deadline that ends the check-in being the one it fires: a past-dated round's call shall be posted rather than given up, its last notice shall not be dropped for the scheduled deadline, and its deadline shall place the reserves on every answer held. A step already on the queue shall not be offered again. Decided 2026-10-21.
- While test mode is enabled, the bot shall post no check-in call late when it starts, and no last notice late either; the test mode "advance" command shall post the call and then the last notice in their turn. Decided 2026-09-24 (#429) and 2026-11-13.
