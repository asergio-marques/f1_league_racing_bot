# Results and standings module
- [RES-MOD-001] The results and standings module governs what a round produced: the results of its sessions, the points they confer, the penalties and appeals settled on them, and the standings of drivers and teams.
- [RES-MOD-002] What a division, a round, a team, a seat and a driver *are*, the stages of a season and the states of a round are specified in [the core specification](core_specification.md). What a graphic shows is specified in [the image specification](image_module_specification.md), and attendance in [the attendance specification](attendance_module_specification.md).

## Switching the module on and off
- [RES-MOD-006] While the module is off, every command under "results" shall be refused, and so shall a form opened before it was switched off.

### Switching on
- [RES-MOD-008] Switching the module on shall check each results, standings and verdicts channel its divisions kept while it was off [COR-MOD-013]:
  - [RES-MOD-009] one no longer on the server, or given to another setting meanwhile, shall be named for the league to set again, and the latter cleared from the module; and
  - [RES-MOD-010] one lacking what the bot needs of it shall keep the module off, the reply naming what it lacks.
- [RES-MOD-011] Switching it on, and each start of the bot while it is on, shall arm the undoing of an amendment left unapproved, so that one whose half-hour passes is put back without waiting for the next start.
  - [RES-MOD-012] Where that cannot be armed, the module shall stay on and the queue shall not stop. The reply shall say that the check that undoes an amendment left unapproved is not set, and that restarting the bot sets it, and the log channel shall record the failure, naming the kind of fault.

### Switching off
- [RES-MOD-013] The module may be switched off once the season's placements have been confirmed, so that a league that finds its results unworkable part-way through a championship is not held to it. It shall not be switched off in Pending completion [COR-MOD-007].
- [RES-MOD-014] Switching it off shall switch the attendance module off with it.
  - [RES-MOD-015] Where attendance has been switched on since the switching off was asked for, it shall be refused and nothing changed, the league admin being told to run it again.
- [RES-MOD-016] Where a season's placements are confirmed, or attendance is on, the league shall first be told what the switching off will destroy and what it will keep, and nothing shall be written until it is confirmed, with "🔌 Disable and delete the results" ("🔌 Disable both" where attendance is on) or "Keep it".
  - [RES-MOD-017] Where neither holds, nothing is at stake, and it shall be carried out without asking.
- [RES-MOD-018] Switching it off shall keep the points configurations, the season's own copy of them, the league's standings setting, and each division's results, standings and verdicts channels.
  - [RES-MOD-019] Whether each division shows its reserves is kept too.
- [RES-MOD-020] Switching it off once the season's placements have been confirmed shall destroy that season's results entire:
  - [RES-MOD-021] every result recorded and every standing worked out from them;
  - [RES-MOD-022] every results and standings message posted, the opening classification among them, each deleted from the channel it was posted in, even one the division's channel has been changed from since;
  - [RES-MOD-023] every penalty and appeal verdict announced, and the heading over its round's verdicts with it; and
    - [RES-MOD-024] The announcement of an automatic attendance sanction shall stay where it is, and so shall a heading that also stands over one.
    - [RES-MOD-025] Where an amendment stands open past its report stage, the announcements it was to replace are left standing, for the league to delete by hand.
  - [RES-MOD-026] every note this module posted that a round or a division was called off, in a results or a standings channel. A season's own note is kept, a season called off being an archive.
- [RES-MOD-027] An amendment still open shall be ended and its channel deleted, the round it was amending being destroyed with the rest.
- [RES-MOD-028] Every round of that season awaiting results, report verdicts or appeal verdicts shall be closed as having run without results, so that no round holds its division open and its season uncompletable.
  - [RES-MOD-029] A round whose moment has not yet come shall be left alone, and is closed by the passing of that moment.
  - [RES-MOD-030] The rounds shall be closed and the results erased in the same save as the module is switched off, so that a stop at any point leaves the season completable.
- [RES-MOD-031] A message or a channel Discord refuses to delete shall stop the queue and be tried again [COR-QUE-059].
  - [RES-MOD-032] Where a league admin discards it, the messages it would have removed, and the submission and amendment channels it would have deleted, shall be named with a link to each, for removal by hand, and not counted as removed.
  - [RES-MOD-033] Where a job is discarded after the switch-off itself, the league shall be told that the season can still be completed, and that some of its messages may remain for removal by hand.
  - [RES-MOD-034] Where the switch-off itself is discarded, nothing shall have been changed, and the league shall be told that the module is still on.
- [RES-MOD-035] The outcome shall give how many results and standings were erased, how many messages and verdicts removed, and how many rounds closed.

## What the module asks of a season
- [RES-MOD-036] While the module is on, confirming a season's placements shall be refused where:
  - [RES-MOD-037] a division lacks a results channel, a standings channel or a verdicts channel;
  - [RES-MOD-038] one of those channels is gone from the server, or lacks what the bot needs of it;
  - [RES-MOD-039] no points configuration is attached to the season;
  - [RES-MOD-040] one attached no longer exists in the league's store;
  - [RES-MOD-041] one attached awards no points in any session; or
  - [RES-MOD-042] the points of one attached are out of order, as set out under The order of the points.
- [RES-MOD-043] Every item missing or at fault shall be named on its own, with how to put it right, so that a season is never unconfirmable without its league being told why.
- [RES-MOD-044] What is asked of the points configurations shall be asked by both the configuration review and the placements review, and shall refuse the confirmation of each. Both reviews shall list every configuration attached, by name.
- [RES-MOD-045] A review and the confirmation it offers shall judge alike, and the review shall not offer the confirmation while a fault stands.
- [RES-MOD-046] The points shall be judged as the configurations stand at the moment the season's placements are first confirmed.
- [RES-MOD-047] What is asked of the points shall not be judged again where placements are confirmed mid-season. What is asked of the channels shall be [COR-CNF-014].
- [RES-MOD-054] While the module is on, the placements review made before the first confirmation shall show each division's results, standings and verdicts channels beside its other channels, or that it has none. While it is off it shall show none of them [COR-REV-022].

## When the commands may be used
- [RES-MOD-048] The commands that sync results or standings, show or hide reserves, and change a season's points act upon the season the server holds live. They shall be refused where the season is in Pending completion or has ended.
  - [RES-MOD-049] The season's points are then settled, and amending the results of a final round is the one correction still open, which reposts of its own accord.
  - [RES-MOD-050] A completed or cancelled season is an archive and shall never be changed.
  - [RES-MOD-051] The bot's own posts are not held to this: the latest standings posted again upon a cancellation are posted whatever the stage of the season.
- [RES-MOD-052] Amending mode shall not be switched on while the season is being set up.
- [RES-MOD-053] Where a line tells a league manager how to finish a repost, it shall name a command they can use: the two sync commands while the season is being raced, and amending the round again once it is in Pending completion.

## Concepts
- [RES-CON-001] Session - A part of a round for which results are recorded. There are four: Sprint Qualifying, Sprint Race, Feature Qualifying and Feature Race.
  - [RES-CON-002] On a round that is not a sprint round, Feature Qualifying and Feature Race are named "Qualifying" and "Race". Everything a league reads shall name a session as its round names it, and never by an internal code. The points commands use the four full names, a configuration belonging to no round.
- [RES-CON-003] Points configuration - A named set of points, giving for each kind of session the points of each finishing position and, for the two races, the points of the fastest lap and the lowest position that may earn them. The name identifies it.
- [RES-CON-004] League's store - The points configurations the league keeps, belonging to no season.
- [RES-CON-005] Season's store - The season's own copy of each configuration attached to it, taken when its placements are first confirmed. It is what the season scores by.
- [RES-CON-006] Staged points - A copy of the season's store, made when amending mode is switched on, in which changes are prepared until they are approved.
- [RES-CON-007] One configuration is chosen for each session of a round, so that a league may give partial points, as for a race that did not reach half its distance.
- [RES-CON-008] Lineup - The drivers who held a confirmed seat in the division when the round started, each with the team they held it in [COR-RND-023].
- [RES-CON-009] Paste - The message in which a league manager gives the results of one session.
- [RES-CON-010] Outcome - What became of a driver in a session: classified, did not finish (DNF), did not start (DNS) or disqualified (DSQ).
- [RES-CON-011] Submission channel - The private channel the bot opens for a round as it starts, in which its results are given and its two reviews worked.
- [RES-CON-012] First submission - The results of a round given for the first time.
- [RES-CON-013] Resubmission - The results of a whole round given again, from its penalty review, before that review is approved.
- [RES-CON-014] Amendment - The correction, by a league admin, of the results of a round already final.
- [RES-CON-015] Penalty review - The first of a round's two reviews, in which the reports lodged against its results are settled.
- [RES-CON-016] Appeals review - The second, in which the appeals against those are settled.
- [RES-CON-017] Sanction - A time penalty, whether seconds added or taken away, or a disqualification.
- [RES-CON-018] No further action - A finding that an incident was investigated and no penalty follows.
- [RES-CON-019] Penalty - What the penalty review decides of one driver in one session: a sanction, or no further action.
- [RES-CON-020] Correction - What an appeal decides: a sanction, the lifting of one, or no further action.
- [RES-CON-021] Verdict - The announcement, in the division's verdicts channel, of one penalty, one correction or one finding of no further action.
- [RES-CON-022] State of the results - One of three, which every results and standings post names:
  - [RES-CON-023] **Provisional Results** - every session is in and no sanction is applied.
  - [RES-CON-024] **Post-Race Penalty Results** - the penalty review is approved.
  - [RES-CON-025] **Final Results** - the appeals review is approved, and the round is settled.
- [RES-CON-026] The states the round itself moves through are set out in the core specification [COR-RND-007].
- [RES-CON-027] Raced round - A round that has results.
- [RES-CON-028] "The league's queue", "lane", "job", "stop", "Retry" and "Discard" are to be understood as the core specification has them [COR-QUE-002, COR-QUE-018, COR-QUE-030, COR-QUE-060, COR-QUE-061]. A round's submission and its reviews are worked on the round's lane, an amendment on a lane of its own, and everything else on the league's.
- [RES-CON-029] Results shall be kept indefinitely, save where the module is switched off mid-season, as set out under Switching off.

## Channels
- [RES-CHN-001] Each division shall have three channels of this module, each set by a command that takes the division's name and a channel:
  - [RES-CHN-002] the results channel, set by "results channel results", in which the results of its rounds are posted;
  - [RES-CHN-003] the standings channel, set by "results channel standings", in which its standings are posted; and
  - [RES-CHN-004] the verdicts channel, set by "results channel verdicts", in which its penalty and appeal verdicts are announced, and automatic attendance sanctions with them.
- [RES-CHN-005] Each command is a league manager's. When a division's channels may be set, and that no channel serves two purposes, are set out in the core specification [COR-CHN-020, COR-CHN-005].
- [RES-CHN-006] The bot needs, in each, View Channel, Send Messages and Read Message History, to post there and take its own posts down, and Attach Files where that channel's graphic could be posted as a picture: the results, the standings, a verdict or the heading over a round's verdicts.
  - [RES-CHN-007] The command setting a channel shall refuse one that lacks any of them [COR-CHN-011].
  - [RES-CHN-008] The checks made before a repost or an approval shall judge a channel by the same.

### Moving a results or standings channel
- [RES-CHN-009] Setting a results or standings channel to another shall save it at once, and carry across the posts already up: the results tables of the division, or its standings.
  - [RES-CHN-010] It shall carry no more than "results rounds sync" or "results standings sync" would post: the verdicts, the opening classification, the final classification, the notes of a round called off and the other kind of post stay where they are.
  - [RES-CHN-011] Each post shall be put up in the new channel before its old message is deleted from the channel it stood in.
  - [RES-CHN-012] The carry is a job of its own on the league's lane, so that a setting never stops the queue.
- [RES-CHN-013] Setting a channel for the first time shall carry nothing, nor shall replacing one that is gone or in which the bot lacks a permission, where the posts stood in it. Such a channel is always replaceable.
  - [RES-CHN-014] Where the posts still stand in an earlier channel, because a carry into the channel now gone is still waiting, they shall be carried from there into the replacement.
- [RES-CHN-015] A channel that still stands shall not be moved away from:
  - [RES-CHN-016] while an amendment of one of the division's rounds is open; nor
  - [RES-CHN-017] while the season is in Pending completion.
  - [RES-CHN-018] The refusal shall name the amendment and its round, or the season, and what lifts it, and change nothing.
- [RES-CHN-019] A carry that finds, as it starts, that it is no longer due shall be dropped, and the log channel shall say that nothing was carried, why, and in which channel the posts stay:
  - [RES-CHN-020] where the module was switched off, no post stays, the switching off having taken them down;
  - [RES-CHN-021] where the season has reached Pending completion, the posts stay for the rest of the season;
  - [RES-CHN-022] where an amendment has opened, the league may post them in the new channel by the sync command once it ends;
  - [RES-CHN-023] where the channel has been moved again, the later move carries them from where they stand; and
  - [RES-CHN-024] where the division is gone, nothing more is owed.
- [RES-CHN-025] A channel set back to the one the posts stand in shall carry nothing.
- [RES-CHN-026] A carry whose new channel has gone, or lacks what the bot needs of it, shall stop the queue, until the league sets the channel and presses Retry.
- [RES-CHN-027] A post Discord refuses shall stop the lane and be tried again. One a league admin discards shall be named in the log channel, the carry being recorded `Incomplete`, with the posts not carried and the sync command that posts them.
- [RES-CHN-028] A carry that is whole shall be recorded `Success`, naming both channels. The notices of a sync apply to its pictures.
- [RES-CHN-029] Where the carry could not be asked for, the channel shall stay set, and the reply shall say that the posts were not moved and name the sync command that posts them.

