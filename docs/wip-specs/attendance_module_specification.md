# Attendance module
- [ATT-MOD-001] The attendance module asks the drivers of a division, before each round, whether they will race it. It places reserves in the seats left open, charges attendance points to those who did not answer or did not race, and moves to Reserve or sacks a driver whose points reach the league's limit.
- [ATT-MOD-002] Seasons, divisions, rounds, teams, seats, drivers, reserves, the change queue, the log channel and test mode are specified in [the core specification](core_specification.md); results, penalty reviews, amendments and verdicts in [the results module specification](results_module_specification.md); and the pictures a call, a sheet or an announcement may be posted as in [the image module specification](image_module_specification.md). This document cites them and does not restate them.
- [ATT-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them [COR-WHO-002]. A league admin may do whatever a league manager may.

## Switching the module on and off
- [ATT-MOD-004] The module shall be switched on by "module enable attendance" and switched off by "module disable attendance", each a league admin's command.
- [ATT-MOD-005] The module shall be off until a league admin first switches it on.
- [ATT-MOD-006] When the module may be switched on is set out in the core specification [COR-MOD-007].
- [ATT-MOD-007] It shall not be switched on while the results module is off. The refusal shall name the results module.
- [ATT-MOD-008] Switching on the module when it is already on, and switching it off when it is already off, shall be refused.
- [ATT-MOD-009] When it may be switched off is set out there too [COR-MOD-007].
- [ATT-MOD-010] Each refusal shall be judged when the command is given and again as the change queue carries it out.

### Switching on
- [ATT-MOD-011] The first time the module is switched on, it shall start from the default values of [ATT-SET-013]. Every later time it shall find its settings and each division's channels as they were left.
- [ATT-MOD-012] Switching it on shall check the check-in channel and the attendance channel it kept for each division [COR-MOD-013]:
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
- [ATT-MOD-031] Pardons staged in a review still open, an amendment's included, shall be dropped, and the review's prompt drawn again without them, the review carrying on.

### Withdrawing the calls
- [ATT-MOD-032] Switching the module off, on its own or with the results module, shall withdraw every check-in call standing in the season. The withdrawal is final for the season, since the module cannot be switched on again before it ends.
  - [ATT-MOD-033] The calls of rounds already raced or called off are withdrawn with the rest.
  - [ATT-MOD-034] Each division with a call standing shall first be told, once, in its check-in channel: that the attendance module has been switched off; that the check-in calls posted there are no longer valid; that there is nothing further to answer this season; and that no further attendance points will be charged.
  - [ATT-MOD-035] That note shall be posted silently, notifying nobody. A division with no call standing shall get none.
  - [ATT-MOD-036] Each call shall then be deleted, with its last notice and its reserve announcement, each from the channel it was posted in.
  - [ATT-MOD-037] A division whose check-in channel is no longer set shall have its calls deleted with no note, the log channel naming the division and the command that sets the channel.
  - [ATT-MOD-038] A deletion Discord refuses shall stop the change queue and be tried again. One a league admin discards shall be named, for deletion by hand.
  - [ATT-MOD-039] A note Discord refuses, or whose channel is set but no longer on the server, shall stop the change queue. Where a league admin discards it, the calls shall be deleted all the same.
  - [ATT-MOD-040] The reply to the command shall say that the calls still posted will be replaced by a note, where any stands.
- [ATT-MOD-041] Switching the module off shall withdraw in the same way, with the same note, every call of a completed season still standing. This holds whether or not another season has been started since.
- [ATT-MOD-042] The notice of a cancelled round still standing shall be deleted at once, with the calls. A division with no more than such a notice standing shall not be told that the module has been switched off.

## What the module needs of a season
- [ATT-MOD-043] While the module is on, confirming a season's placements shall be refused where a division has no check-in channel or no attendance channel set.
- [ATT-MOD-044] It shall be refused too where either channel is no longer on the server, or is one the bot cannot use as [ATT-SET-008] or [ATT-SET-009] requires, naming the division and what the bot lacks there.
- [ATT-MOD-045] Should auto-reserve be on all the same with a Reserve team holding no role, that shall refuse the confirmation of the season's configuration, the placements review and the season's approval. The refusal shall name both ways out: giving the Reserve team a role, or setting auto-reserve to 0.
- [ATT-MOD-046] The first confirmation of a season's placements shall be refused where a round's call, last notice or deadline has already fallen due, nothing being confirmed.
  - [ATT-MOD-047] One falling exactly at the moment of confirmation counts as passed.
  - [ATT-MOD-048] A cancelled round shall not be considered.
  - [ATT-MOD-049] What the refusal names is core's [COR-CNF-020].
  - [ATT-MOD-050] The league's remedy is to move the round or to shorten the notice. The bot shall neither post the call late nor confirm the placements without it.
- [ATT-MOD-051] The placements review shall report this, and shall withhold the button that confirms the placements while it stands.
- [ATT-MOD-052] The review and the confirmation shall judge it by the same rule, and the confirmation shall judge it afresh.

## What the reviews show
- [ATT-MOD-053] The configuration review, and the placements review made before the season's first confirmation, shall each show whether the module is on.
- [ATT-MOD-054] While the module is on, both shall show its three timings, its three penalties and its two limits, saying where the last notice or a limit is off.
- [ATT-MOD-055] While the module is on, and not while it is off [COR-REV-022], that placements review shall show each division's check-in channel and attendance channel beside its other channels,
  - [ATT-MOD-056] or that it has none.
- [ATT-MOD-057] The review of placements made again mid-season shall show none of these.
- [ATT-MOD-058] The module switched on or off, a setting changed or a division's channel changed after a review was made shall count as a change to the season, so that the review can no longer be confirmed [COR-REV-068].

## Concepts
- [ATT-CON-001] Check-in, or RSVP - The asking of a division's drivers, before a round, whether they will race it, and all that follows from it until the round's check-in is over.
- [ATT-CON-002] Call - The post in a division's check-in channel that asks for the answers, with the buttons that give them.
- [ATT-CON-003] Last notice - The post that reminds the full-time drivers who have not answered.
- [ATT-CON-004] Deadline - The moment before a round at which every driver's answer is locked and the reserves are placed.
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
- [ATT-CON-016] "Job", "stop", "Retry" and "Discard" are to be understood as the core specification has them [COR-QUE-002, COR-QUE-018, COR-QUE-030, COR-QUE-060, COR-QUE-061].

## Configuring the module
- [ATT-SET-001] Every command of this section is a league manager's.
- [ATT-SET-002] Each shall be refused while the module is off.
- [ATT-SET-003] A command given the value its setting already holds, a channel apart, shall change nothing and shall say so.

### Channels
- [ATT-SET-004] "attendance channel rsvp" shall set a division's check-in channel, in which its calls are posted, taking the division's name and the channel.
- [ATT-SET-005] "attendance channel attendance" shall set a division's attendance channel, in which its attendance sheet is posted, taking the same.
- [ATT-SET-006] The division shall be one of the season being built or raced, a season Pending completion included. Its name shall be matched whatever its capitals.
- [ATT-SET-007] Each shall be refused, in this order: where the module is off; where no season is live; where the season has no such division; where another setting uses the channel, naming it; where it is that channel already [COR-CHN-007]; and where the bot lacks a permission it needs there, naming each.
- [ATT-SET-008] The bot needs of a check-in channel View Channel, Send Messages, Embed Links and Read Message History, and Attach Files where the call could be posted with a picture. The command shall refuse a channel lacking any [COR-CHN-011].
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
- [ATT-SET-019] The call shall always come before the last notice, and the last notice before the deadline: the notice in days × 24 shall be more than the last notice in hours, which shall be more than the deadline in hours. A value that would break this shall be refused, the refusal naming each setting in words, with both values in hours.
  - [ATT-SET-020] Where the last notice is 0, the call shall still come before the deadline.
- [ATT-SET-021] The three timings shall be refused from the moment the season's placements are confirmed
  - [ATT-SET-022] until that season ends, Pending completion included.
- [ATT-SET-023] A timing shall be refused, in this order: where the module is off; where placements are confirmed; where the value is too low; and where the order of the timings would be broken.

#### The penalties
- [ATT-SET-024] A penalty may be changed at any time, save while the season is Pending completion, when it shall be refused, saying that the season is to be completed first.
- [ATT-SET-025] A penalty changed while the season is in one of its three ongoing stages shall apply to the whole season, as "attendance sync" given each division's first round whose penalties have been approved would apply it.
  - [ATT-SET-026] Every such round of every division shall be recalculated at the new value in the same save as the value.
  - [ATT-SET-027] A cancelled division shall be left as it stands.
  - [ATT-SET-028] Each division recalculated shall have its sheet posted again for its latest such round, and the sanctions then owed applied and announced, as after a sync.
  - [ATT-SET-029] A driver the new value takes to a limit at an earlier round shall be sanctioned once, at the latest round, save as [ATT-SAN-017] has it. A sanction already applied shall never be undone by a lowered penalty.
  - [ATT-SET-030] Its sanction announcements shall stand beneath a heading as the sync's do, as [ATT-SYN-014] has it.
- [ATT-SET-031] The change shall be refused, nothing being changed, wherever the sync of a division it recalculates would be refused: while an amendment of a round's results is open in it, or where a channel the recalculation posts to cannot be used.
- [ATT-SET-032] Its sanction announcements, lineups and sheets shall stop the queue where Discord refuses them, as the sync's do.
- [ATT-SET-033] The reply shall say that the attendance was recalculated, naming the divisions, and shall report the sanctions applied and not applied as the sync does.
  - [ATT-SET-034] Where any was not applied, the reply and the log channel shall end with the "attendance sync" command for each division with one.
  - [ATT-SET-035] A role change Discord refuses, and a post a league admin discards, shall be named in the reply and the log entry as [ATT-SYN-019] and [ATT-SYN-022] have it.
- [ATT-SET-036] Outside Pending completion, with no season in an ongoing stage or no round whose penalties have been approved, the value alone shall be saved.

##### Asking first
- [ATT-SET-037] A penalty command that would recalculate the season shall ask the league manager first, on a private panel with "⚖️ Change the penalty" and "Keep it". One that would save the value alone shall not ask.
- [ATT-SET-038] The panel shall open "Changing the no-show penalty to 4 recalculates the season and would sanction:", naming the penalty and the value, and shall then name each driver the new value would sanction, as [ATT-SAN-024] has it.
  - [ATT-SET-039] Where it would sanction nobody, it shall read "Changing the no-show penalty to 4 recalculates the season and would sanction nobody."
- [ATT-SET-040] A panel too long for one message shall be sent as several, the buttons on the last, nothing being cut.
- [ATT-SET-041] "⚖️ Change the penalty" shall close the panel, reading "✅ Confirmed. The outcome follows.", and carry the change out.
- [ATT-SET-042] "Keep it" shall close it, reading "↩️ Kept. Nothing was done from this confirmation.", and change nothing. A panel left to lapse shall change nothing, and shall say so and that the command is to be run again if it is still needed.
- [ATT-SET-043] The panel is advice: the change shall be judged again as it is carried out.

#### The limits
- [ATT-SET-044] Auto-sack and auto-reserve shall never both be on. Setting one to more than 0 while the other is on shall be refused, naming the command that switches the other off.
- [ATT-SET-045] A limit may be changed at any time, save while the season is Pending completion, when it shall be refused in the same way. Changing it shall sanction nobody by itself, and post nothing: the new limit applies from the next approval, penalty change or sync that judges the division.
- [ATT-SET-046] Auto-sack shall remove a driver from every seat they hold in every division, whichever division's points brought them to the limit. A league that wants a driver moved to Reserve only where they missed rounds shall use auto-reserve.
  - [ATT-SET-047] The reply to setting it to more than 0 shall say so, and shall name auto-reserve as the setting that acts upon one division alone.
- [ATT-SET-048] Setting auto-sack is a league manager's, although sacking a driver by command is a league admin's.
- [ATT-SET-049] Auto-reserve shall move a driver from their seat to the Reserve team of the same division. It shall not act upon a driver already in the Reserve team.
  - [ATT-SET-050] In a league that runs without reserves [COR-TEA-050], a value other than 0 shall be refused. Clearing the Reserve team's role is refused in its turn while auto-reserve is on [COR-TEA-047], so that the two never disagree.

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
- [ATT-CAL-015] The teams shall stand in the order core lists teams [COR-TEA-006], the Reserve team last and marked "*(Reserve)*". Within a team, drivers shall stand by seat.
- [ATT-CAL-016] A team with nobody seated shall read "*(no drivers)*".
- [ATT-CAL-017] A league that runs without reserves shall have no Reserve heading on its calls.
- [ATT-CAL-018] Each driver shall be shown as a mention, a test driver with their test name beside it.
- [ATT-CAL-019] The answer beside a driver shall be "()" where they have not answered, "(✅)" where they accepted, "(❓)" where they are tentative and "(❌)" where they declined.
- [ATT-CAL-020] Three buttons shall stand below the call: "✅ Accept", "❓ Tentative" and "❌ Decline".
- [ATT-CAL-021] Whenever the call is drawn it shall list the division as it is then seated. A driver placed in the division after the call went out is therefore listed on it, showing no answer until they give one,
  - [ATT-CAL-022] and one who has left the division is no longer listed.
- [ATT-CAL-023] A call posted for a round that already holds answers shall show them.
- [ATT-CAL-024] A call whose picture could not be drawn, or was drawn without part of it, shall still be posted, as text or drawn without that part. The log channel shall be told, naming the season, the division, the round and what fell back.
- [ATT-CAL-025] A call tried again after a stop shall be posted as text.

### The last notice
- [ATT-CAL-026] As many hours before the round as "rsvp-last-notice" sets, the bot shall post a last notice, reminding the full-time drivers who have not answered.
- [ATT-CAL-027] It shall be posted only where the round's call stands, and in the division's check-in channel as it is set when the notice is posted.
- [ATT-CAL-028] It shall name the drivers who have not answered team by team, in the order core lists teams [COR-TEA-006], and by seat within a team.
- [ATT-CAL-029] It shall name and notify only drivers who were called, hold a full-time seat and have not answered. A driver in the Reserve team shall never be named.
- [ATT-CAL-030] It shall say how long is left until the race, in a form Discord keeps current.
- [ATT-CAL-031] Where nobody is to be reminded it shall be posted all the same, saying that every full-time driver who was asked has responded and asking them to review their attendance, and shall notify nobody.
- [ATT-CAL-032] A notice whose moment came while the bot was running shall be posted however long the change queue takes to reach it, while the deadline is still ahead, and dropped after. One whose moment came while the bot was stopped is dealt with by [ATT-RST-005].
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
- [ATT-CAL-042] Where a round's deadline passes with no call standing, whether or not the bot restarts, the round shall count nothing against anyone and its check-in shall be over. The log channel shall be told so.
  - [ATT-CAL-043] The answers kept for it from an earlier call, and the reserves placed on them, shall be cleared, and the log channel shall be told so.
- [ATT-CAL-044] No call shall be posted for a round once its check-in is over, one that was waiting on the queue included.
- [ATT-CAL-045] A round's check-in is over once its deadline passes with no call standing, its call is given up, its posts are taken down a day after the round, the notice of its cancellation is given, or its call is taken down with its division's or its season's cancellation or with the module switched off.

### Taking the call down
- [ATT-CAL-046] 24 hours after a round's scheduled start, its call, its last notice and its reserve announcement shall be deleted, each from the channel it was posted in, whichever channel is set by then.
  - [ATT-CAL-047] This holds whatever has become of the season, a completed one included, save where test mode ends, as [ATT-TST-029] has it.
- [ATT-CAL-048] The answers recorded for a round shall be kept, whatever becomes of its messages.
- [ATT-CAL-049] A deletion Discord refuses shall stop the change queue. One a league admin discards shall be named in the log channel, for deletion by hand.
  - [ATT-CAL-050] A message already gone from Discord shall count as deleted.
- [ATT-CAL-051] The job that marks the round's check-in over shall not be discarded.
- [ATT-CAL-052] Wherever a call is taken down, its last notice and its reserve announcement shall be taken down with it.
- [ATT-CAL-053] Where Discord refuses to delete any message of a call being taken down, the log channel shall name it, for a league admin to delete by hand, unless the change that took it down names it itself.

### The call's picture drawn again
- [ATT-CAL-071] Where the zone, the clock or the date format of the pictures changes while the module and the check-in picture output are both on, each call standing with a picture, in a season neither completed nor cancelled, shall have it drawn again and swapped where it stands, before its deadline or after, the rest of the message being left alone.
  - [ATT-CAL-072] One that cannot be drawn shall leave the old picture standing, and be recorded in the log channel, naming the call.
  - [ATT-CAL-073] One whose change Discord refuses shall stop the queue until it is retried or discarded, the old picture standing meanwhile. A call whose message is gone shall be passed over.
  - [ATT-CAL-074] A call without a picture has none swapped, and switching its output on or off swaps none.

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
- [ATT-ANS-010] A driver may answer, and change their answer, until the deadline, and not after.
  - [ATT-ANS-011] The deadline is the same for every driver, one of the Reserve team included, whatever they have answered.
- [ATT-ANS-012] Where the deadline is 0, every driver may answer until the round's scheduled start.
- [ATT-ANS-013] An answer shall be judged by the moment it was pressed, and never by the moment it is saved. One pressed in time shall never be refused because the change queue ran late.

### What a press does
- [ATT-ANS-014] Every press shall be answered at once, to the presser alone: as under way, one after the lock included, or with the refusal where the presser or the call is found not to qualify as the button is pressed.
- [ATT-ANS-015] The acknowledgement shall then be updated with what became of it:
  - [ATT-ANS-016] "✅ Your RSVP has been updated to **✅ Accepted**.", or the answer given;
  - [ATT-ANS-017] "ℹ️ You are already marked as **✅ Accepted**.", where the driver already held that answer;
  - [ATT-ANS-018] where the deadline bars it, that the deadline has passed;
  - [ATT-ANS-019] that the check-in is no longer open, where the round has been cancelled or its call taken down; or
  - [ATT-ANS-020] where it could not be recorded, that it was not, that they are to tell a league manager, and that they are not to assume they are signed up for the round.
- [ATT-ANS-021] A press for the answer the driver already holds shall change nothing, however soon after another press, and shall leave the time a reserve accepted as it was.
- [ATT-ANS-022] The saving of an answer and the redrawing of the call shall be jobs of the change queue. The call shall be redrawn once for the answers that wait together.
- [ATT-ANS-023] A redraw Discord refuses shall stop the queue.
  - [ATT-ANS-024] Where a league admin discards it, the answer shall stand, the call showing the old one until it is next redrawn.
- [ATT-ANS-025] A driver shall never be told their answer was recorded where it was not.

### Looking up the answers
- [ATT-ANS-026] Every answer a driver gives shall be kept with the moment it was pressed, beside the answers before it and not in their place, so that a dispute over what was answered, and when, can be settled.
  - [ATT-ANS-027] The answers set with "attendance test rsvp" shall be kept in the same way, each at the time the form was read.
- [ATT-ANS-028] A press the deadline bars, or for the answer already held, shall be kept too, with why it was refused: the deadline had passed, or it was already their answer.
  - [ATT-ANS-029] One the deadline bars shall be kept with the moment it was judged against.
- [ATT-ANS-030] A press refused for any other reason shall not be kept, and nor shall one refused of a driver who holds no record for the round.
- [ATT-ANS-031] The answers kept go with the round's records: cleared with them where the call is given up, carried with them where the call is posted again, and discarded with them where the round or the driver is deleted.
- [ATT-ANS-032] "attendance answers", a league manager's command, shall list the answers of a round, taking the division's name and the round's number.
- [ATT-ANS-033] It shall be available from the confirmation of the season's placements until the season ends, Pending completion included. The answers of a completed season are not looked up.
- [ATT-ANS-034] It shall be refused while the module is off, where no such season is running, and where the division or the round is not found.
- [ATT-ANS-035] It shall list each driver who has pressed a button of the round's call, in the order of their first press, with:
  - [ATT-ANS-036] the answer standing, or that there is none, where every press of theirs was refused; and
  - [ATT-ANS-037] every press in the order it was made, with its date and time and, where it was refused, why and, where the deadline barred it, the moment it was judged against.
- [ATT-ANS-038] It shall then name the drivers who hold a record for the round and never pressed a button, as having never answered.
- [ATT-ANS-039] Where the round holds no records, it shall say that no check-in was recorded for it, its call never having been posted or having been given up.
- [ATT-ANS-040] The answers of a cancelled round shall be listed as any other's.
- [ATT-ANS-041] The reply shall be seen by the asker alone, and divided between messages where it is long, never inside one driver's presses.
- [ATT-ANS-042] It shall record nothing, and shall not wait on the change queue.

## Placing reserves

### At the deadline
- [ATT-RSV-001] At the deadline of a round, as many hours before it as "rsvp-deadline" sets, the reserves who have accepted shall be placed in the seats left open.
- [ATT-RSV-002] They shall be placed on the answers as they stood at the deadline, and against the seats as they stood at the deadline, however late the bot comes to it.
- [ATT-RSV-003] The deadline shall do three things, each a job of the change queue: place the reserves; lock the call; and announce who races for whom.
  - [ATT-RSV-004] The first shall not be discarded.
  - [ATT-RSV-005] Locking the call shall take its buttons off, for every driver. No redrawing of the call afterwards shall bring them back.
- [ATT-RSV-006] The seat each driver holds in the division at the deadline shall be recorded, as [ATT-PTS-010] has it.
- [ATT-RSV-007] In a league that runs without reserves when the deadline falls, the deadline shall record the seats and lock the call, and shall place nobody and post nothing.
  - [ATT-RSV-008] A role given to the Reserve team, or taken from it, after the deadline fell shall change nothing of this, however late the bot comes to it.
  - [ATT-RSV-009] The job that closes such a check-in shall not be discarded either, and shall be named for closing it.
  - [ATT-RSV-010] Full-time drivers are charged attendance points as ever.
- [ATT-RSV-011] A call deleted by hand before its deadline shall not stop it. The reserves shall be placed and announced, the log channel saying that the call was gone.

### Which seats are open
- [ATT-RSV-012] The seats of a team open to a reserve are those that are empty and those whose full-time driver has declined, is tentative or has not answered. The seat of a driver who accepted is never open.
- [ATT-RSV-013] A team shall be given no more reserves than it has seats open.
- [ATT-RSV-014] A seat held on a placement not yet committed shall count as empty.
- [ATT-RSV-015] A full-time driver placed after the call went out who has given no answer shall count as an empty seat, and not as a driver who has not answered, in the order below.
- [ATT-RSV-016] A team whose seats are all filled by drivers who have accepted shall be given no reserve.
- [ATT-RSV-017] The seat of a tentative driver may be given to a reserve. The tentative driver is not told.

### In what order
- [ATT-RSV-018] Teams shall be given reserves in this order:
  - [ATT-RSV-019] teams with no full-time driver seated at all;
  - [ATT-RSV-020] teams with a driver who has declined;
  - [ATT-RSV-021] teams with a driver who has not answered;
  - [ATT-RSV-022] teams with an empty seat beside at least one full-time driver;
  - [ATT-RSV-023] teams that have already been given a reserve for this round; and
  - [ATT-RSV-024] teams whose only open seats are those of tentative drivers, whether or not already given a reserve.
- [ATT-RSV-025] A team of the first four shall fall to the fifth as soon as it is given a reserve, so that none is given a second while another still needs one.
- [ATT-RSV-026] Between teams level in that order:
  - [ATT-RSV-027] the one lowest in the division's Constructors' Championship comes first, as it stands after the latest round, by number, that has standings, a team with no standing yet, as before the first round of a season, coming after every team that has one; and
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
  - [ATT-CHG-002] They are armed again only by an amendment, by "round rearm" or "season rearm", or where a cancellation or an amendment that had removed them is not carried through [COR-REA-001, COR-REA-012]. A round whose check-in is not armed asks nobody whether they are racing, places no reserves and charges nobody.
- [ATT-CHG-003] Each of the three shall be judged by one question: would it have been posted already, had the round always stood as it now does?
  - [ATT-CHG-004] Where it would not, it shall be armed for its new moment.
  - [ATT-CHG-005] Where it would, its moment shall not be honoured late and nothing shall be posted in its place, the call excepted, as the table below has it.
- [ATT-CHG-006] What becomes of the check-in shall depend on where the round, as amended, leaves it:

| Under the amended round | The round is moved | Only its circuit or format is corrected |
|---|---|---|
| The call's moment is still ahead | Allowed. A call standing is taken down, and the call is posted at its new moment. | Allowed. The call is posted at its moment, showing the correction. |
| The call's moment has passed; the last notice is ahead and has not been posted | Allowed. The call is posted at once where none stands, and posted again at once where one does. | Allowed, with the same result. |
| The call's moment has passed, and the last notice's has too or it has been posted; the deadline is ahead | Refused. | Allowed. The call is posted at once where none stands, and posted again at once where one does. |
| The deadline has passed | Refused. | Refused. |

- [ATT-CHG-007] An amendment refused because the deadline has passed shall leave every answer, and every reserve placed, as they are. Moving the round far enough out is the league's remedy for a circuit or a format that must be corrected so late.
- [ATT-CHG-008] Where the last notice is set to 0 the round has none, and only the call and the deadline shall be judged.
- [ATT-CHG-009] A round moved so far that its call's moment is ahead again shall be allowed even after its last notice has been posted.
- [ATT-CHG-010] A refusal shall say why, and the remedy:
  - [ATT-CHG-011] where the last notice's moment has passed, to move the round further out;
  - [ATT-CHG-012] where the last notice has been posted, to move the round far enough out that its call is still to come; and
  - [ATT-CHG-013] where the deadline has passed, to move the round further out.
- [ATT-CHG-014] The confirmation of the amendment shall say whether the call will be posted at once, or posted again at once keeping every answer.

### The answers and the reserves
- [ATT-CHG-015] Where a call is posted again at once, every answer already recorded shall be carried over, and drivers may change them as usual until the deadline.
  - [ATT-CHG-016] A driver of the division with no answer recorded shall be recorded as not having answered.
  - [ATT-CHG-017] An answer recorded for a driver no longer of the division shall be discarded.
- [ATT-CHG-018] Where a call is taken down to be posted afresh later, the answers given to it shall be kept, shown on the call when it is posted, and count.
- [ATT-CHG-019] Where a call is posted again, or taken down to be posted later, the reserves already placed for the round shall be placed afresh at its new deadline.

### Posting the call again
- [ATT-CHG-020] A call posted again shall carry what changed, the circuit, the format and the moment being named on it.
- [ATT-CHG-021] Taking the old call down and posting the new shall each be a job of the change queue. A message Discord refuses to delete shall stop the queue, and so shall a call it refuses, or one whose check-in channel is not set or is gone. A stopped post shall be tried again whole.
- [ATT-CHG-022] The earlier call shall be taken down before the one that replaces it is posted. Where a league admin discards its taking down, the new call shall be posted all the same and take its place, and the messages of the earlier one shall be named, to be deleted by hand.
- [ATT-CHG-023] Where posting it again fails, no call stands, but the answers given to the earlier one shall be kept, and shall count if a call is posted before the deadline. Where the earlier call was left standing, it shall stand with its answers, which count. The answers of drivers no longer of the division are excepted in both cases. The log channel and the notice of the stop shall say which it is.
- [ATT-CHG-024] Where the earlier call cannot be seen either, its message deleted or its channel gone, what is left of it shall be deleted or named and its answers kept, which count if a call is posted before the deadline. The log channel and the amendment's reply shall say that no call can be seen and that it is to be posted by hand with "attendance post-check-in" once the cause is cleared or the check-in channel is set, and never that the call was kept.
- [ATT-CHG-025] Where a league admin discards the post, the amendment's reply shall say what is left for the round: that the earlier call was kept and its answers count, or, where no call stands, that the call is to be posted by hand with "attendance post-check-in".
  - [ATT-CHG-026] The reply shall likewise name anything else of the check-in a discard left undone: buttons not taken off, an announcement not posted, or a message to be deleted by hand, with its link.

### An amendment that waited
- [ATT-CHG-027] Whether the call is to be posted shall be judged as the job that posts it runs. A round armed again, by an amendment or by command, after its change waited or stood stopped shall have what fell due meanwhile made good, as a restart does, under test mode too:
  - [ATT-CHG-028] a call whose moment has passed shall be posted, where none stands and the deadline is still ahead;
  - [ATT-CHG-029] where the deadline has passed with no call standing, none shall be posted: the round's check-in shall be closed, the log channel told, and the answers and the reserves placed that an amendment left behind cleared, so that the round counts nothing against anyone;
  - [ATT-CHG-030] a deadline that passed with the call standing shall be carried out; and
  - [ATT-CHG-031] a check-in due to be taken down a day after its round shall be taken down.
- [ATT-CHG-032] A call shall be posted only where none has been since the amendment took the old one down, or since the round was armed again, and where the check-in is not over. None shall be given up while one stands, one whose taking down was discarded included, or once the check-in is over.

## Cancellations
- [ATT-CAN-001] What this section asks shall be done only while the module is on, save as [ATT-CAN-008] has it.

### The notice
- [ATT-CAN-002] Where a round, a division or a season is cancelled, the bot shall post, in the check-in channel of each division told, a notice that it has been cancelled and that there is no check-in, or no further check-in, to answer.
  - [ATT-CAN-003] A round's shall also say that nobody is charged for it.
- [ATT-CAN-004] The notice of a division or a season shall mention the division's role and notify it. It is the one notification such a cancellation carries.
- [ATT-CAN-005] The notice of a round shall be posted silently, mentioning nobody.
- [ATT-CAN-006] A notice Discord refuses, or whose channel is set but no longer on the server, shall stop the change queue until it is retried or discarded.
- [ATT-CAN-007] The notice of a round shall be deleted 24 hours after the round's scheduled start, as its call would have been, unless its division or season is cancelled first [ATT-CAN-042]. The notice of a cancelled division or season shall stay.
  - [ATT-CAN-008] Where the module or test mode is switched off, or a season ends under test mode, before then, it shall be deleted at once.

### A round called off
- [ATT-CAN-009] Where the round's call stands, the notice shall be posted at once and the call taken down.
- [ATT-CAN-010] Where no call stands, the notice shall be posted at the moment the call would have been, in its place, while the deadline is ahead.
  - [ATT-CAN-011] Where that moment has already passed, the notice shall be posted at once, while the deadline is ahead.
  - [ATT-CAN-012] Once the deadline has passed, it shall not be posted at all, and the round's check-in shall be closed.
- [ATT-CAN-013] A notice due while the bot was stopped shall be posted late on the same terms, save under test mode, as [ATT-TST-028] has it.
- [ATT-CAN-014] Once the notice is given the round's check-in is over, and its call's moment shall bring nothing.
- [ATT-CAN-015] A notice posted at the call's moment that finds no check-in channel set, or that a league admin discards, shall be named in the log channel alone. One posted with the cancellation shall be named in the command's reply as well. Where the channel is not set, the command that sets it shall be given.

### Every session entered as not held
- [ATT-CAN-016] A round that ends cancelled because every session of it was entered as not held shall have its notice posted as it ends, in the same words.
- [ATT-CAN-017] Its call, its last notice and its reserve announcement shall stay until 24 hours after its scheduled start, unless its division or season is cancelled first, or test mode ends, as [ATT-TST-029] has it. An answer given on the call meanwhile shall be refused.
- [ATT-CAN-018] The round shall add nothing to any total.

### Taking the calls down
- [ATT-CAN-019] The call of each round a cancellation calls off shall be taken down after the notice, with its last notice and its reserve announcement, whether or not the notice could be posted.
- [ATT-CAN-020] The answers recorded for the round shall be kept.
- [ATT-CAN-021] A message Discord refuses to delete shall stop the queue until it is retried. One a league admin discards shall be named to them, to be deleted by hand.
- [ATT-CAN-022] Where a division or a season is cancelled, the call still standing of a round already raced, or of one that ended cancelled because every session of it was entered as not held, shall be taken down in the same way, without waiting out its 24 hours.
  - [ATT-CAN-023] Its answers shall be kept and its check-in be over.
  - [ATT-CAN-024] One left standing because its taking down was discarded when its own round was cancelled shall not be tried again [COR-CAN-032], and stays to be deleted by hand.

### The record of the check-in
- [ATT-CAN-025] The check-in of each round a cancellation calls off, and of one that ends cancelled because every session of it was entered as not held, shall be written to the log channel beneath the entry of the cancellation or of the round's ending. It shall be read before the round's call is taken down.
  - [ATT-CAN-026] It shall name every driver it recorded, grouped by accepted, tentative, declined and no answer and, where the reserves have been placed, each reserve with the team they were sent to or that they were on standby.
  - [ATT-CAN-027] A round whose call was never posted shall not be written,
  - [ATT-CAN-028] and nor shall one already raced when its division or season is cancelled.

### The sheet
- [ATT-CAN-029] Where a round, a division or a season is cancelled, and where a round ends cancelled because every session of it was entered as not held, the attendance sheet of each division told that has one standing shall be posted again:
  - [ATT-CAN-030] for its latest round scored; or
  - [ATT-CAN-031] where none has been, as the opening sheet, listing the drivers seated full-time when it is posted, on no attendance points.
- [ATT-CAN-032] As a picture, either shall show every cancelled round as cancelled. As text a sheet names no rounds, and so shows none.
- [ATT-CAN-033] It shall be posted at once with the cancellation, after the division's notice where that is posted at once, and shall never wait for a notice that waits for its call's moment.
- [ATT-CAN-034] The earlier sheet shall be deleted once the new one stands.
- [ATT-CAN-035] Where no attendance channel is set, or Discord refuses it, the sheet shall stop the queue, the notice of the stop naming, for a channel not set, the command that sets one. A retry shall post the text.
- [ATT-CAN-036] One a league admin discards shall be named in the reply and the log channel, with what puts it right:
  - [ATT-CAN-037] "attendance sync", while the season is being raced;
  - [ATT-CAN-038] amending the round again, while the season is Pending completion; or
  - [ATT-CAN-039] nothing, the earlier sheet standing, under a division's or a season's cancellation and for an opening sheet.
- [ATT-CAN-040] The deletion of an earlier sheet a league admin discards shall be named, to be deleted by hand.
- [ATT-CAN-041] A part of the new sheet left standing shall be named with its channel and its messages, to be deleted by hand.
- [ATT-CAN-042] Where a division or a season is cancelled, the notice still standing of a round of it called off or not held earlier shall be deleted at once, with the calls [ATT-CAN-022], without waiting out its 24 hours.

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
- [ATT-PTS-029] It shall be set by the placement that seats them again: a confirmation of placements, a seat confirmed at once, a move into the division or, for a driver moved to Reserve, a move within it to a full-time seat.
- [ATT-PTS-030] The points of every round raced before that placement shall count within that figure and never take the driver past it, whether the round was approved before it or after. A round counts as raced once its moment has passed or its results have begun to be entered.
- [ATT-PTS-031] Only rounds raced after it shall add to it.
- [ATT-PTS-032] Recalculating an earlier round shall score the total again within that figure.
- [ATT-PTS-033] Nothing shall be set for a driver sacked or moved to Reserve by command, for one seated again in another division only, or where the limit is off at that moment.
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
- [ATT-PAR-010] Who may give a pardon to whom, themselves included, is the results module specification's to say [RES-REV-004].

### Giving one
- [ATT-PAR-011] "Attendance Pardon", on the prompt of a round's penalty review, shall open a form at once, asking for the driver, the kind of pardon and the justification. The appeals review shall offer none.
  - [ATT-PAR-012] A round whose check-in holds no records shall open no form. The press shall be refused, saying so, and recorded.
- [ATT-PAR-013] The driver shall be chosen from a list of the drivers the round's check-in holds a record of, by name and in the order of names, a test driver by their test name, and one the server does not show by their Discord user ID.
  - [ATT-PAR-014] Where there are more than 25, the driver shall be typed instead: an account name, a test driver's test name, or a mention of any account the driver has held.
  - [ATT-PAR-015] A typed user ID, a name that matches nobody and a name that matches more than one driver shall be refused, the last asking for a mention instead.
- [ATT-PAR-016] The kind shall be chosen from a list of the three.
- [ATT-PAR-017] The justification shall be shown only in the log channel.
  - [ATT-PAR-018] It is required, and may be up to 300 characters long.
  - [ATT-PAR-019] One holding a role mention, "@everyone" or "@here", in any case, an emoji, or Discord markup shall be refused, saying why. A mention of a driver may stand.
- [ATT-PAR-020] A pardon that does not fit the driver's answer or the round's results, that is for a driver the round charges nothing, or that is already staged for that driver, shall be refused, naming the driver, the pardon and why.

### Until the review is approved
- [ATT-PAR-021] Staged pardons shall be shown with the staged penalties, on the review's prompt and on its approval message. A review that holds nothing but pardons is approved through that message, and approving it grants them.
- [ATT-PAR-022] Each staged pardon shall carry its own button removing it, until the penalty review is approved.
  - [ATT-PAR-023] Where more penalties and pardons are staged than the prompt has room for, the last shall get their buttons as earlier ones are removed.
- [ATT-PAR-024] Giving the round's results again shall discard the staged pardons with the staged penalties, and the log channel shall name both.
- [ATT-PAR-025] Once the penalty review is approved, no pardon shall be given for the round, save by amending it.

### Amending a round
- [ATT-PAR-026] The report stage of an amendment shall show the pardons the round already carries. Each may be kept or removed, changed by removing it and giving another, and further ones may be given, on the same terms, in that stage alone.
- [ATT-PAR-027] Once the amendment is approved the round shall carry exactly the pardons that stage held. One removed in it shall be removed from the round.
- [ATT-PAR-028] A pardon kept shall keep who gave it and when.

## The attendance sheet
- [ATT-SHT-001] The attendance sheet of a division lists its drivers with their totals, in the division's attendance channel. A division has one sheet standing at a time, save as [ATT-SHT-043] has it.

### Who is on it
- [ATT-SHT-002] The sheet shall list every driver seated full-time in the division, and every driver with a total recorded in it this season, whether or not they still hold a seat.
  - [ATT-SHT-003] A driver of the Reserve team with no total recorded shall not be listed until the round they are first placed for, and shall stay listed from then on.
  - [ATT-SHT-004] A driver who left the division before any round of theirs was scored shall not be listed.
- [ATT-SHT-005] Drivers shall be listed from most attendance points to least.
- [ATT-SHT-006] Drivers level on points shall be ordered by team, then by name, then by their Discord user ID,
  - [ATT-SHT-007] teams standing in alphabetical order, whatever their capitals, with the Reserve team after them and drivers who hold no seat after that.
- [ATT-SHT-008] Wherever the sheet orders drivers by name, it shall order them by the name the pictures draw for them [IMG-SHW-005], so that the text and the picture agree. A driver the server does not show, a test driver or one who has left, shall be ordered by the name the bot holds for them.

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
- [ATT-SHT-024] It shall notify nobody, as text or as a picture. As a picture it carries no text.
- [ATT-SHT-025] A text sheet too long for one message shall be posted as several, in order, with nothing cut and no driver's line divided between two. The sheet that follows shall replace all of them.

### When it is posted
- [ATT-SHT-026] Once a round's penalty review is approved, the sheet shall be posted with the updated totals.
- [ATT-SHT-027] The sheet that follows a penalty review, the approval of an amendment or a change to a season's points shall be a job of the change queue, posted after the verdicts, where there are any, and before the results and the standings [RES-REV-096, RES-AMD-077, RES-CHG-058].
  - [ATT-SHT-028] The sanctions come after it, so a sheet that stops the queue holds them back until it is posted or discarded. They are delayed, and never passed over.
  - [ATT-SHT-029] Where a sanction is then applied, the sheet shall be posted again after it, carrying the mark.
- [ATT-SHT-030] A recalculation shall post the sheet of the division's latest round whose penalties have been approved, and not of the round it was asked for.
  - [ATT-SHT-031] So shall the amendment of a round's results, which recalculates the round's attendance with the pardons it then carries.
- [ATT-SHT-032] The sheet of every other division a sacked driver sat in shall be posted again too,
  - [ATT-SHT-033] save one that has no round scored, whose opening sheet is left as it stands.
- [ATT-SHT-034] The earlier sheet shall be deleted once the new one is posted, by a job of its own. A deletion Discord refuses shall stop the queue, and one a league admin discards shall be named, for deletion by hand.
- [ATT-SHT-035] A sheet a league admin discards shall be named in the log channel and in the reply to the change that asked for it, with the "attendance sync" command, naming the division where it is another's. Where the season is Pending completion, it shall be named with amending the round again instead. A division that has been cancelled shall have its sheet named with no command, the earlier one standing.

#### The opening sheet
- [ATT-SHT-036] When a season's placements are first confirmed, each division shall be posted an opening sheet, listing every driver seated full-time in it on no attendance points.
  - [ATT-SHT-037] It shall be ordered by the name of the team, and by the name of the driver within a team.
  - [ATT-SHT-038] As text it shall be headed "Attendance — Opening Classification".
- [ATT-SHT-039] The sheet of the first round scored shall replace it.
- [ATT-SHT-040] It shall not keep the placements from being confirmed, and one division's shall not keep back another's. Each is a job of the queue: one Discord refuses stops the queue, and one a league admin discards shall be named by the confirmation.

#### The final sheet
- [ATT-SHT-041] When a season is completed, each division shall be posted a final sheet, holding the record as it stands at its latest round scored.
  - [ATT-SHT-042] As text it shall be headed "Attendance — Final Classification".
- [ATT-SHT-043] It shall be posted beside the sheet of the last round, and both shall stand.
- [ATT-SHT-044] A cancelled division shall have none,
  - [ATT-SHT-045] and neither shall one with no round scored.
- [ATT-SHT-046] It shall not keep the season from being completed, and one division's shall not keep back another's. Each is a job of the queue: one Discord refuses stops the queue, and one a league admin discards shall be named in the completion's reply and in the log channel.
- [ATT-SHT-047] Neither sheet is about a round, so a cancelled round shall keep neither from being posted.

#### Where it cannot be drawn or read
- [ATT-SHT-048] A sheet whose picture could not be drawn, or was drawn without part of it, shall still be posted, as text or drawn without that part. The log channel shall be told, naming the division and what fell back.
- [ATT-SHT-049] A sheet whose rounds or whose division's seats cannot be read shall not be posted at all. The sheet standing shall be left as it is, and the job shall stop the queue.
- [ATT-SHT-050] A cancelled round shall have no sheet of its own.
- [ATT-SHT-051] A sheet posted as text for want of its picture shall be recorded in the log channel, naming the season, the division and the round, or the occasion, with the problem and what puts it right:
  - [ATT-SHT-052] "attendance sync" while the season is being raced;
  - [ATT-SHT-053] the amendment of the round once the season is in Pending completion; and
  - [ATT-SHT-054] for an opening or a final sheet, and for one a division's or a season's cancellation posted, that nothing does [ATT-CAN-039].
- [ATT-SHT-055] Where a division has no driver to list, its sheet shall be posted as text.
- [ATT-SHT-056] A sheet tried again after Discord refused its picture shall be posted as text.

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
- [ATT-SAN-022] Every approval that can sanction shall first say whom it will. After its pardons or its corrections staged, the penalty review's prompt and approval message, and the appeals' prompt and approval message of an amendment, shall carry a warning headed "Attendance limits reached on approval (N):", with a line for each driver the approval will bring to a limit.
- [ATT-SAN-023] It shall count the pardons staged and, on an amendment, the corrected results.
- [ATT-SAN-024] Each line shall name the driver, their points, the limit and the sanction, as in "@driver — 7 points, limit 6: approving moves them to Reserve." or "approving sacks them from every seat in every division." A test driver's test name shall stand beside the mention.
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
  - [ATT-SAN-039] The roles shall be changed even where the module has been switched off meanwhile. No announcement shall then be posted.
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
- [ATT-SAN-049] Where the job that works out who is owed a sanction is discarded, it shall be named in the same way, with the "attendance sync" command, or, where the season is Pending completion, with amending the round again.

#### Where the record is wrong
- [ATT-SAN-050] No sanction shall be applied on a round whose attendance could not be recorded or whose points could not be charged. After a penalty review these are saved with the penalties, so that where they fail the approval fails whole.
- [ATT-SAN-051] A post that fails does not make the record wrong. It shall delay the sanctions behind it, and shall not pass them over.

### The announcement
- [ATT-SAN-052] Each sanction shall be announced once, in the verdicts channel of the division whose points brought it, notifying the driver. No other division a sack reaches is told.
  - [ATT-SAN-053] After a penalty review it shall stand beneath the heading of the round approved. After an amendment, a change to a season's points, a sync or a changed penalty, it shall stand beneath that of the division's latest round recalculated.
- [ATT-SAN-054] A move to Reserve shall be titled "Moved to Reserve", described as "Moved to Reserve due to accumulation of attendance points." and read: "<driver> has reached the N attendance point limit in order to be removed from their full-time seat. Therefore, they have been demoted to a reserve driver effective immediately, and their current full-time seat will be offered to another driver."
- [ATT-SAN-055] A sack shall be titled "Sacked", described as "Sacked due to accumulation of attendance points." and read: "<driver> has reached the N attendance point limit in order to be removed from their full-time seat. Therefore, they have been removed from all driving seats effective immediately, and their current full-time seat will be offered to another driver."
- [ATT-SAN-056] The sack of a driver in the Reserve team of that division, one full-time elsewhere included, shall read instead: "<driver> has reached the N attendance point limit in order to be removed from all driving seats. Therefore, they have been removed from all driving seats effective immediately."

## Resynchronising attendance
- [ATT-SYN-001] "attendance sync", a league manager's command, shall recalculate a division's attendance from a round onwards, taking the division's name and the round's number.
- [ATT-SYN-002] It shall be refused, nothing being changed:
  - [ATT-SYN-003] where the module is off;
  - [ATT-SYN-004] where the season is not in one of the three ongoing stages;
  - [ATT-SYN-005] where the division or the round is not found, or the division has been cancelled;
  - [ATT-SYN-006] while a round of the division has an amendment of its results open, naming that round and its channel;
  - [ATT-SYN-007] where the round's penalties have not been approved; and
  - [ATT-SYN-008] where, in any division of the season not cancelled, a channel a recalculation may post to cannot be used: an attendance channel or, while a limit is on, a verdicts channel no longer on the server, or lacking a permission the bot needs there. A channel not set at all shall not refuse it.
- [ATT-SYN-009] It shall be a change on the queue: acknowledged at once, naming what it does, and the acknowledgement updated with its reply.
- [ATT-SYN-010] It shall recalculate, from their results, every round of the division from the one given onwards whose penalties have been approved, and apply the sanctions owed, in one save that lands whole or not at all.
  - [ATT-SYN-011] Rounds before the one given shall be left alone.
  - [ATT-SYN-012] The sanctions shall be judged as [ATT-SAN-010] has it. A sync given the division's last round applies none.
- [ATT-SYN-013] It shall then post, each a job of its own: the heading over the sanctions applied; the announcement of each; each lineup a sanction touched; the sheet of the latest of those rounds; and the sheet of each other division a sack reached.
  - [ATT-SYN-014] The heading shall be posted only where the round's own does not stand last in the division's verdicts channel [RES-VER-026].
  - [ATT-SYN-015] Any of them that Discord refuses shall stop the queue.
  - [ATT-SYN-016] Once the save is made, a stop, a restart or a Retry shall finish the posts and never repeat the save.
- [ATT-SYN-017] It shall be safe to run again: a sanction already applied shall be neither applied nor announced a second time.
- [ATT-SYN-018] A sanction that cannot be applied shall be named, and shall stop neither the others, nor the recalculation, nor the queue.
  - [ATT-SYN-019] One whose roles Discord refuses to change stays applied, and shall be announced. The reply and the log entry shall name the driver, with the roles still to take from them and to give them by hand, and the entry shall read "Incomplete".
- [ATT-SYN-020] The reply shall say that the attendance was recalculated, naming the division and the round, and shall list the sanctions applied, or say that none was owed, and any still not applied, each with its reason.
- [ATT-SYN-021] The run shall be written to the log channel in one entry: the division, the round and how many sanctions were applied and, where any did not apply, each driver, sanction and reason, with the "attendance sync" command that finishes the job.
- [ATT-SYN-022] Where a league admin discards any of its posts, or the deletion of a sheet replaced, the reply and the log entry shall name each and what is to be done about it, and the entry shall read "Incomplete".

## What is recorded
- [ATT-LOG-001] What is recorded, and in what words, is the core specification's to say [COR-LOG-001, COR-LOG-004]. This section says what the module's own acts leave behind. An audit entry gives who made the change and, where a value changed, the old value and the new.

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
| A sanction is applied | naming the driver, the sanction, the division, the round, the total and the limit; a driver passed over is named too | yes, as the move or the sack it is |
| "attendance sync" | as [ATT-SYN-021] has it | for each sanction |
| A total is set at a return | beneath the line of the placement | yes |

- [ATT-LOG-002] The withdrawal of the calls shall be written to the log channel as the outcome "Check-in calls withdrawn" of the command the league admin ran, the attendance module's own or the results module's that took it with it. Beneath it shall stand the check-in of each call withdrawn: every driver, grouped by answer, and the reserves placed.
- [ATT-LOG-003] A refused command that would have changed something shall be written to the log channel with its reason. "attendance config show" and "attendance answers" shall record nothing.
- [ATT-LOG-004] "season status" shall show, for each round not called off, under the heading "Check-in", whether its check-in is not called yet, open, closed or cleared, with each of its steps: the call, the last notice, where there is one, the deadline and the clean-up. Which step is passed over, and how each is marked, is the core specification's to say [COR-ONG-009, COR-ONG-014]. While the module is off it shall show none of them.

## When the bot restarts
- [ATT-RST-001] A call that fell due while the bot was stopped shall be posted when it next starts, provided the round's deadline is still ahead. Drivers shall answer it in the time left. Under test mode it is not, as [ATT-TST-028] has it.
  - [ATT-RST-002] The log channel shall say that it was posted late, and when the deadline is.
- [ATT-RST-003] Where the deadline has passed as well, it shall not be posted, a call nobody could answer recording every driver as not having answered. The round's check-in shall be given up as [ATT-CAL-042] has it, and the log channel shall say that the round has no check-in.
- [ATT-RST-004] A round whose results have begun to be entered, or whose check-in is already over, shall be left as it stands.
- [ATT-RST-005] A last notice that fell due while the bot was stopped shall be posted when it next starts while the deadline is still ahead, and dropped after. Under test mode it is not, as [ATT-TST-028] has it.
  - [ATT-RST-006] Where the round's call fell due then too and has not yet been posted, the notice shall wait and be posted once the call stands.
- [ATT-RST-007] A deadline that passed while the bot was stopped shall be carried out when it next starts.
  - [ATT-RST-008] This holds while test mode is on too.
- [ATT-RST-009] So shall a check-in that fell due to be taken down.
- [ATT-RST-010] The buttons of every call standing shall answer again.
- [ATT-RST-011] These shall be done only while the module is on.
- [ATT-RST-012] A round that cannot be recovered shall stop none of the others. The log channel shall name each that failed.
- [ATT-RST-013] A pack shall leave every call, notice and sheet already posted where it is, and the bot shall no longer hold a record of any. Answers, attendance and points shall be kept with their rounds.
- [ATT-RST-014] A factory reset shall clean the check-in channel and the attendance channel of every division, as it does every channel the bot posts to.
- [ATT-RST-015] Completing or cancelling a season shall keep its answers, attendance, points, pardons and sanctions.
- [ATT-RST-016] Deleting a round or a driver shall delete theirs.
- [ATT-RST-017] Where two driver records are merged, as the core specification has it [COR-ACC-028], the attendance of the one absorbed shall pass to the one kept.

## Test mode
- [ATT-TST-001] The module shall work with the driver rosters created by test mode as with any other.

### Setting answers
- [ATT-TST-002] "attendance test rsvp", a league admin's command, shall set the answers of a division's drivers in bulk, taking the division's name.
  - [ATT-TST-003] It may set the answer of any driver who holds a record for the round, and not of test drivers alone.
- [ATT-TST-004] It shall be refused:
  - [ATT-TST-005] while test mode is off;
  - [ATT-TST-006] while the module is off;
  - [ATT-TST-007] where the division does not belong to a season in one of the three ongoing stages; and
  - [ATT-TST-008] where the division has no call standing.
- [ATT-TST-009] Where the division has more than one call standing, it shall act upon the earliest whose deadline has not been carried out, or upon the latest where every deadline has.
- [ATT-TST-010] The answers shall be given in a form, one to a line as "<mention>, <status>", the status being "accept", "tentative" or "decline".
  - [ATT-TST-011] "accepted" and "declined" shall be read as well, whatever the capitals, and blank lines ignored.
- [ATT-TST-012] A driver left out shall keep the answer they hold. No entry shall return a driver to not having answered.
- [ATT-TST-013] A line naming a driver without a profile or without a record for the round, or holding a status that cannot be read, shall be reported and passed over, the remaining lines being applied.
  - [ATT-TST-014] Each shall be reported by its number.
- [ATT-TST-015] It shall set an answer whatever the lock, the deadline having passed included. Reserves already placed shall not be placed again.
- [ATT-TST-016] The call shall be redrawn once after the answers are set, as a job of the change queue, and the change shall be written to the log channel.
- [ATT-TST-017] Test mode, the module and the call shall be judged again when the form is sent. Where test mode or the module has been switched off meanwhile, or the call it was opened on is no longer the one the command would act upon, nothing shall be set, and the refusal shall say why.

### Advancing
- [ATT-TST-018] "test-mode advance" shall carry out a round's call, its last notice, its deadline and its taking down a day after the round, each in its turn.
  - [ATT-TST-019] Where the last notice is set to 0 it shall not be offered.
- [ATT-TST-020] Each step shall be asked of the change queue, and the reply shall say that it is on the queue.
  - [ATT-TST-021] Where the queue drops the step, the reply shall say that it was not due.
- [ATT-TST-022] A step the command asks for shall be judged by no clock:
  - [ATT-TST-023] the call of a round dated in the past shall be posted, and not given up;
  - [ATT-TST-024] its last notice shall not be dropped for a deadline that has passed; and
  - [ATT-TST-025] its deadline shall place the reserves on every answer held.
- [ATT-TST-026] A step already on the queue shall not be offered again.
- [ATT-TST-027] For a round called off, the step offered shall be its cancellation notice, while it is owed, and then its taking down a day after the round.
- [ATT-TST-028] While test mode is on, the bot shall post no call, no last notice and no notice of a cancelled round late when it starts. The command shall post them in their turn.

### When test mode ends
- [ATT-TST-029] Switching test mode off shall delete at once every call standing, with its last notice and its reserve announcement, and the notice of every cancelled round, each deletion a job on the change queue.
- [ATT-TST-030] So shall a season ending while test mode is on, whether completed, cancelled or aborted.
- [ATT-TST-031] Clearing the bot's posts under test mode shall leave every call, last notice, reserve announcement, notice of a cancelled round and sheet the bot holds a record of.