## Points configurations
- [RES-PTS-001] A league starts with no points configuration, and a position with no points set is worth 0, in every session.
- [RES-PTS-002] Every command under "results config" is a league manager's, save "results config remove", a league admin's.
- [RES-PTS-003] Those that work on the league's store need no season.
- [RES-PTS-004] Changes to the league's store shall reach every season whose placements are first confirmed afterwards, whether or not the configuration was attached when it was changed. Once a season's placements are confirmed, no change to the league's store reaches that season.
- [RES-PTS-005] A command that sets what the configuration already holds, a paste or an import included, shall change nothing and say so, and nothing shall be recorded beyond the line saying that nothing changed.
  - [RES-PTS-006] Where the request could not have been carried out in any case, as for a configuration not found or a fastest lap of a qualifying session, it is refused as ever.
  - [RES-PTS-007] Where the points are out of order, the reply to a command setting one position shall still name the positions at fault. That to a paste or an import that changes nothing does not.
  - [RES-PTS-008] A position with no points set holds no value: setting it, to 0 included, is a change.
- [RES-PTS-009] A position once set may be set to 0, but never unset. A limit on the fastest lap, once set, may be changed but never lifted.

### Adding and removing a configuration
- [RES-PTS-010] "results config add" shall add a configuration of the name given to the league's store.
  - [RES-PTS-011] A name already held shall be refused.
  - [RES-PTS-012] The name shall hold no role mention, "@everyone" or "@here", in any case, no emoji, no Discord markup and no mention of a member, as a division's name shall not.
  - [RES-PTS-013] It shall not be attached to a season by being added.
- [RES-PTS-014] "results config remove" shall delete a configuration from the league's store outright. Nothing puts it back.
  - [RES-PTS-015] It shall be detached from a season whose placements are not yet confirmed.
  - [RES-PTS-016] Where a season whose placements are confirmed holds it, the command shall be refused, naming the season and saying that it may be removed once that season has ended.
  - [RES-PTS-017] A completed or cancelled season keeps its attachment.
- [RES-PTS-018] Where a season whose placements are not yet confirmed holds the configuration, the command shall name that season, say, only where it is the last one attached, that the season will need another before its placements can be confirmed, and delete nothing until the league admin confirms. Where no such season holds it, it shall be removed without asking.
  - [RES-PTS-019] Where such a season has taken the configuration up since a removal was asked for without confirmation, the removal shall be refused as it comes to run, to be asked again.
  - [RES-PTS-020] The question is a private panel, which closes in place with no buttons. "🗑️ Remove it anyway" leaves it reading "✅ Confirmed. The outcome follows."; "Keep it", "↩️ Kept. Nothing was done from this confirmation."; and a lapse says that nothing was done from it and to run the command again for that configuration, naming it, if it is still needed.
  - [RES-PTS-021] A cancel and a lapse shall each be recorded in the log channel.

### Setting points one at a time
- [RES-PTS-022] "results config session" shall set the points of one position, taking the configuration, the session, the position and the points.
  - [RES-PTS-023] The position shall be 1 or more and the points 0 or more. A value out of range shall be refused at once.
- [RES-PTS-024] "results config fl" shall set the points of the fastest lap, taking the configuration, the session and the points, which shall be 0 or more.
- [RES-PTS-025] "results config fl-plimit" shall set the lowest position that may earn them: with a limit of 10, a driver finishing 11th earns nothing for the fastest lap. It takes the configuration, the session and the limit, which shall be 1 or more.
  - [RES-PTS-026] Where no limit is set, a driver in any position may earn them. A limit set alone confers no points.
- [RES-PTS-027] The fastest lap earns points in the two races alone: both commands shall refuse a qualifying session.

### Setting many positions at once
- [RES-PTS-028] "results config bulk-session" takes the configuration and the session, and opens a form in which many positions are given, one "position, points" to a line.
  - [RES-PTS-029] Blank lines are skipped. Where a position is given more than once, the last value stands and the reply shall say so.
  - [RES-PTS-030] The position shall be 1 or more and the points 0 or more.
  - [RES-PTS-031] The form takes 2,000 characters, and one with no position in it shall be refused.
- [RES-PTS-032] A paste is all or nothing. Every line is read and every check made before anything is written, and one line that cannot be read refuses the whole, every such line being given back in as many messages as the list takes.
  - [RES-PTS-033] Where a fault stops a paste part-way, nothing of it is saved. The member shall be told so, and to paste it again, and the queue goes on.

### Importing a file
- [RES-PTS-034] "results config xml-import" takes an existing configuration and an XML text, attached as a file or, where none is, typed into a form. It may set several sessions at once, each with any number of positions and a fastest lap with an optional limit.
  - [RES-PTS-035] The text holds a "config", with a "session" for each session set. A session holds its "type", a "position" with its number as "id" for each position set, and a "fastest-lap" with an optional "limit", the last two holding the points.
  - [RES-PTS-036] The type is "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race", in any case, whatever the format of any round.
  - [RES-PTS-037] The form takes 4,000 characters. A file shall be refused where it is empty, over 100 KB or not UTF-8 text.
- [RES-PTS-038] Whatever the text does not name shall stay as it stands: a session, a position, a fastest lap, or the limit of a fastest lap given without one.
  - [RES-PTS-039] Where a position is given twice in one session, the last value stands and the reply shall warn of it.
  - [RES-PTS-040] A session holding neither a position nor a fastest lap shall be passed over in silence.
- [RES-PTS-041] An import is all or nothing: anything wrong in it leaves the configuration untouched.
  - [RES-PTS-042] It shall be refused for an unknown session, points below 0, a position or a limit below 1, or a fastest lap on a qualifying session.
  - [RES-PTS-043] It shall be refused where it gives the same session twice, naming the session.
  - [RES-PTS-044] It shall be refused where the points it gives a session are themselves out of order, a position it does not name being left out of that judgement.
    - [RES-PTS-045] Where they are in order but leave the table out of order beside what it held, the import shall be saved, and the reply say so, naming every position at fault.
  - [RES-PTS-046] Several mistakes shall be listed one to a line in the log channel, none cut between two messages unless it is longer than a message by itself. A text that cannot be read is not then judged for order.
  - [RES-PTS-047] Where a fault stops it part-way, nothing of it is saved. The member shall be told so, and to run it again, and the queue goes on. The log line shall name the configuration it was writing.
- [RES-PTS-048] The reply shall give, for each session, how many positions were set, and the fastest lap and limit it now holds.
  - [RES-PTS-049] An import that names no session shall say that nothing changed.

### The order of the points
- [RES-PTS-050] Within one configuration and one session, no position shall be worth as much as or more than one above it, save where both are worth nothing. Two positions worth the same points, those being more than 0, are out of order.
  - [RES-PTS-051] A position never set counts as 0. A table that leaves one out above a position worth points is therefore out of order.
- [RES-PTS-052] A command that sets points shall carry the change out, and then say that the points are out of order, naming every position at fault. It shall not refuse the change, since a table being filled in passes through such states.
- [RES-PTS-053] The refusal falls when a table stops being a draft: at the reviews and the confirmations of a season's configuration and placements, and at the approval of a change to a season's points.
- [RES-PTS-054] A fault shall be worded alike wherever it is told: the two positions with the points of each, joined by "=" where they are worth the same and by "<" where the lower is worth more.

### Attaching a configuration to a season
- [RES-PTS-055] "results config append" shall attach a configuration to the season being set up, and "results config detach" shall detach one. Both shall be refused where there is no season, and once its placements have been confirmed.
  - [RES-PTS-056] A configuration the league's store does not hold shall be refused, and never be reported as attached.
  - [RES-PTS-057] One with no points set may be attached, to be filled in before the season is confirmed.
  - [RES-PTS-058] A season may have several.
  - [RES-PTS-059] Attaching one already attached shall change nothing and say so.
  - [RES-PTS-060] Detaching one that is not attached shall do the same.

### Listing and viewing
- [RES-PTS-061] "results config list" shall list the configurations a store holds, naming for each the sessions that have at least one position set, and marking as such those that have a fastest-lap bonus alone. One with neither shall be reported as holding no entries, rather than left out.
- [RES-PTS-062] "results config view" shall show one configuration of a store: all its sessions, or the one given.
  - [RES-PTS-063] For each session it shall give the points of each position, then the points of the fastest lap and its limit, where set.
  - [RES-PTS-064] A session with a fastest-lap bonus and no position set shall be shown too, saying that no positions are set.
  - [RES-PTS-065] Only where no session shown has either shall it say that no entries are configured.
  - [RES-PTS-066] Where every position set from one onwards is worth nothing, they shall be given on one line, as "P11+".
  - [RES-PTS-067] A position never set shall not be shown.
- [RES-PTS-068] Both shall take the store as a mandatory choice with no default, "Season" or "Server", since the two part company once a season's placements are confirmed.
- [RES-PTS-069] "Server", the league's store, needs no season.
- [RES-PTS-070] "Season", the season's store, shall be refused where there is no season, naming "Server" as the way to see the league's.
  - [RES-PTS-071] It is that of the league's latest season, a completed one included.
  - [RES-PTS-072] Until the season's placements are first confirmed, each configuration attached to it shall be listed and shown with the league's figures as they stand, those the season would take if confirmed then. The reply shall say that they are the server's, to be copied into the season when its placements are confirmed.
  - [RES-PTS-073] A configuration not attached to the season shall be refused as not in it.

## Changing a season's points
- [RES-CHG-001] A season's points may be changed while it is raced, by preparing the change in amending mode and then having it approved.
- [RES-CHG-002] Switching the mode, preparing changes and discarding them are a league manager's. Reviewing them, and so approving them, is a league admin's, since approval overwrites the season's points and nothing undoes it.
- [RES-CHG-003] Amending mode left on when a season reaches Pending completion cannot be switched off again. It shall not stand in the way of completing the season, and what is staged is never applied.

### Amending mode
- [RES-CHG-004] "results amend toggle" shall switch amending mode on and off. It is off by default.
  - [RES-CHG-005] It shall switch to the state opposite the one that stood when the command was run. Where that state already stands as it is carried out, it shall change nothing and say so.
  - [RES-CHG-006] It shall not be switched on while the season is being set up: such a season takes its points from the configurations attached to it, which "results config" changes.
- [RES-CHG-007] The staged points count as changed from the moment a command changes them until they are approved or reverted.
  - [RES-CHG-008] While they do, amending mode shall not be switched off.
  - [RES-CHG-009] Setting a value back by hand to what the season holds leaves them counted as changed.
- [RES-CHG-010] "results amend revert" shall put the staged points back to the season's.
  - [RES-CHG-011] Where nothing is staged, it shall change nothing and say so.

### Preparing the changes
- [RES-CHG-012] "results amend session", "results amend fl", "results amend fl-plimit" and "results amend bulk-session" shall change the staged points, each taking what the "results config" command of the same name takes, on the same terms.
  - [RES-CHG-013] A paste is all or nothing, as there.
- [RES-CHG-014] All of them, and "results amend revert", shall be refused while amending mode is off.
- [RES-CHG-015] The configuration shall be one of the season's.
  - [RES-CHG-016] Another shall be refused, naming those the season holds.
- [RES-CHG-017] Setting what is already staged, a paste of values already staged included, shall change nothing and say so, and shall not count as a change.

### The review
- [RES-CHG-018] "results amend review" shall show every value that differs from the season's, from what it is to what it would become: the points of each position, and the points and the limit of each fastest lap, each session by its full name, as "Feature Race".
  - [RES-CHG-019] It shall be seen by the member who ran it alone.
  - [RES-CHG-020] It shall offer "📝 Approve the changes" and "Keep it", the question beneath reading "Approve these changes? **Keep it** leaves them staged, with amendment mode still on."
  - [RES-CHG-021] Where it is too long for one message it shall be sent as many as it needs, the buttons on the last, nothing being cut.
- [RES-CHG-022] It shall be refused while amending mode is off.
- [RES-CHG-023] With nothing staged, it shall say so and offer no buttons.
- [RES-CHG-024] Under the changes it shall carry, for each division with a round whose penalties are approved, the attendance module's warning of each driver the change takes to or over a limit, judged at the division's latest round. Nothing is added where attendance is off or nobody reaches a limit.
- [RES-CHG-025] It shall show, beside the changes, every fault that would refuse their approval, so that each is seen while the decision is being taken:
  - [RES-CHG-026] the positions out of order;
  - [RES-CHG-027] the division and the channel at fault, with the command that repairs it;
  - [RES-CHG-028] the round being amended, and its channel; and
  - [RES-CHG-029] a fault that is no channel's, namely that the bot is no longer in the league's server, cannot read its own permissions there, or cannot read the season. It shall be named with its own next step and no channel command.
- [RES-CHG-030] It shall be refused at once, and post no panel, while an approval of the season's points is waiting, being carried out or stopped: "⏳ This points amendment is already being approved (job #N). If it has stopped, press Retry or Discard on its notice in the log channel." No job is named where only the approval's close is left.

#### How the panel ends
- [RES-CHG-031] Whatever ends it, the panel shall close in place, with no buttons, and say there what became of it.
- [RES-CHG-032] An approval leaves it reading "✅ Confirmed. The outcome follows."
- [RES-CHG-033] "Keep it" leaves it reading "↩️ Kept. Nothing was done from this confirmation." The staged points and amending mode stay as they are, and the log channel shall record a cancellation, naming who pressed it.
- [RES-CHG-034] It lapses after five minutes unanswered, saying that nothing was done from it and to run the command again if it is still needed. The staged points and amending mode stay, and the log channel shall record the lapse, naming who ran the command.
- [RES-CHG-035] A command that changes the staged points or amending mode shall close an open panel of the season, reading "ℹ️ The staged changes or amendment mode changed after this review was drawn, so it has closed. Nothing has been approved. Run `/results amend review` again."
  - [RES-CHG-036] The log channel shall record no lapse for it, but one line naming both members, "↪️ `/results amend review` started by … was closed by `/results amend session` from …", with "Nothing has been approved. Run /results amend review again." beneath.
  - [RES-CHG-037] A command that changes nothing leaves the panel open.

### Approving
- [RES-CHG-038] Approving shall overwrite the season's store with the staged points, discard them and switch amending mode off, score every raced round of every division again, and post its results and standings again.
  - [RES-CHG-039] It is a change of the queue, acknowledged at once with the number of its first job, the reply being updated with its outcome.
- [RES-CHG-040] An approval shall be made once.
  - [RES-CHG-041] A press while amending mode is off shall be refused and change nothing.
  - [RES-CHG-042] A press while another approval of the season is waiting, being carried out or stopped shall be refused at once, naming the job it waits on.
- [RES-CHG-043] An approval shall be of what its panel listed. Where the staged points are no longer those, at the press or as the approval is carried out, it shall be refused and change nothing: "❌ The staged changes are no longer those this review listed. Nothing was approved. Run `/results amend review` again."
- [RES-CHG-044] While an approval is waiting, being carried out or stopped, every other command under "results amend" shall be refused, naming the job, and change nothing. The refusal shall say to let it finish, or to press Retry or Discard on its notice, then try again.

#### What refuses an approval
- [RES-CHG-045] An approval shall be refused, changing nothing at all, unless everything it will do can be done. This shall be judged when it is pressed and again as it is carried out, before the season's points are overwritten.
  - [RES-CHG-046] The staged points shall be in order, by the rule a season's confirmation holds, and the refusal shall word the fault alike. The staged points stay, to be repaired.
  - [RES-CHG-047] Every results and standings channel set, a cancelled division's included, shall be on the server and hold what the bot needs of it.
  - [RES-CHG-048] Where attendance is on, the same holds of its attendance channel, and of the verdicts channel where an autosack or autoreserve threshold is set.
  - [RES-CHG-049] A channel a division has never been given is no fault.
  - [RES-CHG-050] No division of the season shall have an amendment of a round open, whose corrections the reposts would publish before they are approved.
  - [RES-CHG-051] A season that cannot be read shall be refused under a heading of its own, saying once that nothing was changed.

#### Carrying it out
- [RES-CHG-052] The season's points, the staged points, amending mode, the scores, the standings and the attendance recalculation shall be saved together or not at all. The reposts follow.
  - [RES-CHG-053] The attendance recalculation includes the running totals of every later round, and is applied entire or not at all.
  - [RES-CHG-054] Where a league admin discards the save, or a job it waits on, nothing shall be changed, and the reply shall say to run "results amend review" again.
- [RES-CHG-055] Every raced round shall be posted again, those of a division since cancelled included.
  - [RES-CHG-056] A round not yet raced has nothing posted for it, its standings included.
  - [RES-CHG-057] Each shall be posted under the state its results have reached. Changing a season's points moves no round to another state.
  - [RES-CHG-058] The attendance sheets, and the sanctions the change sets off, shall be posted in every division before any results and standings, so that the tables show the seats as the sanctions leave them.
- [RES-CHG-059] Each replacement shall be posted before the old message is deleted. A post that fails shall stop the queue and be tried again, and one a league admin discards shall be named under `Incomplete`, with the sync commands.
- [RES-CHG-060] Each driver's sanction shall be a job that stops the queue until it is retried or discarded, and never undoes the approval. One discarded shall be named in the reply and in the approval's `Incomplete` line, with the "attendance sync" command, as the attendance specification describes [ATT-SAN-042, ATT-SAN-043].
- [RES-CHG-061] An approval shall not be recorded as a success before the reposting it claims has been done.

## Submitting a round's results

### The submission channel
- [RES-SUB-001] At the start of every round, the bot shall create a submission channel for the round, in which its results are given.
  - [RES-SUB-002] None is opened for a round of a league that does not run the module, which ends as its moment passes [COR-RND-016].
- [RES-SUB-003] It shall stand in the category of the interaction channel.
  - [RES-SUB-004] It is named for the season, the division and the round, as "S1-pro-R3-results". The division's name is written in lower case, with hyphens for its spaces, without any character but a to z, 0 to 9 and the hyphen, and in no more than 24 characters.
- [RES-SUB-005] It shall be visible only to the bot and to holders of the manager role and of the league admin role, who may write in it.
  - [RES-SUB-006] Changing either role leaves the submission and amendment channels already open as they stand: the league gives the new role its access there, and takes away the old one's, by hand.
- [RES-SUB-007] The opening shall mention the manager role, and no other role.
  - [RES-SUB-008] It shall name the round, the division, the round's format and its sessions, and say how results are given.
- [RES-SUB-009] The channel is created as a job of the queue when the round's start comes, and its first session asked for in it. A round whose start falls while the queue is stopped stays not run, and can be cancelled, until the queue reaches it.
  - [RES-SUB-010] Discard shall be refused on that job, as on every job without which a round could never take results. Only Retry moves it.
  - [RES-SUB-011] The job shall stop where the division has no results channel, or its results channel is gone from the server, naming the command that sets one, until the channel is set and the job retried.
- [RES-SUB-012] The channel shall be deleted once the round is settled.
- [RES-SUB-013] Where the channel is deleted before the last session is entered, the bot shall at once open the submission again in a fresh one, and say so in the log channel. The sessions entered so far are cleared, and every session given again, as after a restart.
  - [RES-SUB-014] One deleted while the bot was stopped is dealt with likewise when it starts.

### Which sessions are asked for
- [RES-SUB-015] The sessions of the round shall be asked for one at a time, in the order Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race, each once the one before it is entered.
  - [RES-SUB-016] A round that is not a sprint round has no Sprint Qualifying and no Sprint Race.
  - [RES-SUB-017] An endurance round and a mystery round are asked for the same two sessions as a normal one.
- [RES-SUB-018] Each session's prompt shall name it and give the format of its lines, say that a team is given by its shorthand and, for qualifying, name the tyres, or, for a race, say what the `FL:` line is for.
- [RES-SUB-019] `CANCELLED`, in place of results, shall enter a session as not held.
  - [RES-SUB-020] It is read in any case, and only as the whole message.

### Who is heard, and when
- [RES-SUB-021] While a session is awaited, every message a league manager types in the channel shall be read as its results. A message of anybody else shall be passed over without an answer.
- [RES-SUB-022] Only the text of a message is read. An attached file is not, nor is a message edited after it was sent.
- [RES-SUB-023] A paste shall be marked at once as seen, and answered on its turn on the round's lane. The next session is asked for, or the refusal given, when its turn comes.
  - [RES-SUB-024] One typed in time counts though its turn waits. While the lane is stopped, the submission waits.
- [RES-SUB-025] A paste typed while an earlier one waits shall be turned away at once and deleted, with a note, which stays, that the earlier one is still waiting and this one was not taken.
- [RES-SUB-026] Where a session's results are not valid, the refusal shall be posted in the channel and the session asked for again.
  - [RES-SUB-027] A refusal too long for one message shall be sent as many as it needs, no mistake being cut between two unless it is longer than a message by itself.
- [RES-SUB-028] A session entered shall be answered as saved, or as cancelled, before the next is asked for.

### Choosing the points configuration
- [RES-SUB-029] Once the results of a session are accepted, the bot shall post a button for each of the season's points configurations, for one to be chosen for that session. The choice is kept with its results.
  - [RES-SUB-030] Where the season has only one, it shall be chosen without asking, and the choice stated.
  - [RES-SUB-031] Only a league manager may choose. A press by anybody else shall be refused and recorded.
  - [RES-SUB-032] In a submission the choice waits for as long as it takes.
- [RES-SUB-033] Until a configuration is chosen, the session is not entered: it may be pasted again, or entered as cancelled. Each paste accepted offers its own buttons, which enter that paste.
- [RES-SUB-034] The first press shall choose. A later one shall be refused, seen by its presser alone, naming the configuration chosen, and recorded.
  - [RES-SUB-035] So shall a press made while an earlier one's choice is still being made, saying that the configuration is being chosen.
- [RES-SUB-036] A choice refused or failed shall leave the buttons standing for another press, save where:
  - [RES-SUB-037] the session has been entered meanwhile, which closes the message; or
  - [RES-SUB-038] an amendment of the division, or the closing of the submission, stops the session from being saved. After an amendment the session shall be pasted again once it has ended; a submission that has closed takes nothing more.
- [RES-SUB-039] Once a session is entered, however it was, every other message offering its configurations shall close in place, with no buttons: "ℹ️ This choice is closed: the Feature Race of round 3 (Pro) has been entered."
  - [RES-SUB-040] A press on one that has not closed yet shall be refused, seen by its presser alone, as "ℹ️ The Feature Race of round 3 (Pro) has already been entered. Nothing was changed.", and recorded.
  - [RES-SUB-041] A press caught by the entry of its session while its choice waited shall close its message, and not offer the buttons again.
  - [RES-SUB-042] A message that is gone shall be taken as closed. One Discord refuses to close shall stop the round's lane.

### Where the round or its division is held
- [RES-SUB-043] While an amendment of a round of the division is open, no session shall be entered and no review approved for any other round of it. The refusal shall name the round being amended and its channel, and the submission stays open for another try once the amendment has ended.
- [RES-SUB-044] A submission closed by a cancellation shall take nothing more. Results or `CANCELLED` typed into it shall be refused and nothing saved.
  - [RES-SUB-045] A session whose save comes after that of the cancellation shall save nothing, and be answered that the round has been cancelled.
- [RES-SUB-046] A round may be cancelled while its submission has no session entered [COR-CAN-003]. The cancellation then closes the submission and deletes its channel.
  - [RES-SUB-047] It shall be refused once a session has been entered, with results or as not held. A paste still waiting for its points configuration does not count.

### Once every session is in
- [RES-SUB-048] A round's initial results shall not be posted, nor its penalty review opened, until every previous round of its division is final or cancelled. Its sessions may be submitted meanwhile.
  - [RES-SUB-049] Once they are all in, the submission channel shall say that the initial results cannot be posted yet, naming every round waited for. The message shall be replaced as those rounds change.
  - [RES-SUB-050] Once the last round waited for is final or cancelled, the bot shall by itself post the initial results and the standings and open the review, after that round's own posts, and take that message down.
  - [RES-SUB-051] Where several rounds wait, they shall go in the order of the rounds, each once the one before it is final.
  - [RES-SUB-052] A round whose every session was entered as not held has no initial results, and does not wait.
  - [RES-SUB-062] Nothing that posts a division's results or standings again shall post those of a round still awaiting results [COR-RND-009], and the latest raced round is judged without it. Its points are worked out again with the rest.
- [RES-SUB-053] Where the round waits for no previous one, the channel shall be told after the last paste of a first submission or a resubmission that the provisional results and standings are being posted, the penalty review following, with the number of the job and, where the queue is stopped, that they are posted once the stopped job is cleared. In a resubmission the job is the one that replaces the round's results.
- [RES-SUB-054] The round's results and standings shall be posted as Provisional Results, and its penalty review opened in the same channel, as set out under Reviewing a round's results.

#### Every session entered as not held
- [RES-SUB-055] A round whose every session is entered as not held shall have neither review. It shall end cancelled, by a job that shall not be discarded [COR-RND-018], and be announced as a round called off is.
  - [RES-SUB-056] The note of each session shall be posted in the results channel, no standings are worked out, and the submission channel is then deleted.
  - [RES-SUB-057] The channel shall first be told that no penalty review is needed.
- [RES-SUB-058] Where it is a resubmission that enters every session as not held:
  - [RES-SUB-059] the standings of the round from its earlier submission shall be withdrawn, and their messages deleted;
  - [RES-SUB-060] its earlier results tables give way to the notes of its sessions; and
  - [RES-SUB-061] the standings of the later rounds shall be worked out again without it and posted again, each by a job of its own, one a league admin discards being named for deletion or repost by hand.

## What a paste holds
- [RES-PAS-001] A paste gives one driver to a line, each line holding six fields separated by commas. The formats are the same for a first submission, a resubmission and an amendment.
  - [RES-PAS-002] Blank lines, and spaces around a field, are ignored.
  - [RES-PAS-003] The lines shall run in the order of their positions, from 1st to last. A paste whose lines do not shall be refused, naming the first line out of place.
  - [RES-PAS-004] A line still carrying the two columns of sanctions once pasted into an amendment shall be refused, saying that sanctions are now reviewed rather than pasted.
- [RES-PAS-005] "DNF", "DNS", "DSQ", "N/A", "Lap" and "Laps" are read in any case.

### What every line shall hold
- [RES-PAS-006] The position. The positions of a paste shall run from 1 with none missing.
- [RES-PAS-007] The driver, by a mention. A line that mentions nobody shall be refused.
  - [RES-PAS-008] The driver shall be of the round's lineup. The lineup alone decides, in a first submission, a resubmission and an amendment alike, and never the seats held when the paste is read.
  - [RES-PAS-009] A driver sacked, released or moved since the round started shall therefore be accepted, and a driver seated only afterwards refused.
  - [RES-PAS-010] A round moved ahead after it started is judged by the lineup taken at its new start [COR-AMD-034].
  - [RES-PAS-011] The driver may be mentioned by any account they have held, and is recorded under the one they use now.
  - [RES-PAS-012] A driver shall be on one line only, whichever accounts name them.
- [RES-PAS-013] The team, by its shorthand, in any case.
  - [RES-PAS-014] A role mention, "@everyone", a mention of a member or a typed Discord ID shall be refused, saying what it is and that a team is named by its shorthand.
  - [RES-PAS-015] It shall be the team the driver held a seat in when the round started. A driver who was a reserve then may be entered under any team but the reserve team.
  - [RES-PAS-016] It shall never be the reserve team, which fields no cars of its own: a reserve is recorded under the team they stand in for.
  - [RES-PAS-017] No more than two drivers shall be entered under one team in a session, a reserve standing in for it counted.
  - [RES-PAS-018] A team that holds no role, as roles stand when the paste is read, cannot be named, and its drivers cannot be entered.
  - [RES-PAS-019] The result is recorded against the team itself, and stays with it whatever its shorthand or role becomes.
- [RES-PAS-020] A driver shall be recorded under one team in every session of a round. A paste that puts them under another than an earlier session of the round records shall be refused, naming the driver, the team recorded and the session that records it.
  - [RES-PAS-021] This holds for a reserve too, who is otherwise free to stand in for any team.
  - [RES-PAS-022] A resubmission is judged against its own sessions, and not the results being replaced.
- [RES-PAS-023] Every time shall be written with a dot and exactly three digits of milliseconds after it, as "seconds.milliseconds", "minutes:seconds.milliseconds" or "hours:minutes:seconds.milliseconds". Seconds and minutes after a colon shall be two digits under sixty.
  - [RES-PAS-024] In qualifying a gap may be written with or without a "+" before it. In a race a gap to the winner shall carry the "+": a time without one is read as a total time.

### Qualifying
- [RES-PAS-025] The fields are Position, Driver, Team, Tyre, Best Lap and Gap:
  - [RES-PAS-026] `1, @Just Some Guy, HTL, Soft, 1:11.606, N/A`
  - [RES-PAS-027] `2, @Yet Another Guy, IND, Soft, 1:11.645, +0.039`
  - [RES-PAS-028] `3, @REALLY The Last One, KLO, N/A, DNS, N/A`
- [RES-PAS-029] Tyre shall be one of "Soft", "Medium", "Hard", "Intermediate" and "Wet", or be empty or "N/A", which records none and is no mistake.
  - [RES-PAS-030] Each is accepted under any of its spellings, whatever the case, spacing or punctuation, and is recorded by its name above: "Soft", "Softs" or "S"; "Medium", "Mediums" or "M"; "Hard", "Hards" or "H"; "Intermediate", "Intermediates", "Inter", "Inters" or "I"; "Wet", "Wets", "ExWet", "ExWets" or "W".
  - [RES-PAS-031] Anything else shall be refused, naming the five.
- [RES-PAS-032] Best Lap shall be a time, "DNF", "DNS" or "DSQ".
- [RES-PAS-033] Gap shall be "N/A" or a time, for every driver but the first, whose Gap is ignored whatever it holds.
  - [RES-PAS-034] Where Best Lap is "DNF" and Gap a time, and the first driver set a lap, the driver's best lap is that lap with the gap added.
  - [RES-PAS-035] The gap is otherwise not kept: the one posted is worked out from the best laps.
- [RES-PAS-036] The drivers shall stand in order of outcome: those that set a lap, then DNF, then DNS, then DSQ.

### Race
- [RES-PAS-037] The fields are Position, Driver, Team, Total Time, Fastest Lap and Time Penalties:
  - [RES-PAS-038] `1, @Just Some Guy, HTL, 46:23.569, 1:14.523, 0.000`
  - [RES-PAS-039] `2, @Yet Another Guy, IND, +5.321, 1:14.232, 3.000`
  - [RES-PAS-040] `3, @Running Out Of Ideas, IND, +1 Lap, 1:14.300, 0.000`
  - [RES-PAS-041] `4, @Last One, ECH, DNF, 1:15.098, 10.000`
  - [RES-PAS-042] `5, @REALLY The Last One, KLO, DSQ, N/A, 0.000`
- [RES-PAS-043] Total Time shall be, for the driver in 1st position, a time without a "+". For every other it shall be a time, a gap to the winner, laps behind, "DNF", "DNS" or "DSQ".
  - [RES-PAS-044] A time faster than the winner's shall be refused.
  - [RES-PAS-045] Laps behind are written "1 Lap" or "2 Laps", with or without a "+" before it. No laps behind, as "0 Laps", shall be refused.
- [RES-PAS-046] Fastest Lap shall be a time or "N/A", whatever became of the driver. Anything else shall be refused, naming the line and the value.
- [RES-PAS-047] Time Penalties, the penalties given in the game, shall be a time or "N/A", which stands for none.
  - [RES-PAS-048] The Total Time is taken to include them already.
- [RES-PAS-049] The drivers shall stand in order of outcome: those on the lead lap, then those lapped, then DNF, then DNS, then DSQ.
  - [RES-PAS-050] Among those lapped, nobody shall be fewer laps behind than a driver placed above them.
- [RES-PAS-051] Save that no time may be faster than the winner's, the order given is taken as it stands, and not checked against the times.

#### The `FL:` line
- [RES-PAS-052] Where two or more drivers share the fastest lap, a line `FL: <@user_id>`, the first or the last of the paste, shall say whose it is.
  - [RES-PAS-053] It overrides the comparison of times entirely, and changes no driver's Fastest Lap.
  - [RES-PAS-054] Without it, the paste shall be refused, naming the drivers who share the lap.
- [RES-PAS-055] A paste with an `FL:` line at both ends shall be refused, saying that only one may be given.
- [RES-PAS-056] So shall a qualifying paste with one, at either end or both, saying that the line is only for race sessions, with any mistakes in its lines listed after.
- [RES-PAS-057] So shall one naming a driver who is not in the results, or who has no Fastest Lap recorded.
- [RES-PAS-058] A race paste holding one `FL:` line and nothing else shall be refused for having no result lines alone.

### What a refusal says
- [RES-PAS-059] A refusal shall give every mistake that can be judged. A line that cannot be read, or a mistake of one kind, hides no other.
  - [RES-PAS-060] Every line that can be read shall be checked for a repeated driver, its driver and team, the team recorded in another session, and the two drivers a team. A driver listed twice counts once towards a team's two.
- [RES-PAS-061] Two checks shall wait, since they would otherwise report mistakes that are not there:
  - [RES-PAS-062] a missing position is reported only once every line can be read, and names only the first one missing; and
  - [RES-PAS-063] the order is judged only once every line can be read and the positions are sound. It names the first driver out of their group and, in a race, also the first lapped driver out of lap order.
- [RES-PAS-064] A mistake of the `FL:` line's driver shall be listed last, naming the driver by mention.
  - [RES-PAS-065] That the driver is not in the results is said only once every line can be read, and that they have no Fastest Lap, where they are listed twice, only where neither line has one.
  - [RES-PAS-070] That the fastest lap is shared is said only once every line can be read, and is listed last.
- [RES-PAS-066] A driver refused shall be told of as the round started, a team being given by its full name:
  - [RES-PAS-067] For a driver with no seat, "driver <@…> held no confirmed seat in this division when the round started."
  - [RES-PAS-068] For a driver entered under another team, "driver <@…> submitted as IND but held a seat in **Echo Racing** when the round started."
  - [RES-PAS-069] For one whose team holds no role, "driver <@…> held a seat in **Echo Racing** when the round started, but that team has no role, so it cannot be entered."

## Scoring
- [RES-SCO-001] The points of a driver in a session are those the configuration chosen for that session gives in the season's store: the points of their position and, in a race, those of the fastest lap where they earn them.
- [RES-SCO-002] Only a classified driver receives the points of their position. One who did not finish, did not start or was disqualified receives none.
- [RES-SCO-003] The points of the fastest lap shall go to its holder or to nobody. They are never passed on to the next fastest lap.
  - [RES-SCO-004] A holder who did not start, was disqualified, or stands below the lowest position that may earn them receives nothing. One who did not finish may still earn them.
  - [RES-SCO-005] The holder is the driver the `FL:` line names or, without one, the driver with the lowest Fastest Lap.
  - [RES-SCO-006] A session in which nobody has a Fastest Lap recorded confers none.
- [RES-SCO-007] The points a driver earns are theirs in that division alone. Racing in two divisions, a driver stands in each on what they earned there.
- [RES-SCO-008] They are the points of the team the driver raced for in that session too, as set out under Standings.

### What a sanction does to the order
- [RES-SCO-009] The seconds of a sanction are added to the driver's total race time, or taken from it.
  - [RES-SCO-010] The drivers classified on the lead lap shall then be ranked again by their total time, with every penalty counted: those given in the game, and those of both reviews. Two level on time keep the order they had.
  - [RES-SCO-011] Those lapped, those that did not finish and those that did not start shall follow in the order they had, whatever their seconds. Seconds given to one of them are recorded, shown and announced, and move nobody.
- [RES-SCO-012] A disqualified driver shall be ranked last in the session.
  - [RES-SCO-013] Several keep among themselves the order they had.
  - [RES-SCO-014] In qualifying, the drivers that set a lap shall then be ranked again by best lap, those without one following in the order they had.
- [RES-SCO-015] No further action re-orders nothing.
- [RES-SCO-016] No sanction changes a lap time or who holds the fastest lap, save as to whether the holder still earns points for it.
- [RES-SCO-017] The points shall be worked out again from the new positions, the points of the fastest lap being judged again with them.

## The posted results

### The results
- [RES-OUT-001] Once every session of a round is in, and it waits for no previous round, the results of each shall be posted in the division's results channel, one table to a session, in the order the sessions are run.
  - [RES-OUT-002] A table is posted as a picture or as text, as the image specification has it. What follows describes the text, and what both show.
- [RES-OUT-003] A qualifying table shows, for each driver, the position, the driver, the team, the tyre, the best lap, the gap, the sanction of each review and the points gained.
- [RES-OUT-004] A race table shows the position, the driver, the team, the time, the fastest lap, the penalties given in the game, the sanction of each review and the points gained, those of the fastest lap included.
  - [RES-OUT-005] It shall name who set the fastest lap, and the lap, whether or not it earned points, so that a lap set outside the points, in a race that confers none for it, or by a driver who did not finish is still shown. The points alone show whether it earned any.
  - [RES-OUT-006] Where the next fastest lap, named in place of a driver passed over [RES-OUT-007], is shared by drivers still in the running, nobody is named.
  - [RES-OUT-007] The driver named is the one who holds it, save that a driver who did not start or was disqualified is passed over, though the `FL:` line names them, the next fastest lap being named in their place. This passes no points on.
- [RES-OUT-008] Every posting of results or standings shall name a team by its name, never by a mention of its role.
- [RES-OUT-009] As text, a table names each driver by a mention, which notifies them, and a driver created by test mode by their test name beside it. It notifies nobody else. A picture notifies nobody.
- [RES-OUT-010] As text, a table is headed by the season, the division, the round and the session, with the state of the results beneath.
- [RES-OUT-011] A post too long for one message shall be sent as several, divided between two lines.

#### The values shown
- [RES-OUT-012] As text, a value that does not apply shall read "—". What a picture draws for one is the image specification's [IMG-RES-024].
- [RES-OUT-013] The best lap of a driver who did not finish, did not start or was disqualified shall read as that outcome, whatever lap is recorded for them. That of a classified driver with no lap does not apply, and as text reads "—".
- [RES-OUT-014] The gap of a qualifying table is worked out from the best laps: to the lap of the driver in 1st position or, where that driver has none, of the first driver holding one. The driver in 1st position, and a driver not classified, show none.
- [RES-OUT-015] The time of a race table is the winner's total time and, for every other driver, the interval to it; for a lapped driver, "+1 Lap" or "+2 Laps"; and for a driver not classified, their outcome.
  - [RES-OUT-016] Where the driver in 1st position has no total time, each shows their own.
- [RES-OUT-017] A time penalty shall be shown in seconds, signed, and as precisely as it was recorded: a whole number with no decimals, "+5s", and any other to three decimals, "+5.500s". It shall never be rounded.
  - [RES-OUT-018] The text and the picture shall show it alike.
- [RES-OUT-019] A disqualification given in a review shall read "DSQ" in the column of that review, and in that of the appeals where both gave one.
  - [RES-OUT-020] One lifted on appeal shall show in neither column. That of the penalty review shows the seconds it gave, if any, and that of the appeals the seconds given in its place, if any.

### The state shown
- [RES-OUT-021] Every posting of results or standings after a round shall carry the state its results have reached.
- [RES-OUT-022] The posting of a new state shall replace that of the one before it, rather than stand beside it.
- [RES-OUT-023] The results of a round given again shall be posted as Provisional Results, like any other's.

### A session not held
- [RES-OUT-024] A session entered as not held shall have a note saying so in place of its table, in its place among the tables.
  - [RES-OUT-025] It is posted with the round's Provisional Results, and taken down and posted again whenever the round's tables are.
  - [RES-OUT-026] In a resubmission, the table or note of each session shall take the place of the one it amends, the earlier coming down after it.

### Replacing what is posted
- [RES-OUT-027] Every replacement shall be posted before what it replaces is deleted, so that at worst the league keeps the older post rather than losing both.
- [RES-OUT-028] A post standing in a channel the division has since changed shall be replaced in its present channel, and then deleted from the one it stood in.
- [RES-OUT-053] Standings kept as text that fit one message, in the channel they stand in, are edited there instead of being replaced.
- [RES-OUT-029] A post Discord refuses shall stop the queue and be tried again, and the stop notice shall name what is posted and where, and no sync command, which would post a second copy. A picture refused shall be posted as text in the same try.
  - [RES-OUT-030] Where only one of the two standings cannot be drawn or posted as a picture, that one alone shall be posted as text.
- [RES-OUT-031] A post a league admin discards shall be named in the log channel, under an entry recorded `Incomplete` rather than `Success`, ending with the commands that post it once the cause is put right: "results rounds sync" and "results standings sync" or, where the season is in Pending completion, amending the round again.
  - [RES-OUT-032] The league manager whose approval it followed shall be told the same in their reply, in place of a plain success.
- [RES-OUT-033] A deletion or an edit Discord refuses, save because the message is already gone, shall stop the queue likewise. It shall never be passed over, nor met with a second table beside the old one. Where the message is gone, the replacement is posted afresh.
  - [RES-OUT-034] One discarded shall be named with a link to each old message it left, for deletion by hand; one discarded before it ever ran names the several messages it covers by number in their channel, and a single one by its channel.
- [RES-OUT-035] A channel a division has never been given shall not be reported: nothing is posted for it, and nothing is owed.
- [RES-OUT-036] Whatever becomes of the posts, what they show stands: the sanctions are applied, the state of the round moves on, and the standings are worked out again.

### Posting a division's results again
- [RES-OUT-037] "results rounds sync" shall post afresh the results of every session of every round of a division, in the order of the rounds, each under the state its round has reached, and delete the messages they replace.
  - [RES-OUT-038] It is a league manager's.
  - [RES-OUT-039] It shall be acknowledged at once, and the reply updated once done, saying that it synced or naming any table a league admin discarded.
  - [RES-OUT-040] It shall be refused while an amendment of the division is open and once the season is in Pending completion or has ended, and again when its turn comes.
  - [RES-OUT-041] With no round holding results, it shall post nothing and say so. With no results channel set, or one that is gone, it shall be refused.

### When something is cancelled
- [RES-OUT-042] Where a round, a division or a season is cancelled, the bot shall post in the division's results channel that no results will be posted for that round, or no further results for that division or season.
  - [RES-OUT-043] The note shall mention and notify nobody, and be posted only while the module is on.
- [RES-OUT-044] For a round, a second note, silent too, shall say in the division's standings channel that the standings do not change for it.
  - [RES-OUT-045] Both shall be posted at the round's own moment, in place of the opening of its submission, or at once where that moment has passed.
  - [RES-OUT-046] Neither shall be posted once the division is cancelled, the season completed or the module switched off.
  - [RES-OUT-047] A round ended cancelled for every session being entered as not held shall be given both as it ends.
  - [RES-OUT-048] One due while the bot was down shall be posted at once and, under test mode, left to "test-mode advance".
- [RES-OUT-049] A note that finds no channel set, or that a league admin discards, shall be named in the log channel, with the command that sets a channel not set. Where it was posted at once with the cancellation, the command's reply shall name it too. Discarding it never reopens a submission.
- [RES-OUT-050] The standings of each division told shall be posted again, as set out under Standings.
- [RES-OUT-051] The results and the standings of a round shall each be a job of its own. A picture of one that cannot be drawn does not touch the other. One that stops the queue holds back what follows it until it is retried or discarded.
- [RES-OUT-052] A table or the standings posted as text because Discord refused their picture shall be recorded in the log channel, with Discord's reason and with the command that posts the picture, or that none does [RES-STA-073].

## Reviewing a round's results
- [RES-REV-001] A round's results shall go through two reviews in turn, the penalty review and then the appeals review, each worked with buttons in the round's submission channel. No command applies a penalty.
- [RES-REV-002] Every control of both shall be a league manager's.
  - [RES-REV-003] A review belongs to no one manager: any league manager may remove, clear or approve what another staged.
- [RES-REV-004] Nobody shall give a sanction, a correction, a finding of no further action or an attendance pardon to themselves, a league admin included. Approving a review that holds one another league manager gave them is allowed.
  - [RES-REV-005] It shall be refused, saying why, and recorded in the log channel.
- [RES-REV-006] The states of a round, and what each event does in it:

| The round | Its review's controls | A message in its channel | A restart | "results rounds amend" | "round cancel" |
|---|---|---|---|---|---|
| Submission open, nothing accepted | None | Read as results | The submission is opened again | Refused | Closes the submission |
| Submission open, a session accepted | None | Read as results | Every session is cleared, and the submission opened again, unless a paste is in hand | Refused | Refused |
| Every session in, waiting for a previous round | None | Not read | The round goes on waiting | Refused | Refused |
| Awaiting report verdicts | The penalty review's | Deleted, with a reply | The review is posted again, what was staged being lost | Refused | Refused |
| A resubmission under way | "Cancel" alone | Read as results | The resubmission ends, and the penalty review is posted again, unless a paste is in hand | Refused | Refused |
| Penalty review's approval in hand | All refused | Deleted, with a reply | The approval is finished | Refused | Refused |
| Awaiting appeal verdicts | The appeals review's | Deleted, with a reply | The review is posted again, what was staged being lost | Refused | Refused |
| Appeals review's approval in hand | All refused | Deleted, with a reply, until the round is final | The approval is finished | Refused | Refused |
| Final | None: the channel is gone | | Nothing | Opens an amendment | Refused |

- [RES-REV-007] A message posted in the submission channel during a review shall be deleted, whoever wrote it, with a reply saying why.
  - [RES-REV-008] The reply mentions its author, and is itself deleted after eight seconds.
  - [RES-REV-009] While the round's lane is stopped, the message stands.
  - [RES-REV-010] A resubmission in progress is exempt.
- [RES-REV-011] Where the submission channel is deleted while the round is in either review, or waits for a previous round, the bot shall at once create a fresh one and post the review, or the word that it waits, in it again, saying so in the log channel. The round's results are kept, and what was staged is lost.
  - [RES-REV-012] One deleted while the bot was stopped is dealt with likewise when it starts.
  - [RES-REV-013] A resubmission under way ends, as at a restart, the earlier results kept.
- [RES-REV-014] A review shall name each session as the round names it, in its forms, its lists, its questions, its replies and refusals, and its log lines.

### Opening the review
- [RES-REV-015] Opening a round's review is a change of the queue, asked for when the last session is entered or, where the round waits for a previous one, when that wait ends, when a resubmission replaces the round's results, and when a resubmission is cancelled, lapses or fails.
- [RES-REV-016] The round's results and standings shall be posted first, as Provisional Results, after a resubmission included, and the penalty review's prompt after them. A post that fails stops the queue, and the prompt waits behind it.
  - [RES-REV-133] While another round of the division is being amended they shall be held back, and the prompt posted without them. After a resubmission the earlier tables stand meanwhile. Approving the reports posts them.
- [RES-REV-017] The opening is worked on the league's lane, and the prompt follows on the round's.
- [RES-REV-018] A post of the results or standings that is discarded shall be named, with the commands that post it, and the prompt shall still be posted.
- [RES-REV-019] Where the save that opens the review, or the post of its prompt, is discarded, the review shall be opened again at once, a fresh prompt replacing the dead one.
  - [RES-REV-020] No table of the round's shall be posted again where all of them went out. Where one was discarded too, all shall be posted afresh, replacing those that went out.
  - [RES-REV-021] Where it was the save, nothing was changed, and the reply shall say so and that the review is being opened again.
- [RES-REV-022] Discard shall be refused on the jobs that ask for the review again, on those that close its opening, either approval or the opening of the appeals review, and on the one that marks a resubmission. Discarding one would leave the round in its review with no prompt until the bot restarts. It shall likewise be refused on the jobs that replace a deleted submission channel: without them the round would have no submission channel, or, before its last session is entered, take no results, until the bot restarts.
- [RES-REV-023] Where a table's post or the prompt's is discarded, the opening shall be recorded `Incomplete` rather than `Success`, naming each table not posted, with the commands that post it, and the prompt as being posted again. Where both were, the tables shall be named as posted again with the review, and no command given.
  - [RES-REV-134] So shall an opening whose results and standings were held back, saying that they were not posted, which round is being amended, and that approving the reports posts them. A review that a restart brings back in its own channel adds no such line. Where the submission channel is replaced meanwhile, the log channel shall say it once: in the replacement's entry, or in that of a manager's opening that found the channel deleted.
- [RES-REV-024] An opening the round no longer needs, since it is cancelled or final, its submission channel has been closed or it has moved on, shall be dropped. One that finds that channel deleted shall have it replaced, as set out above, and one that finds it unusable shall stop the queue, for the channel to be put right and Retry pressed.

### The penalty review
- [RES-REV-025] The prompt shall carry the staged penalties, the staged pardons, and the buttons "Add Penalty", "No Penalties / Confirm", "Approve", "Resubmit Initial Results" and "Attendance Pardon", with one to remove each entry staged.
  - [RES-REV-026] It shall also name the round and the division, say that the interim results are posted or, where not all were posted with the review, say so and that approving posts them, and list the drivers in the round's results, each once under their current account.
  - [RES-REV-027] A pardon shall be listed by driver and kind, its justification being left to the log channel.
  - [RES-REV-028] It shall warn of the sanctions approving applies: after the pardons, the attendance module's warning of each driver the approval takes to or over a limit, the staged pardons counted, so that they can be pardoned first. It is redrawn as a pardon is staged or removed, and says that no sanction applies where the round is the division's last. Nothing is added where attendance is off or nobody reaches a limit.
- [RES-REV-029] A prompt has room for a limited number of the buttons that remove: nineteen on the penalty review's, the penalties' before the pardons', and twenty on the appeals review's. The entries beyond are listed and applied like the rest, and gain a button as others are removed.
- [RES-REV-030] Neither a prompt nor an approval message shall notify anybody it names.
- [RES-REV-031] A prompt or an approval message too long for one message shall be sent as many as it needs, nothing being cut, its buttons on the last. All of it shall be kept, redrawn, replaced and taken down together.
- [RES-REV-032] "Attendance Pardon" stages a pardon, as the attendance specification sets out [ATT-PAR-011].
  - [RES-REV-033] While the attendance module is off it shall be refused, saying so.
  - [RES-REV-034] Where that module is switched off while pardons are staged, they shall be dropped and the prompt redrawn without them, the review carrying on.

#### Giving a penalty
- [RES-REV-035] "Add Penalty" shall open a form at once, holding the session, the driver, the sanction, a description and a justification. Closed without being submitted, it leaves no trace.
- [RES-REV-036] The session is chosen from those of the round.
  - [RES-REV-037] One entered as not held is not offered.
- [RES-REV-038] The driver is chosen from a list of the drivers in the round's results, of any session, each once under their current account, by name and in the order of names, whatever their case, two of one name by their Discord user ID. A driver created by test mode is listed by their test name.
  - [RES-REV-039] Where the round has more than 25 drivers, the driver is typed instead: an account name, a test name or a mention of any account the driver has held. A typed Discord user ID, a name that matches nobody and a name that matches more than one shall be refused, the last asking for a mention instead.
  - [RES-REV-040] A driver may be given one whatever has become of their seat since.
- [RES-REV-041] The sanction field shall take "DSQ", a whole number of seconds, positive or negative, or "NFA" for no further action. Fractions of a second shall be refused.
  - [RES-REV-042] It is read in any case, and seconds may carry a "+" and a trailing "s": `5`, `+5`, `5s`, `-3s`.
  - [RES-REV-043] No seconds shall be refused, pointing to no further action.
  - [RES-REV-044] For a qualifying session only "DSQ" and "NFA" are accepted.
  - [RES-REV-045] A negative sanction shall be refused where it takes back more than the time penalties the driver carries in that session, what is staged in the same review counted, or where it would make their total time negative.
  - [RES-REV-046] Those they carry are the penalties given in the game and those of both reviews.
  - [RES-REV-047] Removing a staged entry, in either review, shall be refused where it would leave the driver with more time taken back than penalties, saying which negative sanction to remove first.
- [RES-REV-048] The description and the justification are both mandatory, and both are published in the verdict.
  - [RES-REV-049] Neither shall be longer than 200 characters or, while verdicts are posted as pictures, the image module and its verdict output both being on, than 1,000.
  - [RES-REV-050] One holding a role mention, "@everyone" or "@here", in any case, shall be refused. A mention of a driver stands.
  - [RES-REV-051] One holding an emoji, the server's own or a standard one, shall be refused, naming it. A symbol that is text by default, such as a tick, a star or an arrow, is no emoji.
  - [RES-REV-052] One holding Discord markup shall be refused, quoting it: formatting (bold, italics, underline, strikethrough, code, spoilers), a heading, quote or subtext line, a masked link, and a mention of a channel, a time or a command. A list and a bare link are no markup.
  - [RES-REV-053] Each refusal shall say which of the two texts is at fault.
- [RES-REV-054] Everything shall be checked as the form is submitted. A driver absent from the results of the session chosen shall be refused, naming the session.
- [RES-REV-055] A driver may be given several sanctions in one session. Each is staged, applied and announced on its own, and seconds add up.
- [RES-REV-056] No further action finds that the incident was investigated and that no penalty follows. It shall alter no classification.

#### Staging
- [RES-REV-057] A penalty, a pardon or a correction staged, removed or cleared, and the prompt redrawn to show it, are jobs of the round's lane.
  - [RES-REV-058] One staged while the lane is stopped is kept, and shown once it clears.
  - [RES-REV-059] "Approve" shall be refused while a staging is still to be shown, and so shall an approval whose message was replaced meanwhile.
- [RES-REV-060] A redraw Discord refuses stops the lane.

#### Resubmitting the results
- [RES-REV-061] "Resubmit Initial Results" shall discard the staged penalties and pardons, take down the prompt and any approval message, and ask for the round's sessions again from the first, in the same channel.
  - [RES-REV-062] It shall be refused, and nothing discarded, where the submission channel no longer exists.
  - [RES-REV-063] The press shall be recorded as one entry in the log channel, naming who pressed and every penalty and pardon discarded.
- [RES-REV-064] The results already given shall stand, published and counted, until every session has been given again, and shall then be replaced all at once.
- [RES-REV-065] The new tables shall then be posted, save as [RES-REV-133] has it, each earlier one coming down once its replacement stands.
- [RES-REV-066] It shall carry a button "Cancel", a league manager's, which ends it at any step, the choice of a points configuration included, and posts the penalty review's prompt again. The earlier results are kept, and the penalties and pardons discarded are not restored.
  - [RES-REV-067] Once the prompt is back, "Resubmission cancelled. The earlier results stand." shall be posted in the channel, and the log channel shall record the cancellation, naming who cancelled, and saying that the earlier results stand and that the button is pressed again to start over.
- [RES-REV-068] However it ends, every message still offering its points configurations shall close in place, with no buttons: "ℹ️ This choice is closed: the resubmission ended." A press on one still standing shall be refused, and shall not enter its session in a later resubmission.
- [RES-REV-069] One fails where a league admin discards the job that replaces the round's results, or one that asks for a session. It shall end as a cancelled one does. Once the prompt is back, "Resubmission failed. The earlier results stand, and any session entered again was not kept. Press 🔄 Resubmit Initial Results to start over." shall be posted in the channel, and the log channel shall record it.
  - [RES-REV-070] Where it was the request the press itself makes, for the first session, the record shall be the button's failure, naming who pressed it and saying that the earlier results stand, and the reply to the press shall say that it failed.

#### Approving with no penalties
- [RES-REV-071] "No Penalties / Confirm" goes on with no penalty applied. It shall not approve, but post the approval message set out below.
- [RES-REV-072] Where penalties are staged, it shall first ask, in a private panel, whether they are to be discarded. The staged pardons are kept.
  - [RES-REV-073] The buttons are "🗑️ Clear and proceed with no penalties" and "Keep it", the question ending by saying so. The first leaves the panel reading "✅ Confirmed. The outcome follows.", and "Keep it" "↩️ Kept. Nothing was done from this confirmation."
  - [RES-REV-074] A lapse says that nothing was done from it and that "No Penalties / Confirm" is to be pressed again if it is still needed.
  - [RES-REV-075] It lapses after a minute.
  - [RES-REV-076] A press refused because the review has moved on closes the panel in the refusal's words.
  - [RES-REV-077] "Keep it" and a lapse shall each be recorded in the log channel.

#### The approval message
- [RES-REV-078] The approval message carries "Approve", which approves, and "Make Changes", which goes back to the review with what is staged intact.
  - [RES-REV-079] It lists what approving applies, the pardons staged included, without their justifications, and shall not say that nothing is staged while any is.
  - [RES-REV-080] It carries the prompt's warning of sanctions.
- [RES-REV-081] It shall be withdrawn when anything staged changes or "Make Changes" is pressed.
  - [RES-REV-082] A second shall replace the first, the new one being posted before the old is deleted, and only the buttons of the last shall act. A post or a deletion Discord refuses stops the round's lane, what stood being left.
- [RES-REV-083] Where the submission channel can no longer be reached, "No Penalties / Confirm" shall be refused, saying that the approval message could not be posted, and start nothing.

#### Approving the penalties
- [RES-REV-084] "Approve", on the prompt, shall approve at once what is staged. It shall be unavailable while no penalty is staged, whatever pardons are.
- [RES-REV-085] Approving shall:
  - [RES-REV-086] apply every penalty staged and grant every pardon;
  - [RES-REV-087] work out again the positions, the times and the points of the sessions affected, and the standings of the round and of every later one;
  - [RES-REV-088] announce one verdict for each penalty, and for each finding of no further action;
  - [RES-REV-089] post the round's results and standings again as Post-Race Penalty Results; and
  - [RES-REV-090] open the appeals review in the same channel.
- [RES-REV-091] An approval with nothing staged does the same, with no verdict to announce.
- [RES-REV-092] What it writes shall be saved together: the penalties, the points, the round's attendance, the standings and the round's new state. A failure of any of them shall change nothing, leave the review open and stop the queue, so that a round is never published as approved with its old points.
  - [RES-REV-093] Once a league admin discards that job, the reply shall say that nothing was changed and to press "Approve" again, and the review shall be opened again at once.
- [RES-REV-094] The round's attendance is part of that save, since the automatic sanctions are judged by it. A failure to record it therefore fails the approval whole, and the league manager is told as above.
  - [RES-REV-095] A sheet or an announcement that fails leaves the record right, and shall not be reported as though the record were at fault.
- [RES-REV-096] The posts shall follow in this order: the verdicts under one heading; the attendance sheet, and the sanctions with the lineups they change; the results and the standings, so that the tables show the seats as the sanctions leave them; and last the appeals review's prompt.
  - [RES-REV-097] One Discord refuses stops the queue and is tried again, save the appeals review's prompt, which stops the round's lane alone.
  - [RES-REV-098] An attendance sheet or a lineup whose channel is not set stops the queue, naming the command that sets it.
- [RES-REV-099] The prompt and the approval message shall be taken down once the results and standings stand.
  - [RES-REV-100] While they are being posted, a notice in the channel says that they are being updated.
- [RES-REV-101] The league manager shall be told at once, seen by them alone, that the approval is under way, with the number of its job, and the reply shall be updated once it is done: "Round 3's reports are approved (Division 1): 2 penalties applied. Its appeals review is posted below."
  - [RES-REV-102] It shall name the pardons granted where only those were staged, say so where nothing was, and say what was not done where a job was discarded.
- [RES-REV-103] A second approval pressed while the first is waiting, being carried out or stopped shall be refused, as shall every other control of the review.
- [RES-REV-104] One asked before a newer prompt replaced the one pressed, or while the division is being amended, shall be refused when it comes to run.
- [RES-REV-105] A restart while it is in hand shall finish it, every verdict being announced once.

### The appeals review
- [RES-REV-106] The appeals review's prompt carries the corrections staged, the buttons "Add Correction", "No Changes / Confirm" and "Approve", and one to remove each correction.
  - [RES-REV-107] It shall also name the round and the division, and say that the post-race penalty results are posted.
- [RES-REV-108] "Add Correction" opens the form "Add Penalty" does, which takes and refuses the same values, no further action included, and takes "LIFT" besides, in any session.
  - [RES-REV-109] A correction adds to what the penalty review decided, and is how that is overturned: a penalty of seconds is taken back with a negative sanction.
  - [RES-REV-110] An appeal shall be able to lift a disqualification given in the penalty review, with "LIFT" as the sanction. The driver is ranked again as they were before it, any seconds they were given still counting, and the verdict says that it was rescinded.
    - [RES-REV-111] "LIFT" followed by seconds, as "LIFT +5s", shall lift the disqualification and give a time penalty in its place, as one correction with one verdict. The seconds shall be a whole number above 0, and shall be refused for a qualifying session, where "LIFT" stands alone.
    - [RES-REV-112] "LIFT" shall be refused in the penalty review, and for a driver with no such disqualification. One that came with the pasted results is corrected by amending the round.
- [RES-REV-113] "No Changes / Confirm" shall post an approval message, as "No Penalties / Confirm" does, and leave the round in its review with nothing posted again until that is approved.
  - [RES-REV-114] With nothing staged it reads "✅ **No corrections staged.** Approve to finalise the round with no correction applied."
  - [RES-REV-115] Where corrections are staged, it shall first ask whether they are to be discarded, in a private panel as the penalty review's: "🗑️ Clear and proceed with no corrections" or "Keep it", each closing it in the same words, and a lapse naming "No Changes / Confirm".
  - [RES-REV-116] Once confirmed, the corrections are cleared, and the approval message is posted after it.
  - [RES-REV-117] Where the submission channel cannot be reached, the press shall be refused before anything is cleared, saying that the approval message could not be posted.
- [RES-REV-118] "Approve", on the prompt, shall approve at once the corrections staged.
  - [RES-REV-119] It shall be unavailable while none is.
- [RES-REV-120] Approving shall apply every correction, work out again the positions, times, points and standings as the penalty review's approval does, post the round's results and standings again as Final Results, announce one verdict for each correction, make the round final, and delete the submission channel.
  - [RES-REV-121] The results and standings shall be posted first, then the verdicts under a heading of their own, and the channel deleted last.
- [RES-REV-122] The corrections, the points, the standings, the round's final state, what becomes of its division and the closing of its submission shall be saved together, before any post. A stop afterwards leaves a final round with no review to restore, which a restart finishes.
  - [RES-REV-123] Where that save is discarded, the appeals review shall be opened again at once, as the penalty review is.
- [RES-REV-124] Where the division is then done, the season's passage to its next state shall be asked for as a change of its own.
- [RES-REV-125] The league manager shall be told at once that the approval is under way, with the number of its job. Its outcome shall read "Round 3's appeals are approved (Division 1): 1 correction applied. The round is final.", naming any job discarded.
  - [RES-REV-126] The channel being deleted, and the reply with it, the outcome shall be told in the interaction channel, as one line naming the round, the division and who approved, mentioning nobody, followed by anything not done and the notices of the pictures.
  - [RES-REV-127] A reply in a channel the approval has deleted shall not be updated, nor an error recorded for it.
- [RES-REV-128] A control of the appeals review shall act only while the round awaits its appeal verdicts. A second approval pressed while the first is in hand shall be refused, corrections being applied once, and once an approval is under way or done every other control shall be refused, saying why, and stage nothing.
- [RES-REV-129] Where its prompt cannot be posted once the penalties are approved, the round's lane shall stop at the post.
  - [RES-REV-130] Where a league admin discards it, the reply to that approval, while it can still be updated, shall say that the reports are approved and that the appeals review could not be posted, the approval shall be recorded `Incomplete`, and the appeals review shall be opened again at once.

### A control out of its time
- [RES-REV-131] A control of the penalty review shall act only while the round awaits its report verdicts. Once they are approved, while a resubmission is collecting, or once a newer prompt has replaced the one pressed, a button or a form of it shall be refused, saying why, and change nothing.
- [RES-REV-132] After a restart, every button of the prompt or approval message it left behind, of either review, shall be refused privately as "⛔ This is no longer in use. Nothing was changed.", and recorded. The message stands until the new prompt replaces it.

## Verdicts
- [RES-VER-001] Every penalty and every correction shall be announced in the division's verdicts channel, one verdict to each, and so shall every finding of no further action. The verdict is what tells a driver why their classification changed.
- [RES-VER-002] A verdict shall give the season, the division, the round and the session, the driver, what was decided, the description and the justification. As a picture, it is as the image specification sets out.
  - [RES-VER-003] What was decided reads in words: "5 seconds added", "3 seconds removed", "Disqualified", "Disqualification rescinded", "Disqualification rescinded, 5 seconds added" or "No further action".
  - [RES-VER-004] That of no further action shall name the driver and the incident and say that no penalty follows, never reading as a sanction. "No further action" stands where a sanction would, as text and as a picture alike.
  - [RES-VER-005] It shall name nobody who decided it, and as text it does not say which review it comes from.
- [RES-VER-006] It shall mention its driver, under the account they use now, and notify nobody but the people it mentions, whatever its texts hold. A role mention, "@everyone" or "@here" in it notifies nobody.
- [RES-VER-007] The verdicts of an approval shall stand beneath one heading.
  - [RES-VER-008] It names the season, the division and the round, and notifies nobody.
  - [RES-VER-009] Each approval that announces a verdict raises its own, so that a round with penalties and corrections has two. One that announces nothing raises none, save over attendance sanctions.

### A verdict not announced
- [RES-VER-010] A verdict Discord refuses shall stop the queue and be tried again, as text where it was a picture.
  - [RES-VER-011] So shall the heading, the verdicts waiting behind it, and the heading an approval announcing no verdict raises over its attendance sanctions, those waiting likewise.
- [RES-VER-012] One a league admin discards shall be named in the log channel, under an entry recorded `Incomplete`, with the driver it was owed to. The league manager who approved shall be told the same in their reply, and the other verdicts go ahead.
  - [RES-VER-013] A heading discarded of which nothing stands shall be named as not posted, what it would have headed then standing beneath none.
  - [RES-VER-014] The report shall direct the league manager to post the decision by hand once the cause is put right and any message of it still standing has been deleted.
- [RES-VER-015] A division with no verdicts channel shall be reported, not passed over: the queue stops at the heading and, once that is discarded, again at each verdict or attendance sanction.
- [RES-VER-016] An automatic attendance sanction is a verdict for this purpose. Applying the sanctions again never announces one already applied, so one not announced, of whose card nothing stands, shall be reported as applied but not announced.
- [RES-VER-030] A verdict, a sanction card or a heading discarded that reached the channel and still stands shall be named as still standing, with a link to each of its messages, for the league manager to delete by hand.
- [RES-VER-017] The decision itself stands regardless: only its announcement is outstanding.

### A verdict replaced
- [RES-VER-018] An amendment of a round shall announce the round's verdicts afresh and remove those they replace, as set out under Amending a round.
  - [RES-VER-019] One left standing shall be named as still standing, rather than a clean replacement being claimed.
- [RES-VER-020] Switching the module off once a season's placements are confirmed removes the season's verdicts, as set out under Switching off.

### A verdict posted as text
- [RES-VER-021] A verdict posted as text for want of its picture shall be recorded in the log channel, naming the season, the division, the round, the session and the driver, with what puts it right:
  - [RES-VER-022] for a penalty or a correction, to correct the verdict template and, once the round is final, amend the round to announce it again; and
  - [RES-VER-023] for an attendance sanction, that no command posts it again and the text stands.
- [RES-VER-029] A verdict whose text is too long for one message shall be posted as several, in order, with nothing cut.

### The heading
- [RES-VER-024] A heading over attendance sanctions alone shall not be posted where the attendance module is switched off before they are.
- [RES-VER-025] A heading stands over nothing where a league admin discards every verdict beneath it.
- [RES-VER-026] An attendance sanction brought about outside a review or an amendment, by "attendance sync", by a change of the attendance penalties or by one of the season's points, goes beneath the heading of its round where that is the last standing in the channel, and beneath one of its own otherwise.
  - [RES-VER-027] Which is the last shall be told from what the bot has posted, and not from the channel.
- [RES-VER-028] A heading shall not say that its verdicts are posted again, nor be edited.

## Amending a round
- [RES-AMD-001] "results rounds amend" shall open an amendment of a round already final. It is a league admin's, since it overwrites the results the league raced with, and nothing puts them back.
- [RES-AMD-002] An amendment replays the round's life in three stages, so that a corrected round cannot be told from one entered correctly the first time:
  - [RES-AMD-003] the results, entered again, with nothing posted;
  - [RES-AMD-004] the reports, those the round carries being shown back to be kept, changed or removed, and further ones added; and
  - [RES-AMD-005] the appeals, on the same terms.
- [RES-AMD-006] It shall publish nothing until its last stage is approved. Until then the league goes on reading the round it raced.

### Opening one
- [RES-AMD-007] The command takes the division and the round and, if wished, one session, which it suggests from the round's own, by the names the round gives them.
  - [RES-AMD-008] A name that is none of the round's sessions shall be refused, saying so plainly.
- [RES-AMD-009] With no session given, the bot shall ask which to amend, in a private panel, and any number may be chosen.
  - [RES-AMD-010] Only a session holding results is offered. One entered as not held cannot be amended, and shall be refused if named.
  - [RES-AMD-011] "Continue" closes the panel naming the sessions being amended, in the order they are run, and saying that the outcome follows. With none chosen it shall be refused, the panel left as it is.
  - [RES-AMD-012] "Cancel" closes it saying that the amendment was cancelled, and a lapse, after five minutes, saying that nothing was amended from it and to run the command again if it is still needed. Each shall be recorded in the log channel, naming the member.
- [RES-AMD-013] It shall be refused:
  - [RES-AMD-014] for a round that is not final;
  - [RES-AMD-015] for a round with no results, one closed because the module was off included;
  - [RES-AMD-016] where the season is neither being raced nor in Pending completion;
  - [RES-AMD-017] while another amendment is open in the division, naming its round, its sessions and its channel;
  - [RES-AMD-018] while a change naming a round of the division is waiting, being carried out or stopped: a review's opening, either approval, an amendment's stage, a cancellation of the division or of a round of it, or an amendment by "round amend";
  - [RES-AMD-019] while an approval of a change to the season's points is so; and
  - [RES-AMD-020] while the season's completion, cancellation or abort is so.
- [RES-AMD-021] A refusal for a job shall name it and say to let it finish, or to press Retry or Discard on its notice, then amend again. It shall be recorded in the log channel.
  - [RES-AMD-022] A job of another division, or one of the whole bot, does not block it.
- [RES-AMD-023] It shall be carried out in a channel of its own, visible to the bot, the manager role and the league admin role alone, with a button "❌ Cancel Amendment".
  - [RES-AMD-024] The channel stands in the category of the interaction channel and is named for the season, the division and the round, as "amend-S1-pro-R3". It opens by naming the round, the division and the sessions, and mentions nobody.
- [RES-AMD-025] While it is open, the division shall commit nothing else:
  - [RES-AMD-026] no session of another round shall be entered, and no review of one approved; and
  - [RES-AMD-027] "results standings sync" and "results rounds sync" shall be refused for the division.
  - [RES-AMD-028] Each refusal shall name the round being amended and its channel.
- [RES-AMD-029] Everything an amendment says shall name its sessions as the round does.

### The results
- [RES-AMD-030] The sessions chosen share one amendment. Each shall be entered in turn, in the order they are run, and nothing written until the last is in.
  - [RES-AMD-031] It shall touch those sessions and no other. The round's others keep the decisions they carry, neither reopened, rewritten nor applied again.
- [RES-AMD-032] Each paste is held to what What a paste holds sets out, the lineup of the round included.
  - [RES-AMD-033] A session cannot be made one not held by an amendment, and its prompts shall not offer `CANCELLED`.
  - [RES-AMD-034] Only what the member who ran the command types is read. A message of anybody else is left standing, unanswered.
  - [RES-AMD-035] A paste is deleted from the channel once read.
  - [RES-AMD-036] A message typed once the time to answer has passed is not read, and shall keep no mark of waiting.
- [RES-AMD-037] A session keeps its points configuration where that is still attached to the season. Otherwise one shall be chosen for it, by any league manager.
- [RES-AMD-038] Each paste, and each choice of a points configuration, shall be awaited for five minutes from when its prompt appears. One made in time counts though its turn waits.
  - [RES-AMD-039] Where they pass, the amendment shall end with nothing written and its channel deleted. The log channel shall record it, and the member's reply, while it can still be updated, shall say that it lapsed and may be run again. The interaction channel is told nothing.
  - [RES-AMD-040] A button pressed once they have passed shall be refused, seen by its presser alone, and recorded, the message left as it stands.
- [RES-AMD-041] A paste refused shall end the whole amendment, the pastes already accepted included, with nothing written. The sessions are not asked for again: every one is to be prepared beforehand.
  - [RES-AMD-042] So shall results that leave out a driver who carries a verdict, the refusal naming each.
  - [RES-AMD-043] The reason shall be said in the channel, or the log channel pointed to for it, and the channel then deleted.
  - [RES-AMD-044] The refusal shall then be told in the interaction channel, as one line naming the round, the division and who opened the amendment, mentioning nobody, and saying that nothing was changed, the command to run again and the reason.
  - [RES-AMD-045] Every mistake found shall be given. A single one stays on that line. Several are listed beneath it, one to a line, each starting "- ", there and in the log channel, a list too long for one message being divided between two mistakes.

### The reports and the appeals
- [RES-AMD-046] A verdict shall survive an amendment: each penalty and correction shall follow its driver onto the corrected results, with its justification, who gave it and when.
- [RES-AMD-047] Approving a stage shall leave the round carrying exactly the reports, appeals and pardons that stage held, so that amending a round twice leaves it as the second amendment settled it, and adds nothing to the sanctions of the first.
  - [RES-AMD-048] One approved without change leaves the decisions exactly as they stood, save as [RES-AMD-087] has it.
- [RES-AMD-049] The attendance pardons of the round may be changed in the report stage, and there alone.
  - [RES-AMD-050] They are shown only while the attendance module is on.
- [RES-AMD-051] The two stages are worked as the reviews of a round are, save that:
  - [RES-AMD-052] "Resubmit Initial Results" is not offered: results are given again by cancelling the amendment and opening another;
  - [RES-AMD-053] the reports' prompt carries no warning of sanctions, sanctioning nobody, and the appeals' prompt and its approval message carry it, the last stage applying them;
  - [RES-AMD-054] the last stage's approval message says that approving commits the amendment and, with nothing staged, reads "✅ **No corrections staged.** Approve commits the amendment with no correction applied.";
  - [RES-AMD-055] the channel is not locked, a message typed in it being left to stand; and
  - [RES-AMD-056] approving a stage moves nothing: the round stays final, its division is not finished again, and its season is not moved on again.
- [RES-AMD-057] A stage shall be approved once. A second approval shall change nothing, and one pressed while the first is in hand shall be refused. So shall every other control of the stage while its approval is waiting, being carried out or stopped, saying that it is being approved.
- [RES-AMD-087] Approving a stage shall be refused while a driver has more time taken back than penalties in a session, what the stage holds counted, saying which negative sanction to remove first. A penalty may be removed in the report stage though a correction kept for the appeals stage takes it back: it is the appeals stage that is then not approved.
- [RES-AMD-058] Approving the reports shall save the reports and the points they move together, take down its prompt and approval message, and post the appeals' prompt. A control that would change a report or a pardon after that shall be refused, saying why.
- [RES-AMD-059] Approving the appeals shall save the corrections, the points, the pardons, the standings, the attendance and the end of the amendment together, then rebuild the division's channels and delete the amendment's.
  - [RES-AMD-060] The outcome shall be told in the interaction channel, as one line naming the round, the division and who approved, mentioning nobody, followed by what could not be posted and the notices of the pictures.
  - [RES-AMD-061] From then the amendment can no longer be cancelled.

### One not carried through
- [RES-AMD-062] An amendment whose reports and appeals are not both approved within half an hour shall be undone: the round is put back as it stood before the amendment began, and the log channel told that it lapsed and may be run again. Nothing is posted again, nothing having been posted.
  - [RES-AMD-063] The half-hour runs from when the corrected results are written, and covers both stages. Approving the reports does not extend it.
  - [RES-AMD-064] Whether it has passed is looked at every five minutes.
- [RES-AMD-065] "❌ Cancel Amendment" undoes it on the same terms, at any point before its last stage is approved.
  - [RES-AMD-066] It is any league manager's.
  - [RES-AMD-067] One cancelled before its results were written has nothing to undo, and simply ends.
  - [RES-AMD-068] The amendment's channel is deleted, and what became of the round shall be told in the interaction channel, as one line naming the round, the division and who cancelled, mentioning nobody, and saying whether the round was put back or nothing was written, and the command to run again.
- [RES-AMD-069] One cancelled or lapsed shall be recorded in the log channel, naming who cancelled it, or who opened it, with what became of the round and the command to run again.
- [RES-AMD-070] While the approval of a stage is waiting, being carried out or stopped, or the prompt of the next waits behind a stopped job, the amendment shall neither lapse nor be cancelled: "❌ Cancel Amendment" shall say that the stage is being approved, and a Retry approves it even after the half-hour.
  - [RES-AMD-071] Once a league admin discards it, the amendment is left at its stage. It is undone where its half-hour has passed, and otherwise the approval may be pressed again before it does.
  - [RES-AMD-072] An approval of the reports that lands after the half-hour does not extend it. The reply shall say that it has passed, that the amendment will be undone in the next few minutes and to run the command again, and not that the appeals stage is posted.
- [RES-AMD-073] A fault of the bot's own in any step of an amendment stops that job, and undoes nothing. The notice names the kind of fault in plain words, never its detail.
  - [RES-AMD-074] One in a paste's turn or a stage's prompt stops the amendment's own lane alone, and one in the writing of the results the league's.
  - [RES-AMD-075] Where the command's own reply can still be updated, it shall say that the request is stopped. The reply that follows a discard names what was not done.
  - [RES-AMD-076] Where the channel cannot be reached to open the appeals stage, and that post is discarded, the reply shall say so. The amendment then lapses or is cancelled, and the command is run again.

### Rebuilding the division's channels
- [RES-AMD-077] An approved amendment shall rebuild what the division's channels show, in this order: the verdicts of each round, its reports' before its appeals'; the attendance sheet and the sanctions it owes; and then the results and the standings of each round, so that the tables show the seats as the sanctions leave them.
- [RES-AMD-078] The results and standings of every raced round of the division shall be posted again, in the order of the rounds, and not those of the amended round alone, which would leave the channel out of order.
- [RES-AMD-079] All the verdicts of the amended round, and of every later round that is not cancelled, shall be announced again, in order, and not only those the amendment changed.
  - [RES-AMD-080] Those of earlier rounds stay as they are.
- [RES-AMD-081] The verdicts a round's replace, and their heading, shall be removed only once every one of that round's replacements is posted. Where one could not be, the originals shall be left standing, and the league told which, with a way to find each.
  - [RES-AMD-082] A round left with no verdict has its earlier ones and their heading removed likewise.
  - [RES-AMD-083] A heading that also stands over an attendance sanction shall be kept, the sanction staying where it is.
- [RES-AMD-084] A sanction the rebuild owes shall be posted beneath the heading it posts for the round the sanction falls due at or, where it posts none for that round, beneath one raised for it, so that none reads as belonging to an earlier round. The round may then show two headings.
- [RES-AMD-085] The attendance sheet shall be posted again once, for the round the running totals stand at.
- [RES-AMD-086] Whatever could not be posted shall be told to the league. The posts are otherwise replaced as Replacing what is posted sets out.

## Standings
- [RES-STA-001] Each division has two standings, its drivers' and its teams'.
- [RES-STA-002] The drivers' standings rank every driver who has taken part in the division by the points and finishes they gained there.
  - [RES-STA-003] Every driver holding a seat in a team other than the reserve team, in a confirmed placement, shall be listed from the outset, on no points, whether or not they have taken part in a round.
  - [RES-STA-004] A driver whose placement is not confirmed shall appear in no results or standings, and gain nothing from a round run before it is.
  - [RES-STA-005] A driver who loses their seat stays in the standings for the rest of the season where they have a result in the division. One who never raced drops out of them.
  - [RES-STA-006] The points gained as a reserve stay a driver's when they are moved to another team.
- [RES-STA-007] The teams' standings rank every team but the reserve team, from the outset, by the points and finishes of those who drove for it.
  - [RES-STA-008] What a reserve gains in a round goes to the team they drove for in it.
  - [RES-STA-009] A team stands as one entry for the whole season, whatever role it has held.

### The order
- [RES-STA-010] Both standings shall be ranked by the following, in turn:
  - [RES-STA-011] the most points;
  - [RES-STA-012] the most 1st places, then the most 2nd places, then the most 3rd, and so on until a difference arises;
  - [RES-STA-013] who first took the highest position either has taken and, if level there too, the next, and so on;
  - [RES-STA-014] for drivers, having been entered in the results of at least one session, of any kind and whatever the outcome, one who did not start included, before having been entered in none; and
  - [RES-STA-015] the final tiebreak.
- [RES-STA-016] Only the finishes of a Feature Race count for the second and the third.
  - [RES-STA-017] Only a classified finish counts: a driver who did not finish or was disqualified has taken no position.
- [RES-STA-018] The final tiebreak is by the name of the team, in alphabetical order whatever their case, with the reserve team after every other and a driver with no seat in the division after the reserves.
  - [RES-STA-019] Within a team, it is by the name of the driver.
  - [RES-STA-020] Drivers of one name stand by the smaller Discord user ID, and teams of one name by which was added to the division first.
  - [RES-STA-021] Drivers are ordered by the name the standings show, as it reads when they are worked out. Where a driver has been renamed since, a round posted again later may place two entries tied on everything else the other way about.

### Working them out
- [RES-STA-022] Both shall be worked out after the results of each round.
  - [RES-STA-023] The standings after a round count every round of the division numbered up to it, whatever the order in which they were added to the calendar or run, and none numbered after it.
  - [RES-STA-024] Where a round's results are amended or sanctioned, the standings of that round and of every later one shall be worked out again.
- [RES-STA-025] They shall be kept for each round, so that the course of a championship can be followed: for each driver and team, the points so far, how many times each position was taken, and the round in which it was first taken.

### The posts
- [RES-STA-026] As text, the standings of a round are one post, the drivers' first and the teams' after, each entry giving its position, its name and its points. Its heading names the season, the division, the round and the last of its sessions to hold results, with the state of the results beneath.
- [RES-STA-027] "results reserves toggle" shall show or hide the reserves in a division's driver standings. It is that division's alone, and they are shown by default.
  - [RES-STA-028] Hidden, a reserve gains points all the same.
  - [RES-STA-029] Shown, a reserve is listed once they hold points or have been entered in the results of a session.
  - [RES-STA-030] A hidden reserve keeps their position, so that the positions listed pass over it.
  - [RES-STA-031] It shall switch to the state opposite the one that stood when the command was run. Where that already stands as it is carried out, it shall change nothing and say so.
  - [RES-STA-032] It posts nothing again: it takes effect with the next standings posted.
- [RES-STA-033] "results standings sync" shall post afresh the standings of each round of a division that has results, in the order of the rounds, each under the state its round has reached, and delete every standings post they replace. They are worked out again as it is carried out.
  - [RES-STA-034] It shall be acknowledged at once, and the reply updated with the outcome.
  - [RES-STA-035] It and "results reserves toggle" are a league manager's.
  - [RES-STA-036] It shall be refused where "results rounds sync" is.
  - [RES-STA-037] With no round holding results, it shall post nothing and say so. With no standings channel set, or one that is gone, it shall be refused.

### The opening and final classifications
- [RES-STA-038] When a season's placements are first confirmed, an opening classification shall be posted in the standings channel of each division: the grid before a round has been run, with every driver seated outside the reserve team, and every team, on no points.
  - [RES-STA-039] With nothing scored, it is ordered by the final tiebreak alone.
- [RES-STA-040] When a season is completed, a final classification shall be posted there, that of the last round of the division whose results were posted. A division that ran no round, or was cancelled, has none.
- [RES-STA-041] As a picture, neither carries any text beside it. As text, each is headed "Opening Classification" or "Final Classification".
- [RES-STA-042] Neither replaces the standings of a round, and neither is reached by "results standings sync" or posted again, save that the opening classification:
  - [RES-STA-043] gives way to the first round's standings where only the latest are kept; and
  - [RES-STA-044] is posted again, in the place of the earlier, upon a cancellation in a division with no round raced.
- [RES-STA-045] A failure of either shall never prevent the placements from being confirmed or the season from completing, nor one division's failure another's.
  - [RES-STA-046] Each is a job of the queue. A picture Discord refuses is posted as text in the same try, and a text it refuses stops the queue until it is retried.
  - [RES-STA-047] One a league admin discards shall be named by the confirmation or the completion it follows. The division then has none, and no command posts it again.
  - [RES-STA-048] A retry shall first remove any part already posted, and then post it whole, a removal that fails stopping the queue again.
  - [RES-STA-049] A part left standing by a discard shall be named with its channel and message, for deletion by hand.
  - [RES-STA-050] A division with no driver to list has none posted, and none is owed.

### What the standings channels keep
- [RES-STA-051] "results standings keep" shall set whether the standings channels keep the standings of "Every round" or "Only the latest". It is a league manager's, one setting for the whole league.
  - [RES-STA-052] A league that never chose keeps every round's, and the opening classification.
  - [RES-STA-053] It belongs to the league and not to a season: it may be changed at any time while the module is on, with no season or in Pending completion too.
  - [RES-STA-054] It shall be acknowledged at once, its reply updated with the outcome, and be recorded like any setting of the league. A value already held changes nothing and says so.

#### Only the latest
- [RES-STA-055] The standings of a round, once posted, replace those of every earlier round of the division, and the first round's replace the opening classification.
- [RES-STA-056] The latest is the last raced round of the division, in the order of the rounds.
  - [RES-STA-057] Wherever this document has the standings of several rounds posted again, those of the latest raced round alone are posted.
  - [RES-STA-058] Where that round's results are withdrawn, the standings of the raced round before it go back up. Where none is left, the channel stays empty until the next is raced.
- [RES-STA-059] The final classification is posted beside the last round's standings, and nothing removes it. The results are untouched: every round's stay posted.

#### Changing the setting
- [RES-STA-060] A change shall act at once on the standings channel of every division of the live season, one called off included, each by a job of its own, and the reply shall say so. Where there is no live season it acts on none.
  - [RES-STA-061] Where the jobs could not be asked for, the setting stays, and the reply shall say that the channels were not changed and name the command that does it: "results standings sync" or, in Pending completion, amending the round again.
- [RES-STA-062] To "Only the latest", the latest raced round's standings are posted afresh, and those of every earlier round, and the opening classification, are then deleted. The final classification stays.
- [RES-STA-063] To "Every round", the standings of every raced round are posted afresh, in the order of the rounds, each old message deleted after its new one. The opening classification is not brought back.
- [RES-STA-064] A division with nothing raced, or with no standings channel, is left as it stands.
- [RES-STA-065] A division with an amendment open is left to the amendment's rebuild, which applies the setting. The log channel shall say so, and that "results standings sync" applies it once the amendment ends.
- [RES-STA-066] A job reached once the module is off, the setting has been switched again or its division is gone shall be dropped, the log channel saying why.
- [RES-STA-067] A standings channel that is gone, or that the bot cannot post in, stops the queue until the league puts it right and presses Retry.

### When something is cancelled
- [RES-STA-068] Where a round, a division or a season is cancelled, or a round ends cancelled for every session being entered as not held, the standings of the latest raced round of each division told shall be posted again, as a picture or as text, a cancelled round being shown cancelled in the picture.
  - [RES-STA-069] It is posted only while the module is on, and only where that round's standings were posted before.
  - [RES-STA-070] It is made at once with the cancellation, after the division's results note where that is posted at once, and never waits for a note that waits for the round's moment.
- [RES-STA-071] Where no round of the division is raced, its opening classification shall be posted again instead, where one stands, listing the drivers seated when it is posted, with every cancelled round shown cancelled.
- [RES-STA-072] A repost a league admin discards shall be named in the reply and the log channel, with what puts it right: "results standings sync" while the season is being raced, or amending the round again in Pending completion.
  - [RES-STA-073] Under a season's cancellation, and for the opening classification at any time, it says that the earlier post stands, and names no command, none posting it again.
  - [RES-STA-074] The deletion of an earlier post, or a part of a repost left standing, shall be named with its channel and messages, for deletion by hand.
- [RES-STA-075] The standings of a cancelled round shall not be posted.
- [RES-STA-076] As pictures, the message of each of the two standings, the drivers' first, shall be kept, replaced and deleted on its own.

## What is recorded
- [RES-LOG-001] Every change this module makes, and every refusal, cancel and lapse, shall be recorded in the log channel [COR-LOG-004].
- [RES-LOG-002] Every paste given as a round's results, accepted, turned away or refused, and every session entered as not held, shall be recorded, the last as not held, naming the member, the season, the division, the round and the session.
  - [RES-LOG-003] A paste of a first submission or a resubmission shall be recorded with its text, to its first 500 characters.
  - [RES-LOG-004] The text of a paste turned away because an earlier one waits, or given to an amendment, shall not be recorded, though its refusal is. What an approved amendment entered is kept by [RES-LOG-014].
- [RES-LOG-005] A command that sets points shall record each value it changes, from what to what, and the log line of a paste or an import shall list every value set.
- [RES-LOG-006] The approval of a change to a season's points shall record each value changed, from what to what, and how many rounds were scored again.
- [RES-LOG-007] Every press that changes a review shall be recorded, naming the member, the round and what was staged, removed or cleared: each penalty, pardon and correction staged, each removal and each clearing, "No Penalties / Confirm" and "No Changes / Confirm" once their approval message is posted, "Make Changes" and "Approve". So shall every refusal, that of a review whose channel can no longer be reached included.
- [RES-LOG-008] The approval of a review shall record, in one entry, the round, the division, the member and each penalty or correction applied, with its driver, session, sanction, description and justification; and, for each driver sanctioned, their points in the championship and, for each session of the round they have a result in, their position and points, before and after.
- [RES-LOG-009] An amendment shall be recorded once its results are written, and again once its last stage is approved, naming the season, the division, the round and the sessions. The second shall name each driver whose result the amendment changed, with what stood before and after.
  - [RES-LOG-010] The approval of each of its review stages shall be recorded in one entry, giving each penalty or correction applied as the approval of a review does.
- [RES-LOG-011] Every entry of this module shall be headed and written in words a league reads, with no code name, field name, stored code or bare ID [COR-LOG-007].
- [RES-LOG-012] What settles or replaces a round's results shall be audited [COR-LOG-002], in the save that makes the change:
  - [RES-LOG-013] the approval of each of a round's reviews: who approved it, the round, and each penalty, finding of no further action, correction and pardon applied, with its driver, its justification and who gave it;
  - [RES-LOG-014] an approved amendment: who opened it, who approved each stage and, for each session amended, its full results and the penalties and corrections they carry, and the round's pardons, before and after; and
  - [RES-LOG-015] a resubmission that replaces a round's results, as an amendment is: who started it and each session's full results before and after.

## When the bot restarts
- [RES-RST-001] A change in hand on the queue when the bot stops shall be carried on when it starts, an approval of a review or of an amendment's stage among them [COR-RST-003].
- [RES-RST-002] A first submission part-way through its sessions shall be cleared, its channel deleted and a fresh one opened, and the league told in the log channel to give every session again.
  - [RES-RST-003] One with a paste, or a pressed choice of configuration, still in hand on the queue goes on in its own channel, its sessions kept.
  - [RES-RST-004] One whose sessions are all in, waiting for a previous round, shall keep them and go on waiting.
- [RES-RST-005] A round awaiting its verdicts shall have its review posted again in its channel, the old prompt and any approval message being deleted. What was staged is lost.
  - [RES-RST-006] The prompt shall say that the bot restarted, that anything staged before it was lost and is to be staged again, and that the log channel lists what was staged. It shall say so whether or not anything was staged, and keep saying so as items are staged and removed.
  - [RES-RST-007] Where its channel is gone, a fresh one shall be created for it, as set out under Reviewing a round's results.
  - [RES-RST-016] Where its results and standings were not all posted, all shall be posted afresh with it, replacing those that went out, unless another round of the division is still being amended. The review shall then come back without them.
- [RES-RST-008] A resubmission shall end, the earlier results kept and the penalty review posted again, with the notice of a restart. The channel shall be told that the sessions entered so far were lost, and the log channel record a lapse, naming who started it.
  - [RES-RST-009] One with a paste, or a pressed choice of configuration, still in hand on the queue goes on.
  - [RES-RST-010] Where the channel is gone, the resubmission shall still be ended and its lapse recorded, and the penalty review posted in a fresh channel.
- [RES-RST-011] A final round whose submission channel is still there shall have it deleted, and not be reviewed again.
- [RES-RST-012] An amendment with no stage in hand shall be undone, as set out under One not carried through, and its channel deleted.
  - [RES-RST-013] One with a paste or a choice of configuration in hand goes on.
  - [RES-RST-014] It shall be recorded as a lapse, naming who opened it. Where there was nothing to put back, it is recorded without being called a lapse: who opened it, that a restart ended it, and what to run.
- [RES-RST-015] What else is picked up is set out in the core specification [COR-RST-008, COR-RST-014].

## Test mode
- [RES-TST-001] What test mode is, the drivers it creates, and how the reviews name them are set out in the core specification [COR-TST-001, COR-TST-043, COR-TST-051].
- [RES-TST-002] Under test mode "test-mode advance" opens a round's submission, in the round's turn.
  - [RES-TST-003] With the weather module off nothing else opens it.
  - [RES-TST-004] With it on, a round whose moment comes while the bot is running opens at that moment, and one whose moment passed while the bot was down is left to the advance.
  - [RES-TST-005] The advance shall be refused while that submission is open and no session of it has been entered with results, naming the division and the round, and asking for the results first.
  - [RES-TST-006] Once one is, the advance moves on to the next step whether or not the round's reviews are approved.
