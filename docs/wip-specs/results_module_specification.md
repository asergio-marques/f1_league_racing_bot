# Results and standings module
- [RES-MOD-001] The results and standings module governs what a round produced: the results of its sessions, the points they confer, the penalties and appeals settled on them, and the standings of drivers and teams.
- [RES-MOD-002] What a division, a round, a team, a seat and a driver *are*, the stages of a season and the states of a round are specified in [the core specification](core_specification.md). What a graphic shows is specified in [the image specification](image_module_specification.md), and attendance in [the attendance specification](attendance_module_specification.md).
- [RES-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them. A league admin may do whatever a league manager may.

## Switching the module on and off
- [RES-MOD-004] The module shall be switched on by "module enable results" and switched off by "module disable results", each a league admin's command.
- [RES-MOD-005] It is off by default.
- [RES-MOD-006] While it is off, every command under "results" shall be refused, and so shall a form opened before it was switched off.

### Switching on
- [RES-MOD-007] The module shall not be switched on once a season's placements have been confirmed, until that season ends.
- [RES-MOD-008] Switching it on shall check each results, standings and verdicts channel its divisions kept while it was off, as the core specification's "Modules" has it:
  - [RES-MOD-009] one no longer on the server, or given to another setting meanwhile, shall be named for the league to set again, and the latter cleared from the module; and
  - [RES-MOD-010] one lacking what the bot needs of it shall keep the module off, the reply naming what it lacks.
- [RES-MOD-011] Switching it on shall arm the undoing of an amendment left unapproved, so that one whose half-hour passes is put back without waiting for a restart.
  - [RES-MOD-012] Where that cannot be armed, the module shall stay on and the queue shall not stop. The reply shall say that the check that undoes an amendment left unapproved is not set, and that restarting the bot sets it, and the log channel shall record the failure, naming the kind of fault.

### Switching off
- [RES-MOD-013] The module may be switched off once the season's placements have been confirmed, so that a league that finds its results unworkable part-way through a championship is not held to it. As the core specification's "Modules" has it, it shall not be switched off in Pending completion.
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
- [RES-MOD-031] A message or a channel Discord refuses to delete shall stop the queue and be tried again, as the core specification's "How a change is carried out" has it.
  - [RES-MOD-032] Where a league admin discards it, the messages it would have removed, and the submission and amendment channels it would have deleted, shall be named with a link to each, for removal by hand, and not counted as removed.
  - [RES-MOD-033] Where a job is discarded after the switch-off itself, the league shall be told that the season can still be completed, and that some of its messages may remain for removal by hand.
  - [RES-MOD-034] Where the switch-off itself is discarded, nothing shall have been changed, and the league shall be told that the module is still on.
- [RES-MOD-035] The outcome shall give how many results and standings were erased, how many messages and verdicts removed, and how many rounds closed.

## What the module asks of a season
- [RES-MOD-036] While the module is on, confirming a season's placements shall be refused where:
  - [RES-MOD-037] a division lacks a results channel, a standings channel or a verdicts channel;
  - [RES-MOD-038] one of those channels is gone from the server, or lacks what the bot needs of it;
  - [RES-MOD-039] no points configuration is attached to the season;
  - [RES-MOD-040] one attached no longer exists in the league's store; or
  - [RES-MOD-041] the points of one attached are out of order, as set out under The order of the points.
- [RES-MOD-042] Every item missing or at fault shall be named on its own, with how to put it right, so that a season is never unconfirmable without its league being told why.
- [RES-MOD-043] What is asked of the points configurations shall be asked by both the configuration review and the placements review, and shall refuse the confirmation of each. Both reviews shall list every configuration attached, by name.
- [RES-MOD-044] A review and the confirmation it offers shall judge alike, and the review shall not offer the confirmation while a fault stands.
- [RES-MOD-045] The points shall be judged as the configurations stand at the moment the season's placements are first confirmed.
- [RES-MOD-046] None of it shall be judged again where placements are confirmed mid-season.

## When the commands may be used
- [RES-MOD-047] The commands that sync results or standings, show or hide reserves, and change a season's points act upon the season the server holds live. They shall be refused where the season is in Pending completion or has ended.
  - [RES-MOD-048] The season's points are then settled, and amending the results of a final round is the one correction still open, which reposts of its own accord.
  - [RES-MOD-049] A completed or cancelled season is an archive and shall never be changed.
  - [RES-MOD-050] The bot's own posts are not held to this: the latest standings posted again upon a cancellation are posted whatever the stage of the season.
- [RES-MOD-051] Amending mode shall not be switched on while the season is being set up.
- [RES-MOD-052] Where a line tells a league manager how to finish a repost, it shall name a command they can use: the two sync commands while the season is being raced, and amending the round again once it is in Pending completion.

## Concepts
- [RES-CON-001] Session - A part of a round for which results are recorded. There are four: Sprint Qualifying, Sprint Race, Feature Qualifying and Feature Race.
  - [RES-CON-002] On a round that is not a sprint round, Feature Qualifying and Feature Race are named "Qualifying" and "Race". Everything a league reads shall name a session as its round names it, and never by an internal code.
- [RES-CON-003] Points configuration - A named set of points, giving for each kind of session the points of each finishing position and, for the two races, the points of the fastest lap and the lowest position that may earn them. The name identifies it.
- [RES-CON-004] League's store - The points configurations the league keeps, belonging to no season.
- [RES-CON-005] Season's store - The season's own copy of each configuration attached to it, taken when its placements are first confirmed. It is what the season scores by.
- [RES-CON-006] Staged points - A copy of the season's store, made when amending mode is switched on, in which changes are prepared until they are approved.
- [RES-CON-007] One configuration is chosen for each session of a round, so that a league may give partial points, as for a race that did not reach half its distance.
- [RES-CON-008] Lineup - The drivers who held a confirmed seat in the division when the round started, each with the team they held it in, as the core specification's "Rounds" has it.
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
- [RES-CON-019] Correction - What an appeal decides: a sanction, the lifting of one, or no further action.
- [RES-CON-020] Verdict - The announcement, in the division's verdicts channel, of one penalty, one correction or one finding of no further action.
- [RES-CON-021] State of the results - One of three, which every results and standings post names:
  - [RES-CON-022] **Provisional Results** - every session is in and no sanction is applied.
  - [RES-CON-023] **Post-Race Penalty Results** - the penalty review is approved.
  - [RES-CON-024] **Final Results** - the appeals review is approved, and the round is settled.
- [RES-CON-025] The states the round itself moves through are set out in the core specification.
- [RES-CON-026] Raced round - A round that has results.
- [RES-CON-027] "The league's queue", "lane", "job", "stop", "Retry" and "Discard" are to be understood as the core specification's "How a change is carried out" has them. A round's submission and its reviews are worked on the round's lane, an amendment on a lane of its own, and everything else on the league's.
- [RES-CON-028] Results shall be kept indefinitely.

## Channels
- [RES-CHN-001] Each division shall have three channels of this module, each set by a command that takes the division's name and a channel:
  - [RES-CHN-002] the results channel, set by "results channel results", in which the results of its rounds are posted;
  - [RES-CHN-003] the standings channel, set by "results channel standings", in which its standings are posted; and
  - [RES-CHN-004] the verdicts channel, set by "results channel verdicts", in which its penalty and appeal verdicts are announced, and automatic attendance sanctions with them.
- [RES-CHN-005] Each command is a league manager's. When a division's channels may be set, and that no channel serves two purposes, are set out in the core specification.
- [RES-CHN-006] The bot needs, in each, View Channel, Send Messages and Read Message History, to post there and take its own posts down, and Attach Files where that channel's graphic could be posted as a picture: the results, the standings, a verdict or the heading over a round's verdicts.
  - [RES-CHN-007] The command setting a channel shall refuse one that lacks any of them, as the core specification's "Channels" sets out.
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
  - [RES-PTS-007] Where the points are out of order, the reply shall still name the positions at fault.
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
- [RES-PTS-018] Where a season whose placements are not yet confirmed holds the configuration, the command shall name that season, say that it will need another configuration before its placements can be confirmed, and delete nothing until the league admin confirms. Where no such season holds it, it shall be removed without asking.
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
  - [RES-PTS-043] It shall be refused where the points it gives a session are themselves out of order.
  - [RES-PTS-044] Several mistakes shall be listed one to a line in the log channel, none cut between two messages unless it is longer than a message by itself. A text that cannot be read is not then judged for order.
  - [RES-PTS-045] Where a fault stops it part-way, nothing of it is saved. The member shall be told so, and to run it again, and the queue goes on.
- [RES-PTS-046] The reply shall give, for each session, how many positions were set, and the fastest lap and limit it now holds.

### The order of the points
- [RES-PTS-047] Within one configuration and one session, no position shall be worth as much as or more than one above it, save where both are worth nothing. Two positions worth the same points, those being more than 0, are out of order.
  - [RES-PTS-048] A position never set counts as 0. A table that leaves one out above a position worth points is therefore out of order.
- [RES-PTS-049] A command that sets points shall carry the change out, and then say that the points are out of order, naming every position at fault. It shall not refuse the change, since a table being filled in passes through such states.
- [RES-PTS-050] The refusal falls when a table stops being a draft: at the reviews and the confirmations of a season's configuration and placements, and at the approval of a change to a season's points.
- [RES-PTS-051] A fault shall be worded alike wherever it is told: the two positions with the points of each, joined by "=" where they are worth the same and by "<" where the lower is worth more.

### Attaching a configuration to a season
- [RES-PTS-052] "results config append" shall attach a configuration to the season being set up, and "results config detach" shall detach one. Both shall be refused where there is no season, and once its placements have been confirmed.
  - [RES-PTS-053] A configuration the league's store does not hold shall be refused, and never be reported as attached.
  - [RES-PTS-054] A season may have several.
  - [RES-PTS-055] Attaching one already attached shall change nothing and say so.
  - [RES-PTS-056] Detaching one that is not attached shall do the same.

### Listing and viewing
- [RES-PTS-057] "results config list" shall list the configurations a store holds, naming for each the sessions that have at least one position set. One with none shall be reported as holding no entries, rather than left out.
- [RES-PTS-058] "results config view" shall show one configuration of a store: all its sessions, or the one given.
  - [RES-PTS-059] For each session it shall give the points of each position, then the points of the fastest lap and its limit, where set.
  - [RES-PTS-060] Where every position set from one onwards is worth nothing, they shall be given on one line, as "P11+".
  - [RES-PTS-061] A position never set shall not be shown.
- [RES-PTS-062] Both shall take the store as a mandatory choice with no default, "Season" or "Server", since the two part company once a season's placements are confirmed.
- [RES-PTS-063] "Server", the league's store, needs no season.
- [RES-PTS-064] "Season", the season's store, shall be refused where there is no season, naming "Server" as the way to see the league's.
  - [RES-PTS-065] It is that of the league's latest season, a completed one included.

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
- [RES-CHG-018] "results amend review" shall show every value that differs from the season's, from what it is to what it would become: the points of each position, and the points and the limit of each fastest lap.
  - [RES-CHG-019] It shall be seen by the member who ran it alone.
  - [RES-CHG-020] It shall offer "📝 Approve the changes" and "Keep it", the question beneath reading "Approve these changes? **Keep it** leaves them staged, with amendment mode still on."
  - [RES-CHG-021] Where it is too long for one message it shall be sent as many as it needs, the buttons on the last, nothing being cut.
- [RES-CHG-022] It shall be refused while amending mode is off.
- [RES-CHG-023] Under the changes it shall carry, for each division with a round whose penalties are approved, the attendance module's warning of each driver the change takes to or over a limit, judged at the division's latest round. Nothing is added where attendance is off or nobody reaches a limit.
- [RES-CHG-024] It shall show, beside the changes, every fault that would refuse their approval, so that each is seen while the decision is being taken:
  - [RES-CHG-025] the positions out of order;
  - [RES-CHG-026] the division and the channel at fault, with the command that repairs it;
  - [RES-CHG-027] the round being amended, and its channel; and
  - [RES-CHG-028] a fault that is no channel's, namely that the bot is no longer in the league's server, cannot read its own permissions there, or cannot read the season. It shall be named with its own next step and no channel command.
- [RES-CHG-029] It shall be refused at once, and post no panel, while an approval of the season's points is waiting, being carried out or stopped: "⏳ This points amendment is already being approved (job #N). If it has stopped, press Retry or Discard on its notice in the log channel." No job is named where only the approval's close is left.

#### How the panel ends
- [RES-CHG-030] Whatever ends it, the panel shall close in place, with no buttons, and say there what became of it.
- [RES-CHG-031] An approval leaves it reading "✅ Confirmed. The outcome follows."
- [RES-CHG-032] "Keep it" leaves it reading "↩️ Kept. Nothing was done from this confirmation." The staged points and amending mode stay as they are, and the log channel shall record a cancellation, naming who pressed it.
- [RES-CHG-033] It lapses after five minutes unanswered, saying that nothing was done from it and to run the command again if it is still needed. The staged points and amending mode stay, and the log channel shall record the lapse, naming who ran the command.
- [RES-CHG-034] A command that changes the staged points or amending mode shall close an open panel of the season, reading "ℹ️ The staged changes or amendment mode changed after this review was drawn, so it has closed. Nothing has been approved. Run `/results amend review` again."
  - [RES-CHG-035] The log channel shall record no lapse for it, but one line naming both members.
  - [RES-CHG-036] A command that changes nothing leaves the panel open.

### Approving
- [RES-CHG-037] Approving shall overwrite the season's store with the staged points, discard them and switch amending mode off, score every raced round of every division again, and post its results and standings again.
  - [RES-CHG-038] It is a change of the queue, acknowledged at once with the number of its first job, the reply being updated with its outcome.
- [RES-CHG-039] An approval shall be made once.
  - [RES-CHG-040] A press while amending mode is off shall be refused and change nothing.
  - [RES-CHG-041] A press while another approval of the season is waiting, being carried out or stopped shall be refused at once, naming the job it waits on.
- [RES-CHG-042] An approval shall be of what its panel listed. Where the staged points are no longer those, at the press or as the approval is carried out, it shall be refused and change nothing: "❌ The staged changes are no longer those this review listed. Nothing was approved. Run `/results amend review` again."
- [RES-CHG-043] While an approval is waiting, being carried out or stopped, every other command under "results amend" shall be refused, naming the job, and change nothing.

#### What refuses an approval
- [RES-CHG-044] An approval shall be refused, changing nothing at all, unless everything it will do can be done. This shall be judged when it is pressed and again as it is carried out, before the season's points are overwritten.
  - [RES-CHG-045] The staged points shall be in order, by the rule a season's confirmation holds, and the refusal shall word the fault alike. The staged points stay, to be repaired.
  - [RES-CHG-046] Every results and standings channel set, a cancelled division's included, shall be on the server and hold what the bot needs of it.
  - [RES-CHG-047] Where attendance is on, the same holds of its attendance channel, and of the verdicts channel where an autosack or autoreserve threshold is set.
  - [RES-CHG-048] A channel a division has never been given is no fault.
  - [RES-CHG-049] No division of the season shall have an amendment of a round open, whose corrections the reposts would publish before they are approved.
  - [RES-CHG-050] A season that cannot be read shall be refused under a heading of its own, saying once that nothing was changed.

#### Carrying it out
- [RES-CHG-051] The season's points, the staged points, amending mode, the scores, the standings and the attendance recalculation shall be saved together or not at all. The reposts follow.
  - [RES-CHG-052] The attendance recalculation includes the running totals of every later round, and is applied entire or not at all.
  - [RES-CHG-053] Where a league admin discards the save, or a job it waits on, nothing shall be changed, and the reply shall say to run "results amend review" again.
- [RES-CHG-054] Every raced round shall be posted again, those of a division since cancelled included.
  - [RES-CHG-055] A round not yet raced has nothing posted for it, its standings included.
  - [RES-CHG-056] Each shall be posted under the state its results have reached. Changing a season's points moves no round to another state.
  - [RES-CHG-057] The attendance sheets, and the sanctions the change sets off, shall be posted in every division before any results and standings, so that the tables show the seats as the sanctions leave them.
- [RES-CHG-058] Each replacement shall be posted before the old message is deleted. A post that fails shall stop the queue and be tried again, and one a league admin discards shall be named under `Incomplete`, with the sync commands.
- [RES-CHG-059] Each driver's sanction shall be a job that stops the queue until it is retried or discarded, and never undoes the approval. One discarded shall be named in the reply and in the approval's `Incomplete` line, with the "attendance sync" command, as the attendance specification describes.
- [RES-CHG-060] An approval shall not be recorded as a success before the reposting it claims has been done.

## Submitting a round's results

### The submission channel
- [RES-SUB-001] At the start of every round, the bot shall create a submission channel for the round, in which its results are given.
  - [RES-SUB-002] None is opened for a round of a league that does not run the module, which ends as the core specification's "The states of a round" sets out.
- [RES-SUB-003] It shall stand in the category of the interaction channel.
  - [RES-SUB-004] It is named for the season, the division and the round, as "S1-pro-R3-results". The division's name is written in lower case, with hyphens for its spaces, without any character but a to z, 0 to 9 and the hyphen, and in no more than 24 characters.
- [RES-SUB-005] It shall be visible only to the bot and to holders of the manager role and of the league admin role, who may write in it.
  - [RES-SUB-006] Changing either role leaves the submission channels already open as they stand: the league gives the new role its access there, and takes away the old one's, by hand.
- [RES-SUB-007] The opening shall mention the manager role, and no other role.
  - [RES-SUB-008] It shall name the round, the division, the round's format and its sessions, and say how results are given.
- [RES-SUB-009] The channel is created as a job of the queue when the round's start comes, and its first session asked for in it. A round whose start falls while the queue is stopped stays not run, and can be cancelled, until the queue reaches it.
  - [RES-SUB-010] Discard shall be refused on that job, as on every job without which a round could never take results. Only Retry moves it.
  - [RES-SUB-011] The job shall stop where the division has no results channel, or its results channel is gone from the server, naming the command that sets one, until the channel is set and the job retried.
- [RES-SUB-012] The channel shall be deleted once the round is settled.

### Which sessions are asked for
- [RES-SUB-013] The sessions of the round shall be asked for one at a time, in the order Sprint Qualifying, Sprint Race, Feature Qualifying, Feature Race, each once the one before it is entered.
  - [RES-SUB-014] A round that is not a sprint round has no Sprint Qualifying and no Sprint Race.
  - [RES-SUB-015] An endurance round and a mystery round are asked for the same two sessions as a normal one.
- [RES-SUB-016] Each session's prompt shall name it and give the format of its lines, say that a team is given by its shorthand and, for qualifying, name the tyres, or, for a race, say what the `FL:` line is for.
- [RES-SUB-017] `CANCELLED`, in place of results, shall enter a session as not held.
  - [RES-SUB-018] It is read in any case, and only as the whole message.

### Who is heard, and when
- [RES-SUB-019] While a session is awaited, every message a league manager types in the channel shall be read as its results. A message of anybody else shall be passed over without an answer.
- [RES-SUB-020] Only the text of a message is read. An attached file is not, nor is a message edited after it was sent.
- [RES-SUB-021] A paste shall be marked at once as seen, and answered on its turn on the round's lane. The next session is asked for, or the refusal given, when its turn comes.
  - [RES-SUB-022] One typed in time counts though its turn waits. While the lane is stopped, the submission waits.
- [RES-SUB-023] A paste typed while an earlier one waits shall be turned away at once and deleted, with a note, which stays, that the earlier one is still waiting and this one was not taken.
- [RES-SUB-024] Where a session's results are not valid, the refusal shall be posted in the channel and the session asked for again.
  - [RES-SUB-025] A refusal too long for one message shall be sent as many as it needs, no mistake being cut between two unless it is longer than a message by itself.
- [RES-SUB-026] A session entered shall be answered as saved, or as cancelled, before the next is asked for.

### Choosing the points configuration
- [RES-SUB-027] Once the results of a session are accepted, the bot shall post a button for each of the season's points configurations, for one to be chosen for that session. The choice is kept with its results.
  - [RES-SUB-028] Where the season has only one, it shall be chosen without asking, and the choice stated.
  - [RES-SUB-029] Only a league manager may choose. A press by anybody else shall be refused and recorded.
  - [RES-SUB-030] In a submission the choice waits for as long as it takes.
- [RES-SUB-031] Until a configuration is chosen, the session is not entered: it may be pasted again, or entered as cancelled. Each paste accepted offers its own buttons, which enter that paste.
- [RES-SUB-032] The first press shall choose. A later one shall be refused, seen by its presser alone, naming the configuration chosen, and recorded.
  - [RES-SUB-033] So shall a press made while an earlier one's choice is still being made, saying that the configuration is being chosen.
- [RES-SUB-034] A choice refused or failed shall leave the buttons standing for another press, save where:
  - [RES-SUB-035] the session has been entered meanwhile, which closes the message; or
  - [RES-SUB-036] an amendment of the division, or the closing of the submission, stops the session from being saved. The session shall then be pasted again.
- [RES-SUB-037] Once a session is entered, however it was, every other message offering its configurations shall close in place, with no buttons: "ℹ️ This choice is closed: the Feature Race of round 3 (Pro) has been entered."
  - [RES-SUB-038] A press on one that has not closed yet shall be refused, seen by its presser alone, as "ℹ️ The Feature Race of round 3 (Pro) has already been entered. Nothing was changed.", and recorded.
  - [RES-SUB-039] A press caught by the entry of its session while its choice waited shall close its message, and not offer the buttons again.
  - [RES-SUB-040] A message that is gone shall be taken as closed. One Discord refuses to close shall stop the round's lane.

### Where the round or its division is held
- [RES-SUB-041] While an amendment of a round of the division is open, no session shall be entered and no review approved for any other round of it. The refusal shall name the round being amended and its channel, and the submission stays open for another try once the amendment has ended.
- [RES-SUB-042] A submission closed by a cancellation shall take nothing more. Results or `CANCELLED` typed into it shall be refused and nothing saved.
  - [RES-SUB-043] A session whose save comes after that of the cancellation shall save nothing, and be answered that the round has been cancelled.
- [RES-SUB-044] A round may be cancelled while its submission has accepted nothing, as the core specification's "Amending and cancelling a round" sets out. The cancellation then closes the submission and deletes its channel.
  - [RES-SUB-045] It shall be refused once a session's results, or a session entered as not held, have been accepted.

### Once every session is in
- [RES-SUB-046] The channel shall be told after the last paste of a first submission that the provisional results and standings are being posted, the penalty review following, with the number of the job and, where the queue is stopped, that they are posted once the stopped job is cleared.
- [RES-SUB-047] The round's results and standings shall be posted as Provisional Results, and its penalty review opened in the same channel, as set out under Reviewing a round's results.

#### Every session entered as not held
- [RES-SUB-048] A round whose every session is entered as not held shall have neither review. It shall end cancelled, by a job that shall not be discarded, as the core specification sets out, and be announced as a round called off is.
  - [RES-SUB-049] The note of each session shall be posted in the results channel, no standings are worked out, and the submission channel is then deleted.
  - [RES-SUB-050] The channel shall first be told that no penalty review is needed.
- [RES-SUB-051] Where it is a resubmission that enters every session as not held:
  - [RES-SUB-052] the standings of the round from its earlier submission shall be withdrawn, and their messages deleted;
  - [RES-SUB-053] its earlier results tables give way to the notes of its sessions; and
  - [RES-SUB-054] the standings of the later rounds shall be worked out again without it and posted again, each by a job of its own, one a league admin discards being named for deletion or repost by hand.

## What a paste holds
- [RES-PAS-001] A paste gives one driver to a line, each line holding six fields separated by commas. The formats are the same for a first submission, a resubmission and an amendment.
  - [RES-PAS-002] Blank lines, and spaces around a field, are ignored.
  - [RES-PAS-003] The lines may stand in any order, the position given on each deciding.
  - [RES-PAS-004] A line still carrying the two columns of sanctions once pasted into an amendment shall be refused, saying that sanctions are now reviewed rather than pasted.
- [RES-PAS-005] "DNF", "DNS", "DSQ", "N/A", "Lap" and "Laps" are read in any case.

### What every line shall hold
- [RES-PAS-006] The position. The positions of a paste shall run from 1 with none missing.
- [RES-PAS-007] The driver, by a mention. A line that mentions nobody shall be refused.
  - [RES-PAS-008] The driver shall be of the round's lineup. The lineup alone decides, in a first submission, a resubmission and an amendment alike, and never the seats held when the paste is read.
  - [RES-PAS-009] A driver sacked, released or moved since the round started shall therefore be accepted, and a driver seated only afterwards refused.
  - [RES-PAS-010] The driver may be mentioned by any account they have held, and is recorded under the one they use now.
  - [RES-PAS-011] A driver shall be on one line only, whichever accounts name them.
- [RES-PAS-012] The team, by its shorthand, in any case.
  - [RES-PAS-013] A role mention, "@everyone", a mention of a member or a typed Discord ID shall be refused, saying what it is and that a team is named by its shorthand.
  - [RES-PAS-014] It shall be the team the driver held a seat in when the round started. A driver who was a reserve then may be entered under any team but the reserve team.
  - [RES-PAS-015] It shall never be the reserve team, which fields no cars of its own: a reserve is recorded under the team they stand in for.
  - [RES-PAS-016] No more than two drivers shall be entered under one team in a session, a reserve standing in for it counted.
  - [RES-PAS-017] A team that holds no role, as roles stand when the paste is read, cannot be named, and its drivers cannot be entered.
  - [RES-PAS-018] The result is recorded against the team itself, and stays with it whatever its shorthand or role becomes.
- [RES-PAS-019] A driver shall be recorded under one team in every session of a round. A paste that puts them under another than an earlier session of the round records shall be refused, naming the driver, the team recorded and the session that records it.
  - [RES-PAS-020] This holds for a reserve too, who is otherwise free to stand in for any team.
  - [RES-PAS-021] A resubmission is judged against its own sessions, and not the results being replaced.
- [RES-PAS-022] Every time shall be written with a dot and exactly three digits of milliseconds after it, as "seconds.milliseconds", "minutes:seconds.milliseconds" or "hours:minutes:seconds.milliseconds". Seconds and minutes after a colon shall be two digits under sixty.
  - [RES-PAS-023] A gap may be written with a "+" before it.

### Qualifying
- [RES-PAS-024] The fields are Position, Driver, Team, Tyre, Best Lap and Gap:
  - [RES-PAS-025] `1, @Just Some Guy, HTL, Soft, 1:11.606, N/A`
  - [RES-PAS-026] `2, @Yet Another Guy, IND, Soft, 1:11.645, +0.039`
  - [RES-PAS-027] `3, @REALLY The Last One, KLO, N/A, DNS, N/A`
- [RES-PAS-028] Tyre shall be one of "Soft", "Medium", "Hard", "Intermediate" and "Wet", or be empty or "N/A", which records none and is no mistake.
  - [RES-PAS-029] Each is accepted under any of its spellings, whatever the case, spacing or punctuation, and is recorded by its name above: "Soft", "Softs" or "S"; "Medium", "Mediums" or "M"; "Hard", "Hards" or "H"; "Intermediate", "Intermediates", "Inter", "Inters" or "I"; "Wet", "Wets", "ExWets" or "W".
  - [RES-PAS-030] Anything else shall be refused, naming the five.
- [RES-PAS-031] Best Lap shall be a time, "DNF", "DNS" or "DSQ".
- [RES-PAS-032] Gap shall be "N/A" or a time, for every driver but the first, whose Gap is ignored whatever it holds.
  - [RES-PAS-033] Where Best Lap is "DNF" and Gap a time, and the first driver set a lap, the driver's best lap is that lap with the gap added.
  - [RES-PAS-034] The gap is otherwise not kept: the one posted is worked out from the best laps.
- [RES-PAS-035] The drivers shall stand in order of outcome: those that set a lap, then DNF, then DNS, then DSQ.

### Race
- [RES-PAS-036] The fields are Position, Driver, Team, Total Time, Fastest Lap and Time Penalties:
  - [RES-PAS-037] `1, @Just Some Guy, HTL, 46:23.569, 1:14.523, 0.000`
  - [RES-PAS-038] `2, @Yet Another Guy, IND, +5.321, 1:14.232, 3.000`
  - [RES-PAS-039] `3, @Running Out Of Ideas, IND, +1 Lap, 1:14.300, 0.000`
  - [RES-PAS-040] `4, @Last One, ECH, DNF, 1:15.098, 10.000`
  - [RES-PAS-041] `5, @REALLY The Last One, KLO, DSQ, N/A, 0.000`
- [RES-PAS-042] Total Time shall be, for the driver in 1st position, a time without a "+". For every other it shall be a time, a gap to the winner, laps behind, "DNF", "DNS" or "DSQ".
  - [RES-PAS-043] Laps behind are written "1 Lap" or "2 Laps", with or without a "+" before it.
- [RES-PAS-044] Fastest Lap shall be a time or "N/A", whatever became of the driver.
- [RES-PAS-045] Time Penalties, the penalties given in the game, shall be a time or "N/A", which stands for none.
  - [RES-PAS-046] The Total Time is taken to include them already.
- [RES-PAS-047] The drivers shall stand in order of outcome: those on the lead lap, then those lapped, then DNF, then DNS, then DSQ.
  - [RES-PAS-048] Among those lapped, nobody shall be fewer laps behind than a driver placed above them.
- [RES-PAS-049] The order given is taken as it stands, and not checked against the times.

#### The `FL:` line
- [RES-PAS-050] Where two or more drivers share the fastest lap, a line `FL: <@user_id>`, the first or the last of the paste, may say whose it is.
  - [RES-PAS-051] It overrides the comparison of times entirely, and changes no driver's Fastest Lap.
  - [RES-PAS-052] Without it, the lap goes to the driver among them whose line comes first.
- [RES-PAS-053] A paste with an `FL:` line at both ends shall be refused, saying that only one may be given.
- [RES-PAS-054] So shall a qualifying paste with one, at either end or both, saying that the line is only for race sessions, with any mistakes in its lines listed after.
- [RES-PAS-055] So shall one naming a driver who is not in the results, or who has no Fastest Lap recorded.
- [RES-PAS-056] A race paste holding one `FL:` line and nothing else shall be refused for having no result lines alone.

### What a refusal says
- [RES-PAS-057] A refusal shall give every mistake that can be judged. A line that cannot be read, or a mistake of one kind, hides no other.
  - [RES-PAS-058] Every line that can be read shall be checked for a repeated driver, its driver and team, the team recorded in another session, and the two drivers a team. A driver listed twice counts once towards a team's two.
- [RES-PAS-059] Two checks shall wait, since they would otherwise report mistakes that are not there:
  - [RES-PAS-060] a missing position is reported only once every line can be read, and names only the first one missing; and
  - [RES-PAS-061] the order is judged only once every line can be read and the positions are sound. It names the first driver out of their group and, in a race, also the first lapped driver out of lap order.
- [RES-PAS-062] A mistake of the `FL:` line's driver shall be listed last, naming the driver by mention.
  - [RES-PAS-063] That the driver is not in the results is said only once every line can be read, and that they have no Fastest Lap, where they are listed twice, only where neither line has one.
- [RES-PAS-064] A driver refused shall be told of as the round started, a team being given by its full name: "driver <@…> held no confirmed seat in this division when the round started."; or, for a driver entered under another team, "driver <@…> submitted as IND but held a seat in **Echo Racing** when the round started."; or, for one whose team holds no role, "driver <@…> held a seat in **Echo Racing** when the round started, but that team has no role, so it cannot be entered."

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
- [RES-OUT-001] Once every session of a round is in, the results of each shall be posted in the division's results channel, one table to a session, in the order the sessions are run.
  - [RES-OUT-002] A table is posted as a picture or as text, as the image specification has it. What follows describes the text, and what both show.
- [RES-OUT-003] A qualifying table shows, for each driver, the position, the driver, the team, the tyre, the best lap, the gap, the sanction of each review and the points gained.
- [RES-OUT-004] A race table shows the position, the driver, the team, the time, the fastest lap, the penalties given in the game, the sanction of each review and the points gained, those of the fastest lap included.
  - [RES-OUT-005] It shall name who set the fastest lap, and the lap, whether or not it earned points, so that a lap set outside the points, in a race that confers none for it, or by a driver who did not finish is still shown. The points alone show whether it earned any.
  - [RES-OUT-006] Where drivers share it and no `FL:` line settles it, the one who earned the points for it is named or, where none did, the one placed higher.
  - [RES-OUT-007] The driver named is the one who holds it. A driver who did not start or was disqualified is passed over, though the `FL:` line names them, the next fastest lap being named in their place. This passes no points on.
- [RES-OUT-008] Every posting of results or standings shall name a team by its name, never by a mention of its role.
- [RES-OUT-009] As text, a table names each driver by a mention, which notifies them, and a driver created by test mode by their test name beside it. It notifies nobody else. A picture notifies nobody.
- [RES-OUT-010] As text, a table is headed by the season, the division, the round and the session, with the state of the results beneath.
- [RES-OUT-011] A post too long for one message shall be sent as several, divided between two lines.

#### The values shown
- [RES-OUT-012] A value that does not apply shall read "—".
- [RES-OUT-013] The best lap of a driver who did not finish, did not start or was disqualified shall read as that outcome, whatever lap is recorded for them. That of a classified driver with no lap is left empty.
- [RES-OUT-014] The gap of a qualifying table is worked out from the best laps: to the lap of the driver in 1st position or, where that driver has none, of the first driver holding one. The driver in 1st position, and a driver not classified, show none.
- [RES-OUT-015] The time of a race table is the winner's total time and, for every other driver, the interval to it; for a lapped driver, "+1 Lap" or "+2 Laps"; and for a driver not classified, their outcome.
  - [RES-OUT-016] Where the driver in 1st position has no total time, each shows their own.
- [RES-OUT-017] A time penalty shall be shown in seconds, signed, and as precisely as it was recorded: a whole number with no decimals, "+5s", and any other to three decimals, "+5.500s". It shall never be rounded.
  - [RES-OUT-018] The text and the picture shall show it alike.
- [RES-OUT-019] A disqualification given in a review shall read "DSQ" in the column of that review, and in that of the appeals where both gave one.

### The state shown
- [RES-OUT-020] Every posting of results or standings after a round shall carry the state its results have reached.
- [RES-OUT-021] The posting of a new state shall replace that of the one before it, rather than stand beside it.
- [RES-OUT-022] The results of a round given again shall be posted as Provisional Results, like any other's.

### A session not held
- [RES-OUT-023] A session entered as not held shall have a note saying so in place of its table, in its place among the tables.
  - [RES-OUT-024] It is posted with the round's Provisional Results, and taken down and posted again whenever the round's tables are.
  - [RES-OUT-025] In a resubmission, the table or note of each session shall take the place of the one it amends, the earlier coming down after it.

### Replacing what is posted
- [RES-OUT-026] Every replacement shall be posted before what it replaces is deleted, so that at worst the league keeps the older post rather than losing both.
- [RES-OUT-027] A post standing in a channel the division has since changed shall be replaced in its present channel, and then deleted from the one it stood in.
- [RES-OUT-028] A post Discord refuses shall stop the queue and be tried again, and the stop notice shall name what is posted and where, and no sync command, which would post a second copy. A picture refused shall be posted as text in the same try.
  - [RES-OUT-029] Where only one of the two standings cannot be drawn or posted as a picture, that one alone shall be posted as text.
- [RES-OUT-030] A post a league admin discards shall be named in the log channel, under an entry recorded `Incomplete` rather than `Success`, ending with the commands that post it once the cause is put right: "results rounds sync" and "results standings sync" or, where the season is in Pending completion, amending the round again.
  - [RES-OUT-031] The league manager whose approval it followed shall be told the same in their reply, in place of a plain success.
- [RES-OUT-032] A deletion or an edit Discord refuses, save because the message is already gone, shall stop the queue likewise. It shall never be passed over, nor met with a second table beside the old one. Where the message is gone, the replacement is posted afresh.
  - [RES-OUT-033] One discarded shall be named with a link to each old message it left, for deletion by hand; one discarded before it ever ran names the several messages it covers by number in their channel, and a single one by its channel.
- [RES-OUT-034] A channel a division has never been given shall not be reported: nothing is posted for it, and nothing is owed.
- [RES-OUT-035] Whatever becomes of the posts, what they show stands: the sanctions are applied, the state of the round moves on, and the standings are worked out again.

### Posting a division's results again
- [RES-OUT-036] "results rounds sync" shall post afresh the results of every session of every round of a division, in the order of the rounds, each under the state its round has reached, and delete the messages they replace.
  - [RES-OUT-037] It is a league manager's.
  - [RES-OUT-038] It shall be acknowledged at once, and the reply updated once done, saying that it synced or naming any table a league admin discarded.
  - [RES-OUT-039] It shall be refused while an amendment of the division is open and once the season is in Pending completion or has ended, and again when its turn comes.
  - [RES-OUT-040] With no round holding results, it shall post nothing and say so. With no results channel set, or one that is gone, it shall be refused.

### When something is cancelled
- [RES-OUT-041] Where a round, a division or a season is cancelled, the bot shall post in the division's results channel that no results will be posted for that round, or no further results for that division or season.
  - [RES-OUT-042] The note shall mention and notify nobody, and be posted only while the module is on.
- [RES-OUT-043] For a round, a second note, silent too, shall say in the division's standings channel that the standings do not change for it.
  - [RES-OUT-044] Both shall be posted at the round's own moment, in place of the opening of its submission, or at once where that moment has passed.
  - [RES-OUT-045] Neither shall be posted once the division is cancelled, the season completed or the module switched off.
  - [RES-OUT-046] A round ended cancelled for every session being entered as not held shall be given both as it ends.
  - [RES-OUT-047] One due while the bot was down shall be posted at once and, under test mode, left to "test-mode advance".
- [RES-OUT-048] A note that finds no channel set, or that a league admin discards, shall be named in the log channel, with the command that sets a channel not set. Where it was posted at once with the cancellation, the command's reply shall name it too. Discarding it never reopens a submission.
- [RES-OUT-049] The standings of each division told shall be posted again, as set out under Standings.

## Reviewing a round's results
- [RES-REV-001] A round's results shall go through two reviews in turn, the penalty review and then the appeals review, each worked with buttons in the round's submission channel. No command applies a penalty.
- [RES-REV-002] Every control of both shall be a league manager's.
  - [RES-REV-003] A review belongs to no one manager: any league manager may remove, clear or approve what another staged.
- [RES-REV-004] Nobody shall give a sanction, a correction, a finding of no further action or an attendance pardon to themselves, a league admin included. Approving a review that holds one another league manager gave them is allowed.
- [RES-REV-005] The states of a round, and what each event does in it:

| The round | Its review's controls | A message in its channel | A restart | "results rounds amend" | "round cancel" |
|---|---|---|---|---|---|
| Submission open, nothing accepted | None | Read as results | The submission is opened again | Refused | Closes the submission |
| Submission open, a session accepted | None | Read as results | Every session is cleared, and the submission opened again | Refused | Refused |
| Awaiting report verdicts | The penalty review's | Deleted, with a reply | The review is posted again, what was staged being lost | Refused | Refused |
| A resubmission under way | "Cancel" alone | Read as results | The resubmission ends, and the penalty review is posted again | Refused | Refused |
| Penalty review's approval in hand | All refused | Deleted, with a reply | The approval is finished | Refused | Refused |
| Awaiting appeal verdicts | The appeals review's | Deleted, with a reply | The review is posted again, what was staged being lost | Refused | Refused |
| Appeals review's approval in hand | All refused | Deleted, with a reply, until the round is final | The approval is finished | Refused | Refused |
| Final | None: the channel is gone | | Nothing | Opens an amendment | Refused |

- [RES-REV-006] A message posted in the submission channel during a review shall be deleted, whoever wrote it, with a reply saying why.
  - [RES-REV-007] The reply mentions its author, and is itself deleted after eight seconds.
  - [RES-REV-008] While the round's lane is stopped, the message stands.
  - [RES-REV-009] A resubmission in progress is exempt.
- [RES-REV-010] A review shall name each session as the round names it, in its forms, its lists, its questions, its replies and refusals, and its log lines.

### Opening the review
- [RES-REV-011] Opening a round's review is a change of the queue, asked for when the last session is entered, when a resubmission replaces the round's results, and when a resubmission is cancelled, lapses or fails.
- [RES-REV-012] The round's results and standings shall be posted first, as Provisional Results, after a resubmission included, and the penalty review's prompt after them. A post that fails stops the queue, and the prompt waits behind it.
- [RES-REV-013] The opening is worked on the league's lane, and the prompt follows on the round's.
- [RES-REV-014] A post of the results or standings that is discarded shall be named, with the commands that post it, and the prompt shall still be posted.
- [RES-REV-015] Where the save that opens the review, or the post of its prompt, is discarded, the review shall be opened again at once, a fresh prompt replacing the dead one.
  - [RES-REV-016] No table of the round's shall be posted again where all of them went out. Where one was discarded too, all shall be posted afresh, replacing those that went out.
  - [RES-REV-017] Where it was the save, nothing was changed, and the reply shall say so and that the review is being opened again.
- [RES-REV-018] Discard shall be refused on the jobs that ask for the review again, on those that close its opening, either approval or the opening of the appeals review, and on the one that marks a resubmission. Discarding one would leave the round in its review with no prompt until the bot restarts.
- [RES-REV-019] Where a table's post or the prompt's is discarded, the opening shall be recorded `Incomplete` rather than `Success`, naming each table not posted, with the commands that post it, and the prompt as being posted again. Where both were, the tables shall be named as posted again with the review, and no command given.
- [RES-REV-020] An opening the round no longer needs, since it is cancelled or final, its channel is closed or it has moved on, shall be dropped. One that finds the channel missing or unusable shall stop the queue.

### The penalty review
- [RES-REV-021] The prompt shall carry the staged penalties, the staged pardons, and the buttons "Add Penalty", "No Penalties / Confirm", "Approve", "Resubmit Initial Results" and "Attendance Pardon", with one to remove each entry staged.
  - [RES-REV-022] It shall also name the round and the division, say that the interim results are posted, and list the drivers in the round's results, each once under their current account.
  - [RES-REV-023] A pardon shall be listed by driver and kind, its justification being left to the log channel.
  - [RES-REV-024] It shall warn of the sanctions approving applies: after the pardons, the attendance module's warning of each driver the approval takes to or over a limit, the staged pardons counted, so that they can be pardoned first. It is redrawn as a pardon is staged or removed, and says that no sanction applies where the round is the division's last. Nothing is added where attendance is off or nobody reaches a limit.
- [RES-REV-025] A prompt has room for a limited number of the buttons that remove: nineteen on the penalty review's, the penalties' before the pardons', and twenty on the appeals review's. The entries beyond are listed and applied like the rest, and gain a button as others are removed.
- [RES-REV-026] Neither a prompt nor an approval message shall notify anybody it names.
- [RES-REV-027] A prompt or an approval message too long for one message shall be sent as many as it needs, nothing being cut, its buttons on the last. All of it shall be kept, redrawn, replaced and taken down together.
- [RES-REV-028] "Attendance Pardon" stages a pardon, as the attendance specification sets out.

#### Giving a penalty
- [RES-REV-029] "Add Penalty" shall open a form at once, holding the session, the driver, the sanction, a description and a justification. Closed without being submitted, it leaves no trace.
- [RES-REV-030] The session is chosen from those of the round.
  - [RES-REV-031] One entered as not held is not offered.
- [RES-REV-032] The driver is chosen from a list of the drivers in the round's results, of any session, each once under their current account, by name and in the order of names, whatever their case, two of one name by their Discord user ID. A driver created by test mode is listed by their test name.
  - [RES-REV-033] Where the round has more than 25 drivers, the driver is typed instead: an account name, a test name or a mention of any account the driver has held. A typed Discord user ID, a name that matches nobody and a name that matches more than one shall be refused, the last asking for a mention instead.
  - [RES-REV-034] A driver may be given one whatever has become of their seat since.
- [RES-REV-035] The sanction is "DSQ", a whole number of seconds, positive or negative, or "NFA" for no further action. Fractions of a second shall be refused.
  - [RES-REV-036] It is read in any case, and seconds may carry a "+" and a trailing "s": `5`, `+5`, `5s`, `-3s`.
  - [RES-REV-037] No seconds shall be refused, pointing to no further action.
  - [RES-REV-038] For a qualifying session only "DSQ" and "NFA" are accepted.
  - [RES-REV-039] A negative sanction shall be refused where it takes back more than the time penalties the driver carries in that session, what is staged in the same review counted, or where it would make their total time negative.
    - [RES-REV-040] Those they carry are the penalties given in the game and those of both reviews.
- [RES-REV-041] The description and the justification are both mandatory, and both are published in the verdict.
  - [RES-REV-042] Neither shall be longer than 200 characters.
  - [RES-REV-043] One holding a role mention, "@everyone" or "@here", in any case, shall be refused. A mention of a driver stands.
  - [RES-REV-044] One holding an emoji, the server's own or a standard one, shall be refused, naming it. A symbol that is text by default, such as a tick, a star or an arrow, is no emoji.
  - [RES-REV-045] One holding Discord markup shall be refused, quoting it: formatting (bold, italics, underline, strikethrough, code, spoilers), a heading, quote or subtext line, a masked link, and a mention of a channel, a time or a command. A list and a bare link are no markup.
  - [RES-REV-046] Each refusal shall say which of the two texts is at fault.
- [RES-REV-047] Everything shall be checked as the form is submitted. A driver absent from the results of the session chosen shall be refused, naming the session.
- [RES-REV-048] A driver may be given several sanctions in one session. Each is staged, applied and announced on its own, and seconds add up.
- [RES-REV-049] No further action finds that the incident was investigated and that no penalty follows. It shall alter no classification.

#### Staging
- [RES-REV-050] A penalty, a pardon or a correction staged, removed or cleared, and the prompt redrawn to show it, are jobs of the round's lane.
  - [RES-REV-051] One staged while the lane is stopped is kept, and shown once it clears.
  - [RES-REV-052] "Approve" shall be refused while a staging is still to be shown, and so shall an approval whose message was replaced meanwhile.
- [RES-REV-053] A redraw Discord refuses stops the lane.

#### Resubmitting the results
- [RES-REV-054] "Resubmit Initial Results" shall discard the staged penalties and pardons, take down the prompt and any approval message, and ask for the round's sessions again from the first, in the same channel.
  - [RES-REV-055] It shall be refused, and nothing discarded, where the submission channel no longer exists.
  - [RES-REV-056] The press shall be recorded as one entry in the log channel, naming who pressed and every penalty and pardon discarded.
- [RES-REV-057] The results already given shall stand, published and counted, until every session has been given again, and shall then be replaced all at once.
- [RES-REV-058] The new tables shall then be posted, each earlier one coming down once its replacement stands.
- [RES-REV-059] It shall carry a button "Cancel", a league manager's, which ends it at any step, the choice of a points configuration included, and posts the penalty review's prompt again. The earlier results are kept, and the penalties and pardons discarded are not restored.
  - [RES-REV-060] Once the prompt is back, "Resubmission cancelled. The earlier results stand." shall be posted in the channel, and the log channel shall record the cancellation, naming who cancelled, and saying that the earlier results stand and that the button is pressed again to start over.
- [RES-REV-061] However it ends, every message still offering its points configurations shall close in place, with no buttons: "ℹ️ This choice is closed: the resubmission ended." A press on one still standing shall be refused, and shall not enter its session in a later resubmission.
- [RES-REV-062] One that fails before its results are saved shall end as a cancelled one does, and say so in the channel.
  - [RES-REV-063] One that fails before any session is pasted, the round being gone or the division's data unreadable, shall be recorded as the button's failure, naming who pressed it and saying that the earlier results stand.

#### Approving with no penalties
- [RES-REV-064] "No Penalties / Confirm" goes on with no penalty applied. It shall not approve, but post the approval message set out below.
- [RES-REV-065] Where penalties are staged, it shall first ask, in a private panel, whether they are to be discarded. The staged pardons are kept.
  - [RES-REV-066] The buttons are "🗑️ Clear and proceed with no penalties" and "Keep it", the question ending by saying so. The first leaves the panel reading "✅ Confirmed. The outcome follows.", and "Keep it" "↩️ Kept. Nothing was done from this confirmation."
  - [RES-REV-067] A lapse says that nothing was done from it and that "No Penalties / Confirm" is to be pressed again if it is still needed.
  - [RES-REV-068] It lapses after a minute.
  - [RES-REV-069] A press refused because the review has moved on closes the panel in the refusal's words.
  - [RES-REV-070] "Keep it" and a lapse shall each be recorded in the log channel.

#### The approval message
- [RES-REV-071] The approval message carries "Approve", which approves, and "Make Changes", which goes back to the review with what is staged intact.
  - [RES-REV-072] It lists what approving applies, the pardons staged included, without their justifications, and shall not say that nothing is staged while any is.
  - [RES-REV-073] It carries the prompt's warning of sanctions.
- [RES-REV-074] It shall be withdrawn when anything staged changes or "Make Changes" is pressed.
  - [RES-REV-075] A second shall replace the first, the new one being posted before the old is deleted, and only the buttons of the last shall act. A post or a deletion Discord refuses stops the round's lane, what stood being left.
- [RES-REV-076] Where the submission channel can no longer be reached, "No Penalties / Confirm" shall be refused, saying that the approval message could not be posted, and start nothing.

#### Approving the penalties
- [RES-REV-077] "Approve", on the prompt, shall approve at once what is staged. It shall be unavailable while no penalty is staged, whatever pardons are.
- [RES-REV-078] Approving shall:
  - [RES-REV-079] apply every penalty staged and grant every pardon;
  - [RES-REV-080] work out again the positions, the times and the points of the sessions affected, and the standings of the round and of every later one;
  - [RES-REV-081] announce one verdict for each penalty, and for each finding of no further action;
  - [RES-REV-082] post the round's results and standings again as Post-Race Penalty Results; and
  - [RES-REV-083] open the appeals review in the same channel.
- [RES-REV-084] An approval with nothing staged does the same, with no verdict to announce.
- [RES-REV-085] What it writes shall be saved together: the penalties, the points, the round's attendance, the standings and the round's new state. A failure of any of them shall change nothing, leave the review open and stop the queue, so that a round is never published as approved with its old points.
  - [RES-REV-086] Once a league admin discards that job, the reply shall say that nothing was changed and to press "Approve" again, and the review shall be opened again at once.
- [RES-REV-087] The round's attendance is part of that save, since the automatic sanctions are judged by it. A failure to record it therefore fails the approval whole, and the league manager is told as above.
  - [RES-REV-088] A sheet or an announcement that fails leaves the record right, and shall not be reported as though the record were at fault.
- [RES-REV-089] The posts shall follow in this order: the verdicts under one heading; the attendance sheet, and the sanctions with the lineups they change; the results and the standings, so that the tables show the seats as the sanctions leave them; and last the appeals review's prompt.
  - [RES-REV-090] One Discord refuses stops the queue and is tried again, save the appeals review's prompt, which stops the round's lane alone.
  - [RES-REV-091] An attendance sheet or a lineup whose channel is not set stops the queue, naming the command that sets it.
- [RES-REV-092] The prompt and the approval message shall be taken down once the results and standings stand.
  - [RES-REV-093] While they are being posted, a notice in the channel says that they are being updated.
- [RES-REV-094] The league manager shall be told at once, seen by them alone, that the approval is under way, with the number of its job, and the reply shall be updated once it is done: "Round 3's reports are approved (Division 1): 2 penalties applied. Its appeals review is posted below."
  - [RES-REV-095] It shall name the pardons granted where only those were staged, say so where nothing was, and say what was not done where a job was discarded.
- [RES-REV-096] A second approval pressed while the first is waiting, being carried out or stopped shall be refused, as shall every other control of the review.
- [RES-REV-097] One asked before a newer prompt replaced the one pressed, or while the division is being amended, shall be refused when it comes to run.
- [RES-REV-098] A restart while it is in hand shall finish it, every verdict being announced once.

### The appeals review
- [RES-REV-099] The appeals review's prompt carries the corrections staged, the buttons "Add Correction", "No Changes / Confirm" and "Approve", and one to remove each correction.
  - [RES-REV-100] It shall also name the round and the division, and say that the post-race penalty results are posted.
- [RES-REV-101] "Add Correction" opens the form "Add Penalty" does, which takes and refuses the same values, no further action included.
  - [RES-REV-102] A correction adds to what the penalty review decided, and is how that is overturned: a penalty of seconds is taken back with a negative sanction.
  - [RES-REV-103] An appeal shall be able to lift a disqualification given in the penalty review.
- [RES-REV-104] "No Changes / Confirm" shall post an approval message, as "No Penalties / Confirm" does, and leave the round in its review with nothing posted again until that is approved.
  - [RES-REV-105] With nothing staged it reads "✅ **No corrections staged.** Approve to finalise the round with no correction applied."
  - [RES-REV-106] Where corrections are staged, it shall first ask whether they are to be discarded, in a private panel as the penalty review's: "🗑️ Clear and proceed with no corrections" or "Keep it", each closing it in the same words, and a lapse naming "No Changes / Confirm".
  - [RES-REV-107] Once confirmed, the corrections are cleared, and the approval message is posted after it.
  - [RES-REV-108] Where the submission channel cannot be reached, the press shall be refused before anything is cleared, saying that the approval message could not be posted.
- [RES-REV-109] "Approve", on the prompt, shall approve at once the corrections staged.
  - [RES-REV-110] It shall be unavailable while none is.
- [RES-REV-111] Approving shall apply every correction, work out again the positions, times, points and standings as the penalty review's approval does, post the round's results and standings again as Final Results, announce one verdict for each correction, make the round final, and delete the submission channel.
  - [RES-REV-112] The results and standings shall be posted first, then the verdicts under a heading of their own, and the channel deleted last.
- [RES-REV-113] The corrections, the points, the standings, the round's final state, what becomes of its division and the closing of its submission shall be saved together, before any post. A stop afterwards leaves a final round with no review to restore, which a restart finishes.
  - [RES-REV-114] Where that save is discarded, the appeals review shall be opened again at once, as the penalty review is.
- [RES-REV-115] Where the division is then done, the season's passage to its next state shall be asked for as a change of its own.
- [RES-REV-116] The league manager shall be told at once that the approval is under way, with the number of its job.
  - [RES-REV-117] The channel being deleted, and the reply with it, the outcome shall be told in the interaction channel, as one line naming the round, the division and who approved, mentioning nobody, followed by anything not done and the notices of the pictures.
  - [RES-REV-118] A reply in a channel the approval has deleted shall not be updated, nor an error recorded for it.
- [RES-REV-119] A control of the appeals review shall act only while the round awaits its appeal verdicts. A second approval pressed while the first is in hand shall be refused, corrections being applied once, and once an approval is under way or done every other control shall be refused, saying why, and stage nothing.
- [RES-REV-120] Where its prompt cannot be posted once the penalties are approved, the round's lane shall stop at the post.
  - [RES-REV-121] Where a league admin discards it, the reply to that approval, while it can still be updated, shall say that the reports are approved and that the appeals review could not be posted, the approval shall be recorded `Incomplete`, and the appeals review shall be opened again at once.

### A control out of its time
- [RES-REV-122] A control of the penalty review shall act only while the round awaits its report verdicts. Once they are approved, while a resubmission is collecting, or once a newer prompt has replaced the one pressed, a button or a form of it shall be refused, saying why, and change nothing.
- [RES-REV-123] After a restart, every button of the prompt or approval message it left behind, of either review, shall be refused privately as "⛔ This is no longer in use. Nothing was changed.", and recorded. The message stands until the new prompt replaces it.

## Verdicts
- [RES-VER-001] Every penalty and every correction shall be announced in the division's verdicts channel, one verdict to each, and so shall every finding of no further action. The verdict is what tells a driver why their classification changed.
- [RES-VER-002] A verdict shall give the season, the division, the round and the session, the driver, what was decided, the description and the justification. As a picture, it is as the image specification sets out.
  - [RES-VER-003] What was decided reads in words: "5 seconds added", "3 seconds removed", "Disqualified" or "No further action".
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
  - [RES-VER-013] A heading discarded shall be named as not posted, what it would have headed then standing beneath none.
  - [RES-VER-014] The report shall direct the league manager to post the decision by hand once the cause is put right.
- [RES-VER-015] A division with no verdicts channel shall be reported, not passed over: the queue stops at the heading and, once that is discarded, again at each verdict or attendance sanction.
- [RES-VER-016] An automatic attendance sanction is a verdict for this purpose. Applying the sanctions again never announces one already applied, so one not announced shall be reported as applied but not announced.
- [RES-VER-017] The decision itself stands regardless: only its announcement is outstanding.

### A verdict replaced
- [RES-VER-018] An amendment of a round shall announce the round's verdicts afresh and remove those they replace, as set out under Amending a round.
  - [RES-VER-019] One left standing shall be named as still standing, rather than a clean replacement being claimed.
- [RES-VER-020] Switching the module off once a season's placements are confirmed removes the season's verdicts, as set out under Switching off.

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
  - [RES-AMD-033] A session cannot be made one not held by an amendment.
  - [RES-AMD-034] Only what the member who ran the command types is read. A message of anybody else is left standing, unanswered.
  - [RES-AMD-035] A paste is deleted from the channel once read.
- [RES-AMD-036] A session keeps its points configuration where that is still attached to the season. Otherwise one shall be chosen for it, by any league manager.
- [RES-AMD-037] Each paste, and each choice of a points configuration, shall be awaited for five minutes from when its prompt appears. One made in time counts though its turn waits.
  - [RES-AMD-038] Where they pass, the amendment shall end as a refused paste ends it, and the member who ran the command be told that it lapsed and may be run again.
  - [RES-AMD-039] A button pressed once they have passed shall be refused, seen by its presser alone, and recorded, the message left as it stands.
- [RES-AMD-040] A paste refused shall end the whole amendment, the pastes already accepted included, with nothing written. The sessions are not asked for again: every one is to be prepared beforehand.
  - [RES-AMD-041] So shall results that leave out a driver who carries a verdict, the refusal naming each.
  - [RES-AMD-042] The reason shall be said in the channel, or the log channel pointed to for it, and the channel then deleted. The refusal shall then be told in the interaction channel, as one line naming the round, the division and who opened the amendment, mentioning nobody, and saying that nothing was changed, the command to run again and the reason.
  - [RES-AMD-043] Every mistake found shall be given. A single one stays on that line. Several are listed beneath it, one to a line, each starting "- ", there and in the log channel, a list too long for one message being divided between two mistakes.

### The reports and the appeals
- [RES-AMD-044] A verdict shall survive an amendment: each penalty and correction shall follow its driver onto the corrected results, with its justification, who gave it and when.
- [RES-AMD-045] Approving a stage shall leave the round carrying exactly the reports, appeals and pardons that stage held, so that amending a round twice leaves it as the second amendment settled it, and adds nothing to the sanctions of the first.
  - [RES-AMD-046] One approved without change leaves the decisions exactly as they stood.
- [RES-AMD-047] The attendance pardons of the round may be changed in the report stage, and there alone.
  - [RES-AMD-048] They are shown only while the attendance module is on.
- [RES-AMD-049] The two stages are worked as the reviews of a round are, save that:
  - [RES-AMD-050] "Resubmit Initial Results" is not offered: results are given again by cancelling the amendment and opening another;
  - [RES-AMD-051] the reports' prompt carries no warning of sanctions, sanctioning nobody, and the appeals' prompt and its approval message carry it, the last stage applying them;
  - [RES-AMD-052] the last stage's approval message says that approving commits the amendment and, with nothing staged, reads "✅ **No corrections staged.** Approve commits the amendment with no correction applied.";
  - [RES-AMD-053] the channel is not locked, a message typed in it being left to stand; and
  - [RES-AMD-054] approving a stage moves nothing: the round stays final, its division is not finished again, and its season is not moved on again.
- [RES-AMD-055] A stage shall be approved once. A second approval shall change nothing, and one pressed while the first is in hand shall be refused.
- [RES-AMD-056] Approving the reports shall save the reports and the points they move together, take down its prompt and approval message, and post the appeals' prompt. A control that would change a report or a pardon after that shall be refused, saying why.
- [RES-AMD-057] Approving the appeals shall save the corrections, the points, the pardons, the standings, the attendance and the end of the amendment together, then rebuild the division's channels and delete the amendment's.
  - [RES-AMD-058] The outcome shall be told in the interaction channel, as one line naming the round, the division and who approved, mentioning nobody, followed by what could not be posted and the notices of the pictures.
  - [RES-AMD-059] From then the amendment can no longer be cancelled.

### One not carried through
- [RES-AMD-060] An amendment whose reports and appeals are not both approved within half an hour shall be undone: the round is put back as it stood before the amendment began, and the log channel told that it lapsed and may be run again. Nothing is posted again, nothing having been posted.
  - [RES-AMD-061] The half-hour runs from when the corrected results are written, and covers both stages. Approving the reports does not extend it.
  - [RES-AMD-062] Whether it has passed is looked at every five minutes.
- [RES-AMD-063] "❌ Cancel Amendment" undoes it on the same terms, at any point before its last stage is approved.
  - [RES-AMD-064] It is any league manager's.
  - [RES-AMD-065] One cancelled before its results were written has nothing to undo, and simply ends.
  - [RES-AMD-066] The amendment's channel is deleted, and what became of the round shall be told in the interaction channel, as one line naming the round, the division and who cancelled, mentioning nobody, and saying whether the round was put back or nothing was written, and the command to run again.
- [RES-AMD-067] One cancelled or lapsed shall be recorded in the log channel, naming who cancelled it, or who opened it, with what became of the round and the command to run again.
- [RES-AMD-068] While the approval of a stage is stopped, or the prompt of the next waits behind a stopped job, the amendment shall neither lapse nor be cancelled: "❌ Cancel Amendment" shall say that the stage is being approved, and a Retry approves it even after the half-hour.
  - [RES-AMD-069] Once a league admin discards it, the amendment is left at its stage. It is undone where its half-hour has passed, and otherwise the approval may be pressed again before it does.
  - [RES-AMD-070] An approval of the reports that lands after the half-hour does not extend it. The reply shall say that it has passed, that the amendment will be undone in the next few minutes and to run the command again, and not that the appeals stage is posted.
- [RES-AMD-071] A fault of the bot's own in any step of an amendment stops that job, and undoes nothing. The notice names the kind of fault in plain words, never its detail.
  - [RES-AMD-072] One in a paste's turn or a stage's prompt stops the amendment's own lane alone, and one in the writing of the results the league's.
  - [RES-AMD-073] Where the command's own reply can still be updated, it shall say that the request is stopped. The reply that follows a discard names what was not done.
  - [RES-AMD-074] Where the channel cannot be reached to open the appeals stage, and that post is discarded, the reply shall say so. The amendment then lapses or is cancelled, and the command is run again.

### Rebuilding the division's channels
- [RES-AMD-075] An approved amendment shall rebuild what the division's channels show, in this order: the verdicts of each round, its reports' before its appeals'; the attendance sheet and the sanctions it owes; and then the results and the standings of each round, so that the tables show the seats as the sanctions leave them.
- [RES-AMD-076] The results and standings of every raced round of the division shall be posted again, in the order of the rounds, and not those of the amended round alone, which would leave the channel out of order.
- [RES-AMD-077] All the verdicts of the amended round, and of every later round that is not cancelled, shall be announced again, in order, and not only those the amendment changed.
  - [RES-AMD-078] Those of earlier rounds stay as they are.
- [RES-AMD-079] The verdicts a round's replace, and their heading, shall be removed only once every one of that round's replacements is posted. Where one could not be, the originals shall be left standing, and the league told which, with a way to find each.
  - [RES-AMD-080] A round left with no verdict has its earlier ones and their heading removed likewise.
  - [RES-AMD-081] A heading that also stands over an attendance sanction shall be kept, the sanction staying where it is.
- [RES-AMD-082] A sanction the rebuild owes shall be posted beneath the heading it posts for the round the sanction falls due at or, where it posts none for that round, beneath one raised for it, so that none reads as belonging to an earlier round. The round may then show two headings.
- [RES-AMD-083] The attendance sheet shall be posted again once, for the round the running totals stand at.
- [RES-AMD-084] Whatever could not be posted shall be told to the league. The posts are otherwise replaced as Replacing what is posted sets out.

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
  - [RES-STA-014] for drivers, having taken part in at least one session, of any kind, before having taken part in none; and
  - [RES-STA-015] the final tiebreak.
- [RES-STA-016] Only the finishes of a Feature Race count for the second and the third.
  - [RES-STA-017] Only a classified finish counts: a driver who did not finish or was disqualified has taken no position.
- [RES-STA-018] The final tiebreak is by the name of the team, in alphabetical order, with the reserve team after every other and a driver with no seat in the division after the reserves; then, within a team, by the name of the driver; and then by the smaller Discord user ID or, for two teams of one name, the one added to the division first.
  - [RES-STA-019] Drivers are ordered by the name the standings show, as it reads when they are worked out. Where a driver has been renamed since, a round posted again later may place two entries tied on everything else the other way about.

### Working them out
- [RES-STA-020] Both shall be worked out after the results of each round.
  - [RES-STA-021] The standings after a round count every round of the division numbered up to it, whatever the order in which they were added to the calendar or run, and none numbered after it.
  - [RES-STA-022] Where a round's results are amended or sanctioned, the standings of that round and of every later one shall be worked out again.
- [RES-STA-023] They shall be kept for each round, so that the course of a championship can be followed: for each driver and team, the points so far, how many times each position was taken, and the round in which it was first taken.

### The posts
- [RES-STA-024] As text, the standings of a round are one post, the drivers' first and the teams' after, each entry giving its position, its name and its points. Its heading names the season, the division, the round and the last of its sessions to hold results, with the state of the results beneath.
- [RES-STA-025] "results reserves toggle" shall show or hide the reserves in a division's driver standings. It is that division's alone, and they are shown by default.
  - [RES-STA-026] Hidden, a reserve gains points all the same.
  - [RES-STA-027] Shown, a reserve is listed once they hold points or have taken part in a session.
  - [RES-STA-028] A hidden reserve keeps their position, so that the positions listed pass over it.
  - [RES-STA-029] It shall switch to the state opposite the one that stood when the command was run. Where that already stands as it is carried out, it shall change nothing and say so.
  - [RES-STA-030] It posts nothing again: it takes effect with the next standings posted.
- [RES-STA-031] "results standings sync" shall post afresh the standings of each round of a division that has results, in the order of the rounds, each under the state its round has reached, and delete every standings post they replace. They are worked out again as it is carried out.
  - [RES-STA-032] It shall be acknowledged at once, and the reply updated with the outcome.
  - [RES-STA-033] It and "results reserves toggle" are a league manager's.
  - [RES-STA-034] It shall be refused where "results rounds sync" is.
  - [RES-STA-035] With no round holding results, it shall post nothing and say so. With no standings channel set, or one that is gone, it shall be refused.

### The opening and final classifications
- [RES-STA-036] When a season's placements are first confirmed, an opening classification shall be posted in the standings channel of each division: the grid before a round has been run, with every driver seated outside the reserve team, and every team, on no points.
  - [RES-STA-037] With nothing scored, it is ordered by the final tiebreak alone.
- [RES-STA-038] When a season is completed, a final classification shall be posted there, that of the last round of the division whose results were posted. A division that ran no round, or was cancelled, has none.
- [RES-STA-039] As a picture, neither carries any text beside it. As text, each is headed "Opening Classification" or "Final Classification".
- [RES-STA-040] Neither replaces the standings of a round, and neither is reached by "results standings sync" or posted again, save that the opening classification:
  - [RES-STA-041] gives way to the first round's standings where only the latest are kept; and
  - [RES-STA-042] is posted again, in the place of the earlier, upon a cancellation in a division with no round raced.
- [RES-STA-043] A failure of either shall never prevent the placements from being confirmed or the season from completing, nor one division's failure another's.
  - [RES-STA-044] Each is a job of the queue. A picture Discord refuses is posted as text in the same try, and a text it refuses stops the queue until it is retried.
  - [RES-STA-045] One a league admin discards shall be named by the confirmation or the completion it follows. The division then has none, and no command posts it again.
  - [RES-STA-046] A retry shall first remove any part already posted, and then post it whole, a removal that fails stopping the queue again.
  - [RES-STA-047] A part left standing by a discard shall be named with its channel and message, for deletion by hand.
  - [RES-STA-048] A division with no driver to list has none posted, and none is owed.

### What the standings channels keep
- [RES-STA-049] "results standings keep" shall set whether the standings channels keep the standings of "Every round" or "Only the latest". It is a league manager's, one setting for the whole league.
  - [RES-STA-050] A league that never chose keeps every round's, and the opening classification.
  - [RES-STA-051] It belongs to the league and not to a season: it may be changed at any time while the module is on, with no season or in Pending completion too.
  - [RES-STA-052] It shall be acknowledged at once, its reply updated with the outcome, and be recorded like any setting of the league. A value already held changes nothing and says so.

#### Only the latest
- [RES-STA-053] The standings of a round, once posted, replace those of every earlier round of the division, and the first round's replace the opening classification.
- [RES-STA-054] The latest is the last raced round of the division, in the order of the rounds. A round reviewed after a later one counts in the latest's standings all the same.
  - [RES-STA-055] Wherever this document has the standings of several rounds posted again, those of the latest raced round alone are posted.
  - [RES-STA-056] Where that round's results are withdrawn, the standings of the raced round before it go back up. Where none is left, the channel stays empty until the next is raced.
- [RES-STA-057] The final classification is posted beside the last round's standings, and nothing removes it. The results are untouched: every round's stay posted.

#### Changing the setting
- [RES-STA-058] A change shall act at once on the standings channel of every division of the live season, one called off included, each by a job of its own, and the reply shall say so. Where there is no live season it acts on none.
  - [RES-STA-059] Where the jobs could not be asked for, the setting stays, and the reply shall say that the channels were not changed and name the command that does it: "results standings sync" or, in Pending completion, amending the round again.
- [RES-STA-060] To "Only the latest", the latest raced round's standings are posted afresh, and those of every earlier round, and the opening classification, are then deleted. The final classification stays.
- [RES-STA-061] To "Every round", the standings of every raced round are posted afresh, in the order of the rounds, each old message deleted after its new one. The opening classification is not brought back.
- [RES-STA-062] A division with nothing raced, or with no standings channel, is left as it stands.
- [RES-STA-063] A division with an amendment open is left to the amendment's rebuild, which applies the setting. The log channel shall say so, and that "results standings sync" applies it once the amendment ends.
- [RES-STA-064] A job reached once the module is off, the setting has been switched again or its division is gone shall be dropped, the log channel saying why.
- [RES-STA-065] A standings channel that is gone, or that the bot cannot post in, stops the queue until the league puts it right and presses Retry.

### When something is cancelled
- [RES-STA-066] Where a round, a division or a season is cancelled, or a round ends cancelled for every session being entered as not held, the standings of the latest raced round of each division told shall be posted again, as a picture or as text, a cancelled round being shown cancelled in the picture.
  - [RES-STA-067] It is posted only while the module is on, and only where that round's standings were posted before.
  - [RES-STA-068] It is made at once with the cancellation, after the division's results note where that is posted at once, and never waits for a note that waits for the round's moment.
- [RES-STA-069] Where no round of the division is raced, its opening classification shall be posted again instead, where one stands, listing the drivers seated when it is posted.
- [RES-STA-070] A repost a league admin discards shall be named in the reply and the log channel, with what puts it right: "results standings sync" while the season is being raced, or amending the round again in Pending completion.
  - [RES-STA-071] Under a season's cancellation, and for the opening classification at any time, it says that the earlier post stands, and names no command, none posting it again.
  - [RES-STA-072] The deletion of an earlier post, or a part of a repost left standing, shall be named with its channel and messages, for deletion by hand.

## What is recorded
- [RES-LOG-001] Every change this module makes, and every refusal, cancel and lapse, shall be recorded in the log channel, as the core specification's "The record of what changed" has it.
- [RES-LOG-002] Every paste given as a round's results, accepted, turned away or refused, and every session entered as not held, shall be recorded, naming the season, the division, the round and the session.
  - [RES-LOG-003] A paste of a first submission or a resubmission shall be recorded with its text, to its first 500 characters.
  - [RES-LOG-004] The text of a paste turned away because an earlier one waits, or given to an amendment, shall not be recorded, though its refusal is.
- [RES-LOG-005] A command that sets points shall record each value it changes, from what to what, and the log line of a paste or an import shall list every value set.
- [RES-LOG-006] The approval of a change to a season's points shall record each value changed, from what to what, and how many rounds were scored again.
- [RES-LOG-007] Every press that changes a review shall be recorded, naming the member, the round and what was staged, removed or cleared: each penalty, pardon and correction staged, each removal and each clearing, "No Penalties / Confirm" and "No Changes / Confirm" once their approval message is posted, "Make Changes" and "Approve". So shall every refusal, that of a review whose channel can no longer be reached included.
- [RES-LOG-008] The approval of a review shall record the round, the division, the member and what was applied, with, for each driver sanctioned, their points in the championship and, for each session of the round they have a result in, their position and points, before and after.
- [RES-LOG-009] An amendment shall be recorded once its results are written, and again once its last stage is approved, naming the season, the division, the round and the sessions.

## When the bot restarts
- [RES-RST-001] A change in hand on the queue when the bot stops shall be carried on when it starts, as the core specification's "How a change is carried out" has it, an approval of a review or of an amendment's stage among them.
- [RES-RST-002] A first submission part-way through its sessions shall be cleared, its channel deleted and a fresh one opened, and the league told in the log channel to give every session again.
- [RES-RST-003] A round awaiting its verdicts shall have its review posted again in its channel, the old prompt and any approval message being deleted. What was staged is lost.
- [RES-RST-004] A resubmission shall end, the earlier results kept and the penalty review posted again. The channel shall be told that the sessions entered so far were lost, and the log channel record a lapse, naming who started it.
  - [RES-RST-005] Where the channel is gone, the resubmission shall still be ended and its lapse recorded, and nothing posted in the channel.
- [RES-RST-006] A final round whose submission channel is still there shall have it deleted, and not be reviewed again.
- [RES-RST-007] An amendment with no stage in hand shall be undone, as set out under One not carried through, and its channel deleted.
  - [RES-RST-008] One with a paste or a choice of configuration in hand goes on.
  - [RES-RST-009] It shall be recorded as a lapse, naming who opened it. Where there was nothing to put back, it is recorded without being called a lapse: who opened it, that a restart ended it, and what to run.
- [RES-RST-010] What else is picked up is set out in the core specification's "When the bot stops".

<!-- Below: the former text, until every section above is in place. -->

- <COMMAND CHANGE> The results and standings module may be enabled via a "module enable" command akin to the weather and signup modules. May only be used by league admins.
- <COMMAND CHANGE> The results and standings module may be disabled via a "module disable" command akin to the weather and signup modules. May only be used by league admins.
- The results and standings module is disabled by default.

## Assigning channels to divisions
- <COMMAND CHANGE AND NEW COMMAND> When adding a division, the command shall no longer intake a weather forecast channel. Instead, there will be a new "weather channel" command that has as input a division name and a channel, which serves a similar purpose.
- It shall not be possible to confirm a season's placements if the weather module is enabled and not all divisions have a weather forecast channel configured.
- <NEW COMMAND> There will be a new "results channel results" command that has as input a division name and a channel on which race results shall be posted by the bot, formatted.
- <NEW COMMAND> There will be a new "results channel standings" command that has as input a division name and a channel on which standings shall be posted by the bot, formatted.
- There shall be a "results channel verdicts" command that has as input a division name and a channel on which penalty and appeal verdicts shall be posted by the bot. Automatic attendance sanctions are announced in the same channel.
- If the results & standings module is enabled, confirming a season's placements shall fail if any division lacks a results channel, a standings channel or a verdicts channel, or if no points configuration is attached to the season. Each missing item shall be named individually.
    - The confirmation shall also fail if a points configuration attached to the season no longer exists in the league points schema store, naming each such configuration and saying how to put it right. A season shall never be left unconfirmable without being told why.
- A results, standings or verdicts channel shall be one the bot can post in and take its own posts down from: View Channel, Send Messages and Read Message History, and Attach Files where that channel's graphic (results, standings, verdicts, verdict banner) could be posted as a picture. Confirming a season's placements shall name a division whose channel lacks any, with what it lacks, as it names one that is gone, and the checks that precede a repost or an approval judge a channel by the same. The command setting one shall refuse a channel lacking any, as the core specification's Channels sets out.
- **Moving a results or standings channel carries the posts already up across.** Decided 2026-11-25 (#667). Setting the channel again, to another, saves it at once, and the tables (results) or standings (standings) already posted for the division shall then be posted in the new channel, each before its old message is deleted from the channel it stood in, as the "results rounds sync" and "results standings sync" commands do, and no further than they: the verdicts channel carries nothing, and the other kind of post stays where it is. The carry is a job of its own on the league's lane, so it waits behind a stopped job as a sync does, and a setting never stops the queue. A first set, and the replacement of a channel that is gone or that the bot lacks a permission in, carries nothing where the posts stood in it: they went with it or cannot be reached, and the channel is always replaceable, as a repair. Where the posts still stand in an earlier channel, because a carry into the channel now gone is still waiting, they are carried from there into the replacement.
    - A channel that still stands shall not be moved away from while an amendment of one of the division's rounds is open, nor while the season is Pending completion, the reply naming the amendment and the round, or the season, and what lifts it, and changing nothing. The corrections of an amendment are not approved and the posts to carry would publish them, and the sync commands are refused in Pending completion, as the core specification's Building a season sets out.
    - A carry that finds, as it starts, that it is no longer due (results switched off, the season's racing ended, an amendment opened, the division gone, or the channel moved again since) shall be dropped, and the log channel shall say that nothing was carried and why, naming the old channel where the posts stay in it, which they do not where results was switched off, the switch-off having taken them down. Where the season is Pending completion the posts stay for the rest of the season, the syncs being refused; where an amendment opened, the league may post them in the new channel by the sync command once the amendment ends; where the channel moved again, the later move carries them from where they stand, and a channel set back to the one they stand in carries nothing. A carry whose new channel has gone or lacks what the bot needs of it shall stop the queue, as any post to a channel that is gone does, the league setting the channel and pressing Retry.
    - A post Discord refuses stops the lane and is tried again; a post a league admin discards shall be named in the log channel, the carry recorded `Incomplete` with the posts not carried and the sync command that posts them, and its line `Success` otherwise, naming both channels. Where the results were posted as pictures, the notices of a sync apply.
- It shall not be possible to enable the results & standings module once the season's placements have been confirmed.
- Enabling the results & standings module shall check each division's results, standings and verdicts channels it kept while disabled, as the core specification's Modules section says: one no longer on the server, or given to another setting meanwhile, shall be named for the league to set again, and the latter cleared from the module; one lacking what the bot needs of it, as above, shall keep the module disabled, the reply naming what it lacks. Decided 2026-11-17 (#449).
- Disabling the results & standings module shall remain possible once the season's placements have been confirmed. A league that finds its results unworkable part-way through a championship shall be able to stop running them, and shall not be held to the module until the season ends.
- Disabling the results & standings module once the season's placements have been confirmed shall destroy that season's results entire: every classification recorded, every standing computed from them, and every results and standings message already posted shall be deleted, each from the channel it was posted in, even one the division's results or standings channel has been changed from since. The module's configuration shall be kept — the points configurations, the season's own copy of them, the league's standings setting, and each division's results, standings and verdicts channels — those being settings rather than output. Every penalty and appeal verdict already announced shall be removed from where it was posted, and the banner heading its round's verdicts with it; the announcement of an automatic attendance sanction shall stay where it is, as shall a banner that also heads one. The note this module posted in a results channel, and a round's note in a standings channel, that a round or a division was called off shall be removed too (decided 2026-11-11, #455), a season's own note excepted, a season called off being an archive. Decided 2026-09-21 (#189), withdrawing the rule that announced verdicts remain. A removal the bot cannot make is a job like any other: it shall stop the queue and be tried again as the core specification sets out, and shall not be given up on at the first failure. Where a league admin discards it, the messages it would have removed, and the submission and amendment channels it would have deleted, shall be named to the league with a link to each, for removal by hand, and shall not be counted as removed. Decided 2026-10-02, withdrawing the rule of 2026-09-21 that a removal is tried once. An amendment still open shall be ended and its channel deleted, the round it was amending being destroyed with the rest.
- Disabling the results & standings module once the season's placements have been confirmed shall end every round of that season still awaiting results, report verdicts or appeal verdicts, each round being closed as having run without results. Nothing else could ever move such a round once the module is gone, and a round left waiting would hold its division open and its season uncompletable for ever. A round whose moment has not yet come shall be left alone, being closed in its own time by the passage of that moment. The rounds shall be closed in the same moment as the module is switched off, the season's rows being erased in that moment too, so that a stop at any point leaves the season completable; and where a job is discarded after the switch-off, the league shall be told that the season can still be completed and that some of its messages may remain for removal by hand. Where the switch-off itself is discarded, nothing shall have been changed and the league shall be told that the module is still on. Decided 2026-09-21 and 2026-10-02.
- Disabling the results & standings module shall first tell the league what the disable will destroy and what it will keep, and shall write nothing until the league confirms, with "🔌 Disable and delete the results" ("🔌 Disable both" where attendance is enabled) or "Keep it". This shall be so whether or not the attendance module is enabled.
- Disabling the results & standings module shall disable the attendance module with it.

## Results
### Design
#### Points configurations
- There is no default points position configuration for a league (every position of every possible session gives 0 points).
- The schema of points configuration is as follows:
    - League
        |
        --> Points schema store
            |
            --> Configuration "100%"
                |
                --> Session "Sprint Qualifying"
                    |
                    --> 1st = 3 points
                    --> 2nd = 2 points
                    ...
                | 
                --> Session "Sprint Race"
                    |
                    --> 1st = 10 points
                    --> 2nd = 9 points
                    ...
                    --> Fastest lap = 1 point
                    --> Fastest lap position limit = 10
                ...
                --> Session "Feature Qualifying"
                ...
                --> Session "Feature Race"
            |
            --> Configuration "75%"
            ...
            --> Configuration "50%"
            ...
            --> Other configurations...
        |
        --> Season
            |
            --> Points schema store
                |
                --> Configuration "100%"
                ...
                --> Configuration "50%"
            |
            --> Modification schema store

    END
- The design shall follow the idea that a league manager may add, remove or modify the configurations in the schema store, then attach and detach them from a season whose placements are yet to be first confirmed via a "weak link". Once the season's placements are first confirmed from the "placements review", the attached configurations' settings are copied over to the season's points schema store and remain completely independent of the league's configuration.
    - In practice, this means that any changes done while there is no season, or before a season's placements are first confirmed, will be valid to any season whose placements are confirmed in the future, regardless of whether the modified configuration is attached or not.
    - However, once the season's placements have been confirmed, the modifications done to the configurations in the league points schema store are NOT applied to the season's own configuration of the same name.
- There shall be the possibility to amend a points system mid-season, but it will require higher permissions. Once an amending session is started (by enabling amending), a copy of the season's current points schema store will be made and placed in a "modification schema store". Any changes made will be done to this "modification store". Only upon review and approval will the settings in the modification store overwrite the points schema store of the season completely. After they are overwritten, all results and standings posted after every round of every division shall be reposted taking into consideration the new values.
    - The higher permission is the league admin's tier, and it is asked of the review command that carries the approval. Starting an amending session, making changes to the modification store and discarding them are a league manager's; reviewing them is not, the review and the approval being one command. Approval overwrites the season's points entire and nothing undoes it.

#### Results and standings
- The schema for results and standings is as follows:
    - League
        |
        --> Division
            |
            --> Round
                |
                --> ID = "1"
                |
                --> Type = "SPRINT"
                |
                --> Session "Sprint Qualifying"
                    |
                    --> Type
                    |
                    --> Points Configuration name
                    |
                    --> Results
                |
                --> Session "Sprint Race"
                ...
                --> Session "Feature Qualifying"
                ...
                --> Session "Feature Race"
                ...
                --> Driver Standings after round
                    |
                    --> Driver 1
                        |
                        --> Discord ID
                        |
                        --> Points
                        |
                        --> Finishes 1st place
                        ...
                        --> Finishes nth place
                        |
                        --> 1st place first obtained on Round Number
                        ...
                        --> nth place first obtained on Round Number
                    |
                    --> Driver2..n
                |
                --> Team standings after round
                    |
                    --> Team A
                        |
                        --> Role
                        |
                        --> Points
                        |
                        --> Finishes 1st place
                        ...
                        --> Finishes nth place
                        |
                        --> 1st place first obtained on Round Number
                        ...
                        --> nth place first obtained on Round Number
                    |
                    --> Team B..n
            |
            --> Round
                |
                --> ID = "2"
                |
                --> Type = "NORMAL"
                |
                --> Session "Feature Qualifying"
                ...
                --> Session "Feature Race"
                ...
                --> Driver Standings after round
                ...
                --> Team Standings after round
                ...
    
- The main design idea is that results are submitted per round, and a points configuration is applied in order to calculate the points obtained by each finishing position in each session independently.
- The usage of different points configurations in different sessions will allow things like partial points attribution (for a race that did not reach 50% of race distance, for example).
- The results for each session will be persisted indefinitely in the database, as that will be useful for further feature implementations. This is not something that may be deferred, as there will be holes in data otherwise.

### Detailed functionality specification for results
#### Assumption
- If no command is used to specify the number of points obtained by finishing in a given position, session type, and configuration, 0 points is to be assumed.

#### Adding, removing, modifying point configurations
- <NEW COMMAND> A "results config add" command will intake a string which shall be the name of the points configuration to be saved in the league points schema store. The string will serve as the ID of the configuration.
    - The name shall hold no role mention, "@everyone" or "@here", in any case, no emoji, no Discord markup and no mention of a member, as a division's name shall not. Decided 2026-09-21 (#362) and 2026-09-23 (#388).
    - Adding a points config to the league points schema store does not automatically append it to a season whose placements are yet to be confirmed.
- <NEW COMMAND> A "results config remove" command will intake a string which is the ID of the points configuration to be removed from the league points schema store. It is a league admin's: the configuration is deleted outright and nothing puts one back.
    - Removing a points config shall also detach it from any season **whose placements are yet to be first confirmed**, so that no season is left attached to a configuration that does not exist. Where a season whose placements have been confirmed holds the configuration, the command shall be refused, naming the season and saying it may be removed once that season has ended; the server's store shall never lack a configuration a running season scores by. A completed or cancelled season keeps its attachment. Decided 2026-12-04 (#782).
    - Where a season whose placements are yet to be first confirmed stands on the configuration, the command shall name that season, state that the season will be left needing another configuration before its placements can be confirmed, and shall delete nothing until the league admin confirms, and if a season whose placements are yet to be first confirmed has taken the configuration up since the command was asked, the removal asked without confirmation shall be refused when it comes up to run, to be asked again. Decided 2026-10-22. Where no such season is attached, it shall remove the configuration without asking.
    - The confirmation is a private panel that closes in place, with no buttons: its act's button reads "🗑️ Remove it anyway" beside "Keep it", and on it the panel reads "✅ Confirmed. The outcome follows."; on "Keep it" it reads "↩️ Kept. Nothing was done from this confirmation."; and where it lapses unanswered it says that nothing was done from it and to run the command again for that configuration, naming it, if it is still needed, the cancel and the lapse each recorded in the log channel. Decided 2026-12-01 (#750), 2026-12-25 (#979).
- <NEW COMMAND> A "results config session" command will intake the string that IDs the points configuration in the league points schema store to be changed, a coded enum for the "session type" (Sprint Quali, Sprint Race, Feature Quali, Feature Race), an integer signifying position, and an integer signifying the number of points gained. The position must be a positive integer and the points non-negative, on the terms of the bulk form below, and a value out of range is refused at once, the configuration unchanged. Decided 2026-10-22.
- <NEW COMMAND> A "results config fl" command will intake the string that IDs the points configuration to be changed in the league points schema store, a coded enum for the "session type" (Sprint Quali, Sprint Race, Feature Quali, Feature Race) and an integer signifying the number of points gained for having the shortest lap time in a session. The session types "Sprint Quali" and "Feature Quali" are invalid for this command. The points must be non-negative, and a negative value is refused at once.
- <NEW COMMAND> A "results config fl-plimit" command will intake the string that IDs the points configuration to be changed in the league points schema store, a coded enum for the "session type" (Sprint Quali, Sprint Race, Feature Quali, Feature Race) and an integer signifying the lowest valid position for which a driver is eligible for fastest-lap points (e.g. if this is configured to 10, then if the 11th place driver gets the fastest lap, then they get no points). The session types "Sprint Quali" and "Feature Quali" are invalid for this command. The position limit must be a positive integer, and a value below 1 is refused at once.
- For a given configuration and a given session type, a lower finishing position shall never be worth as much as or more than the position above it. Two positive values tying is a violation of this; positions worth nothing below the points-paying places are not.
    - A command that sets points shall apply the change and then report that the table is out of order, naming every position at fault. It shall not refuse the change. Filling a table in passes through states that are momentarily out of order — a position set before the one above it, a table repaired from the bottom up — and refusing them would put ordinary ways of building a table out of reach.
    - The refusal falls where a table stops being a draft: the first confirmation of a season's placements, and the approval of a mid-season amendment.
    - A command that sets a value to the one the configuration already holds, and a paste, an import or an append that would set only values already held, shall change nothing, and shall say so, where it could otherwise have been carried out: a configuration that is not found, or a fastest-lap setting for a qualifying session, is refused as ever, and no record of the change is made beyond the line saying that nothing changed. Where the table is out of order, the reply keeps naming the positions at fault. Decided 2026-09-30.
        - A position with no points set holds no value, whatever the 0 points assumed for it: setting it, to 0 included, is a change. Decided 2026-09-30.

#### Setting many positions at once
- There shall be a "results config bulk-session" command that intakes the configuration name and a session type and opens a form in which many positions are given at once, one "position, points" pair per line. Blank lines are skipped; a position must be a positive integer and its points non-negative; where a position appears more than once the last value given wins and the override is reported.
    - **A paste is all or nothing.** Decided 2026-09-28. Every line is read, and every check made, before anything is written. A line that cannot be read refuses the whole paste: nothing is applied, and every rejected line is reported back, in as many messages as the list takes. A repeated position is not a rejected line.
    - A paste is written in one step, so a fault part-way through saves none of it, and the user is told that nothing from the paste was saved, to paste it again; the queue goes on to the next change.
    - Each position a paste changes shall be recorded, from what to what, and the line in the log channel shall list every value set.
- There shall be a "results config xml-import" command that intakes the name of an existing configuration and an XML payload, given either as pasted text or as an attached file. One payload may carry several session types, each with any number of positions and a fastest-lap bonus with an optional position limit.
    - The import is applied atomically: any validation failure leaves the configuration untouched.
    - Positions not named in the payload are left as they stand, so a partial import is safe.
    - An unknown session type, negative points, a position below 1, or a fastest-lap element on a qualifying session shall be rejected. Points within one session block must not increase as position increases, and two positive values may not tie.
    - A session block carrying neither a position nor a fastest-lap element shall be skipped silently.
    - Both the success and the failure of an import shall be logged in the server's log channel. A successful import shall record each position and fastest-lap bonus it changes, from what to what, and its line shall list the values set. A refused import shall be logged with what refused it, and a fault naming the configuration the import was writing, with the user told that nothing from the import was saved, to run it again; the queue goes on to the next change.
    - Where a file that cannot be read, or points out of order, hold several mistakes, the log channel's line shall list them one to a line, none cut between two messages unless it is longer than a message by itself. A file that cannot be read is not then checked for order. Decided 2026-12-25 (#975).

#### Linking configs to seasons
- <NEW COMMAND> A "results config append" command will intake the string that IDs the points configuration to be applied to the current season. The command is only valid if there is a season whose placements are yet to be first confirmed; if there is no season, or once the season's placements have been confirmed, this command fails.
    - The command shall fail if no configuration of that name exists in the league points schema store, and shall say so. A name that was mistyped shall never be reported as attached.
    - There may be multiple points configurations attached to one season.
    - Where the configuration named is already attached to the current season, the command shall change nothing, and shall say so.
- <NEW COMMAND> A "results config detach" command will intake the string that IDs the points configuration to be removed from the current season. The command is only valid if there is a season whose placements are yet to be first confirmed; if there is no season, or once the season's placements have been confirmed, this command fails.

#### Confirming placements and points configs
- <MODIFY COMMAND> All points configurations shall be listed when the "season config-review" or the "season placements-review" command is invoked, identifying them by name. Each of the checks below shall be made by both reviews, and shall refuse both the confirmation of the configuration and the confirmation of placements.
    - Any of them that no longer exists in the league points schema store shall be named as such and reported as blocking confirmation, and the review shall not offer the placements for confirmation while one stands. The review and the confirmation shall judge this identically.
- For a given configuration and a given session type, if a higher position is configured to yield less or the same points as a lower position (e.g. 1st = 25, 2nd = 0, 3rd = 15), confirming a season's placements will fail, and the bot shall post a text message informing as to why.
    - This shall be judged on the configurations attached to the season as they stand at the moment of the first confirmation of the season's placements.
    - The "season placements-review" command shall report the same fault, naming every position at fault, and shall not offer the placements for confirmation while one stands. The review and the confirmation shall judge this identically.

#### Changing points system mid-season
- There will be a flag denoted the modified flag that is false by default.
- <NEW COMMAND> A "results amend toggle" command will enable and disable the modification of the configurations in the season points schema store. By default, this will be disabled.
    - It shall not be possible to "toggle off" if the modified flag is true.
    - It shall not be possible to "toggle on" while the season is still being set up: a season in setup takes its points from the configurations attached to it, which are changed with "results config". Decided 2026-10-22.
    - A press shall be resolved when it is asked: the command shall switch to the state opposite the one it read then, and where it finds that state already in place when it runs, it shall change nothing and shall say so.
- <NEW COMMAND> A "results amend revert" command will copy over the season's points schema store onto the modification schema store, thereby reverting all uncommitted modifications. This command is invalid if "results amend" is toggled off.
- Once "results amend revert" is run successfully, the "modified flag" is set to false.
- <NEW COMMAND> A "results amend session" command will intake the string that IDs the points configuration in the modification store to be changed, a coded enum for the "session type" (Sprint Quali, Sprint Race, Feature Quali, Feature Race), an integer signifying position, and an integer signifying the number of points gained. This command is invalid if "results amend" is toggled off, and is refused where the configuration is not one of the season's points configurations, and where the position is below 1 or the points negative.
- <NEW COMMAND> A "results amend fl" command will intake the string that IDs the points configuration to be changed in the modification schema store, a coded enum for the "session type" (Sprint Quali, Sprint Race, Feature Quali, Feature Race) and an integer signifying the number of points gained for having the shortest lap time in a session. The session types "Sprint Quali" and "Feature Quali" are invalid for this command. The configuration must be one of the season's, and negative points are refused.
- <NEW COMMAND> A "results amend fl-plimit" command will intake the string that IDs the points configuration to be changed in the modification schema store, a coded enum for the "session type" (Sprint Quali, Sprint Race, Feature Quali, Feature Race) and an integer signifying the lowest valid position for which a driver is eligible for fastest-lap points (e.g. if this is configured to 10, then if the 11th place driver gets the fastest lap, then they get no points). The session types "Sprint Quali" and "Feature Quali" are invalid for this command. The configuration must be one of the season's, and a limit below 1 is refused.
- There shall be a "results amend bulk-session" command that intakes the configuration name and a session type and opens a form taking many positions at once, on the same terms as "results config bulk-session", the configuration being one of the season's. It writes to the modification store, and is invalid if "results amend" is toggled off. It is all or nothing on the same terms, and its line in the log channel lists every value staged.
- Once one of "results amend session", "results amend fl", "results amend fl-plimit" and "results amend bulk-session" is run successfully, the modified flag is set to true.
    - A request to set what the modification store already holds, a paste of values already staged included, changes nothing and says so, on the terms "results config session" holds, and **leaves the modified flag as it stood**, so that it does not stand in the way of toggling amending mode off. Decided 2026-09-30.
- <NEW COMMAND> A "results amend review" command shall be a league admin's, and will display a diff of the modification store against the season's points: every value that differs, each position's points and each session's fastest-lap bonus and position limit, from what it is now to what it would become, the sessions named as a league reads them ("Feature Race"), alongside a button to approve ("📝 Approve the changes") and "Keep it", which leaves them staged, the question beneath saying so: "Approve these changes? **Keep it** leaves them staged, with amendment mode still on." It is seen by the member who ran it alone.
    - **The panel shall warn of the sanctions approving applies.** Decided 2026-12-04 (#722). Under the diff it shall carry, for each division with a round whose penalties are approved, the attendance module's warning of each driver the recalculation takes to or over a limit, judged at the division's latest round, and nothing where attendance is off or nobody reaches one (attendance specification, Updating attendance sheets). A panel too long for one message shall be sent as many as it needs, the buttons on the last, nothing being cut.
    - The panel shall lapse after five minutes unanswered: its buttons come down, the member who ran it is told that nothing was done from it, and the log channel records the lapse, naming who ran it, with the command to run again beneath. The staged changes and amending mode remain. Decided 2026-09-30.
    - "Keep it" is recorded in the log channel as a cancellation, naming who pressed it, with the same words beneath. Nothing changes.
    - The panel closes in place, with no buttons, whatever ends it, and says so there rather than in a message beside it: an approval reads "✅ Confirmed. The outcome follows.", "Keep it" "↩️ Kept. Nothing was done from this confirmation.", and a lapse that nothing was done from it and to run the command again if it is still needed. Decided 2026-12-01 (#750), 2026-12-25 (#979).
    - Approving shall be a change carried out on the queue: acknowledged at once, naming its first job, and the acknowledgement updated with its outcome.
    - **An approval shall be of what its panel listed.** Where the staged changes are no longer those listed, at the press or as the approval is carried out, it shall be refused and change nothing: "❌ The staged changes are no longer those this review listed. Nothing was approved. Run `/results amend review` again." Decided 2026-12-25 (#922).
    - **A change to the staging or the mode closes the open panel.** "results amend session", "fl", "fl-plimit", "bulk-session", "revert" and "toggle", where it changes something, shall close an open review panel of the season in place, with no buttons, reading "ℹ️ The staged changes or amendment mode changed after this review was drawn, so it has closed. Nothing has been approved. Run `/results amend review` again." The log channel shall record no lapse for it but one line naming both members, "↪️ `/results amend review` started by … was closed by `/results amend session` from …", with "Nothing has been approved. Run /results amend review again." beneath. A command that changes nothing leaves the panel open. Decided 2026-12-25 (#922).
    - An approval shall be made once. A press while amending mode is off, the changes already approved or the mode turned off after the panel was drawn, shall be refused and change nothing. A press while another approval of the season is waiting, being carried out or stopped on a failure shall be refused at once, naming the job it waits on: a points approval can be in hand only once at a time. Decided 2026-10-06.
    - **The review is refused while an approval is in hand.** While an approval of the season is waiting, being carried out or stopped on a failure, "results amend review" shall be refused at once and post no panel, naming the job it waits on (none where only the approval's close is left): "⏳ This points amendment is already being approved (job #N). If it has stopped, press Retry or Discard on its notice in the log channel." Decided 2026-12-25 (#922).
    - While an approval of the season is waiting, being carried out or stopped on a failure, "results amend toggle", "revert", "session", "fl", "fl-plimit" and "bulk-session" shall be refused, naming the job, and change nothing; let it finish, or press Retry or Discard on its notice, then try again. Decided 2026-10-06.
- An amendment whose staged tables are out of order shall not be approved. The rule is the one confirming a season's placements holds, in the same words: within one configuration and one session type, a lower position shall never be worth as much as or more than the position above it.
    - "results amend review" shall show the offending positions alongside the staged changes, so the fault is visible while the decision is being taken.
    - Approving such an amendment shall change nothing at all — not the season's points, not the modification store, not the amending mode — and shall say why. The staged changes remain, to be repaired.
- If approved, then the contents of the season points schema store will be overwritten by the modification store. All round results, and standings after each round result, shall be recalculated and reposted in the appropriate channels for each division. The modified flag shall be set to false, the modification store cleared and amending mode switched off in the same save as the new points, before the reposts.
    - Only a round that has results shall be reposted. A round not yet raced has nothing posted for it and shall have nothing posted for it by the recalculation, its standings included.
    - Each round shall be reposted under the state that round has reached, as the "results standings sync" and "results rounds sync" commands do. Amending the points of a season shall not move a round to a different state nor label it as though it had.
    - The attendance sheet and the sanctions the recalculation owes, in every division, shall be posted before any division's results and standings, so that the tables show the seats as the sanctions leave them.
    - The recalculation shall reach every division of the season, the raced rounds of a division since cancelled included. Decided 2026-09-26.
- An amendment shall not be approved unless everything its approval will do can be done. The season's points, the modification store, the amending mode, the rescoring, the standings and the attendance recalculation shall be saved together or not at all. The reposts shall follow as jobs on the queue, each replacement posted before the old message is deleted; a post that fails shall stop the queue and be retried, and one a league admin discards shall be named under `Incomplete` with the sync commands (Constitution XII).
    - Where a league admin discards the save, or a job it waits on, nothing shall be changed and the reply shall say to run "results amend review" again; there is no review to reopen, the panel being the admin's own.
    - When Approve is pressed, and again when the approval is carried out, before the season's points are overwritten, the bot shall establish that every division's configured results and standings channels, a division since cancelled included (decided 2026-10-06, "Refuse at the press"), exist and can be posted to, as the permissions a channel needs state, and — where the attendance module is enabled — that the same holds of its attendance channel, and of its verdicts channel where an autosack or autoreserve threshold is set, a cancelled division's included. A channel a division has not configured is not a fault.
    - Where any of it cannot be done, the approval shall be refused and shall change nothing at all: not the season's points, not the modification store, not the amending mode.
    - "results amend review" shall name the division and the channel at fault alongside the staged changes, so the fault is visible while the decision is being taken, and shall say which command repairs it.
    - Where the fault is not a channel — the bot is no longer in the league's server, cannot read its own permissions there, or the season cannot be read — the panel and the refused approval shall name that fault with its own next step and shall name no channel command. A season that cannot be read shall be refused under a heading of its own, saying once that nothing was changed. Decided 2026-11-19.
    - The approval shall be refused, and change nothing, while any division of the season has an amendment of a round's results open, whose corrections the reposts would otherwise publish before they are approved. "results amend review" shall name the round being amended and its channel alongside the staged changes. Decided 2026-09-21.
    - The attendance recalculation an approval performs shall be applied entire or not at all, the running totals of every later round included.
    - The attendance sanctions the recalculation sets off shall be carried out as after an amendment of a round: each driver's sanction a job that stops the queue until it is retried or discarded, never undoing the approval; one discarded is named in the reply and the approval's `Incomplete` line with the "attendance sync" command, as the attendance module specification describes. Decided 2026-10-06.
- An approval shall not be recorded as a success before the reposting it claims has been done.
- If rejected, nothing happens. The modification store will remain as it is, and the amending mode will remain active. The rejection is recorded.

#### Listing and viewing configs
- <NEW COMMAND> A "results config list" command shall list the points configurations a store holds. There is one mandatory input, the store to read. For each configuration it shall name the session types that carry at least one points entry, so that a configuration which has been created but never filled in is distinguishable from a complete one; such a configuration shall be reported as holding no entries rather than omitted.
- <NEW COMMAND> A "results config view" will view a points configuration. There are two mandatory inputs, the store to read and the name/ID of the points configuration, and one optional input, the session type whose points configuration is to be posted; if this optional parameter is omitted, then the configuration for all sessions pertaining to the input name/ID shall be posted.
- **Both commands take the store as a mandatory input with no default**, that store being either the league points schema store or the current season's own. A season takes its copy of each attached configuration when its placements are first confirmed, and the two stores diverge from that moment; a command that inferred the store would therefore report figures the league does not race for, so the choice is the caller's.
- Reading the league points schema store requires no season to exist. Reading the season's store when there is no season shall be refused, and the refusal shall name the league points schema store as the alternative.
- When listing points configuration for any session, if all positions beyond a certain point yield 0 points, then they shall all be listed as "xth+" to prevent repetition.

### Submitting round results
- At the scheduled time of every round, the bot will create a new channel for the division that had just had its round, in the category of the interaction channel, notifying the manager role and no other role to input the results of each session applicable to the round in the following order: Sprint Quali, Sprint Race, Feature Quali, Feature Race.
    - The channel is created as a job of the change queue when the round's start comes, and the first session is asked for in it. A round whose start falls while the queue is stopped stays not run, and can be cancelled, until the queue reaches it. Discard shall be refused on that job, as on every job without which a round could never take results: only Retry moves it. A restart reopens a submission left unopened the same way, and opens late the submission of a round whose start came while the bot was stopped, save under test mode, where `/test-mode advance` opens it (decided 2026-11-11). Decided 2026-10-13.
    - If the round type is not Sprint, then Sprint Quali and Sprint Race will be omitted.
    - Each round will be requested in order; i.e. the user will have to first input the Sprint Quali's results exclusively, then Sprint Race, etc.
- The bot shall read the inputs of the league manager to create the data entry for the results of the session. The expected format depends on the type of session, but will always require Position, Driver, and Team.
- For the driver column, a driver of the round's lineup must be tagged: one who held a committed placement in the division when the round started (core specification, "Rounds"), by either of their accounts. If the driver is not in the lineup, or if there is no driver tagged at all, then the input will fail. Decided 2026-12-25 (#947).
    - The lineup alone decides, for a first submission, a resubmission and an amendment alike; the seats held when the paste is read are not. A driver sacked, released or moved since the round started shall be accepted, under the team they held then, or under any team but the reserve team where they were a reserve then, whether or not the round's results already record them. A driver seated only after the round started shall be refused.
    - A refusal shall say the driver is judged as the round started, naming a team by its full name: "driver <@…> held no confirmed seat in this division when the round started.", or, for a driver entered under another team, "driver <@…> submitted as IND but held a seat in **Echo Racing** when the round started."
- For the team column, the team's shorthand must be typed. Decided 2026-09-22 (#381): a team is named by its shorthand and by nothing else, a role being only what its drivers are granted. A role mention in the column, like "@everyone", a mention of a member or a Discord ID typed out, shall be refused saying what it is and that a team is named by its shorthand.
    - The shorthand shall be read without regard to case, as naming the team of the division that holds it, and the result shall be recorded against that team. A team whose shorthand or role is changed shall keep every result recorded before the change (#375).
    - A team holding no role shall not be named at all, as it never has been: its drivers are outside the division's submission on the same terms. The role is read as it stands when the paste is read, and a driver of the lineup whose team holds none shall be refused as "driver <@…> held a seat in **Echo Racing** when the round started, but that team has no role, so it cannot be entered."
- The team tagged in the Team column shall never be the reserve team. A reserve stands in for a team's car and is recorded under that team; the reserve team fields no cars of its own.
- No more than two drivers shall be recorded under any one team within a single session, counting a reserve standing in for that team against its two.
- If the results input for any session within a round are not valid, then they shall be requested once more.
- **A refusal shall give every mistake that can be judged**, for a first submission, a resubmission and an amendment paste alike. Decided 2026-12-25 (#975).
    - A row that cannot be read, or a mistake of one kind, shall hide no other: every row that can be read shall be checked for a repeated driver, its driver and team, the team recorded in another session of the round and the two drivers a team. A driver listed twice counts once towards a team's two.
    - Two checks shall wait, since they would otherwise report mistakes that are not there. A missing position shall be reported only once every row can be read, an unread row's position being unknown. The finishing or qualifying order shall be judged only once every row can be read and the positions are sound, the order being read from them. A missing position names only the first one found. A wrong order names the first row out of its group and, in a race, also the first lapped driver out of lap order, one slip shifting every row after it.
    - The `FL:` line's two refusals of a driver join the list, last (see "Sprint Race and Feature Race").
    - A first submission's or resubmission's refusal too long for one message shall be divided across as many as it requires, no mistake being cut between two unless it is longer than a message by itself, and the session shall then be requested once more.
- There is a special reserved input for every session which is "CANCELLED". This allows users to not submit results for sessions that were not run due to whatever issues.
- **A submission closed by a cancellation shall take nothing more.** Decided 2026-10-08. A session's results, or `CANCELLED`, typed into the submission of a round that has been cancelled, or whose submission a cancellation has closed, shall be refused, nothing saved, and the submission shall stop collecting. A session whose save comes after the cancellation's save shall save nothing, be answered that the round has been cancelled, and be logged as any refused paste is. Decided 2026-10-23.
- **A paste typed into a submission shall be marked at once as seen, and answered on its turn on the round's lane of the change queue.** The next session is asked for, or the refusal given, when the queue reaches it; a paste typed in time counts though its turn waits, and while the lane is stopped the submission waits. A paste typed while an earlier one waits shall be turned away at once, with a note that the earlier one is still waiting and this one was not taken, and deleted, the note staying. Decided 2026-10-13.
- Inputs pertaining to round results must be logged in the log channel configured for the server, a paste turned away or refused among them. A submission's or resubmission's paste, accepted or refused, is logged up to its first 500 characters. The text of a paste sent to an amendment, or turned away because an earlier one waits, is not logged, though its refusal is. Decided 2026-12-25. The season number, division and round number shall be explicited for each raw result input logged for easy search.
- Once the results introduced to a given session are attributed, the bot shall post buttons, each containing the name of a points configuration in the season, for the user to choose one. This will be saved together with the results of a session. So for each session, there's one chosen configuration from which to get the points-per-position information. This information shall be persisted.
    - Where exactly one configuration is attached to the season, it shall be chosen without asking and the choice stated.
    - The first press shall choose. A later press of the buttons shall be refused, seen by its presser alone, naming the configuration chosen, and recorded; the message shall keep the first choice. Decided 2026-10-25.
    - A press made while an earlier press's choice is still being made shall be refused in the same way, saying the configuration is being chosen rather than that it has been. Decided 2026-10-25.
    - A choice that is refused or that fails shall leave the buttons standing, the message offering the configurations again, for a press to choose, except where the choice is refused because the session has been entered meanwhile, which closes the message instead (below). Decided 2026-10-25.
    - **Once a session is entered, every other message offering its configurations shall close in place.** Each shall say "ℹ️ This choice is closed: the Feature Race of round 3 (Pro) has been entered." and carry no buttons, whether the session was entered by another such message, by a later paste or as `CANCELLED`, in a resubmission as in a first submission. A press of one made before it has closed shall be refused, seen by its presser alone, as "ℹ️ The Feature Race of round 3 (Pro) has already been entered. Nothing was changed.", and recorded; it shall save nothing. A press caught by the entry of its session while its choice waited on the queue shall close its message the same way, not offer the buttons again. A message the channel or Discord no longer holds shall be taken as closed. Closing one shall be a job of the round's lane, and one Discord refuses shall stop the lane. Decided 2026-12-01 (#750).
    - A press of an amendment's buttons made once its period has passed shall be refused, seen by its presser alone, and recorded, the message left as it stands. Decided 2026-10-25.
- A driver shall be recorded under one team across every session of a round; see "One driver, one team, for the whole of a round" below.
- The channel shall be private to the server's admin role, and shall be deleted once the round is settled.
- <MODIFIED COMMAND> There is a "round cancel" command initially implemented in the scope of the weather module. Its functionality shall be enhanced to also cancel the request for round results specified by the first bullet point. It shall fail once results have been entered for the round, and once its results submission has accepted any session's results or a session entered as not held, as the core specification sets out. A cancellation that meets an open submission which has accepted nothing closes the submission and deletes its channel. A round whose request for results has already been triggered, with no submission open, may still be cancelled: once a round's scheduled moment is reached, a league may find fewer of its drivers attending than it needs for the round to take place, and call it off. Decided 2026-10-08.
- Where a round, a division or a season is cancelled, the bot shall post to the division's results channel a note that no results shall be posted for that round, or no further results for that division or season. The note shall be posted silently, mentioning nobody and notifying nobody, and only while the module is enabled. Decided 2026-09-19 (#175).
    - For a round called off, the note is posted at the round's own moment, in place of opening its submission, in the results channel, and a second note in the division's standings channel says that the standings do not change for it, also silent; where the round's moment has passed when it is called off, both are posted at once. Neither is posted once the division is cancelled, the season completed or the module switched off, and a round ended cancelled for every session being not held is given both at its ending. A note due while the bot was down is posted at once, and under test mode left to `/test-mode advance`. A note posted at the round's moment that finds no channel set, or that a league admin discarded, is named in the log channel alone, there being no reply to carry it, and for a channel not set with the command that sets it; one posted at once with the cancellation is named in the command's reply and the log channel. Neither can be discarded into reopening a submission, the round taking none. Decided 2026-12-04 (#757).
- Where a round, a division or a season is cancelled, and where a round ends cancelled for every session being not held, the bot shall also post again the standings of the latest round raced of each division told, where that round's standings were posted, so that the standings read as the season stands, a round called off shown cancelled in the picture, whether the posting is a picture or text: the standings channel's switch decides which, never whether. It is posted anew and the earlier messages deleted once it stands, in the manner of any repost, and under "only the latest" it is the one standings post the channel holds. It is made at once with the cancellation, after the division's results note where that is posted at once, and never waiting for a note that waits for the round's moment, and only while the module is enabled; a division whose latest raced round's standings were not posted has nothing to repost, its earlier post standing. Where no round of the division is raced, the bot shall post again its opening classification instead, where one stands, listing the drivers seated when it is posted, with every round recorded as cancelled shown cancelled, and shall delete the earlier messages once it stands (decided 2026-12-25, #930). A repost that fails to land stops the queue until it is retried, the retry posting the text. A repost a league admin discards shall be named in the reply and the log channel, with what puts it right: `/results standings sync` while the season is being raced, re-running the round's amendment while it is pending completion, and, under a season's cancellation, that the earlier post stands, no command posting a cancelled season's standings again; a discarded repost of the opening classification says that the earlier post stands, whatever the season's stage, and names no command, none posting it again; the deletion of an earlier post a league admin discards is named, the message left for deletion by hand. A part of a repost left standing once a league admin discards it shall be named too, with its channel and messages, to be deleted by hand. Decided 2026-12-08 (#814).

#### The format of an amendment
- A re-insertion through "results rounds amend" shall take the same format as a first submission, without further columns. Decided 2026-09-20 (#345), withdrawing the two sanction columns that carried the post-race and appeal penalties.
    - An amendment replays the round's report and appeal stages, where each sanction is kept, changed or removed with its justification and its author intact. A sanction shall not be re-entered as a column of the classification.
    - A paste carrying the withdrawn columns shall be refused, and the refusal shall say that sanctions are now reviewed rather than pasted.

#### Sprint Quali and Feature 
- The expected format for qualifying results is "Position, Driver, Team, Tyre, Best Lap, Gap", with each line representing a different player's result.
    - An example input would be:
        1, @Just Some Guy, HTL, Soft, 1:11.606, N/A
        2, @Yet Another Guy, IND, Soft, 1:11.645, +0.039
        3, @Making Up Stuff, JLT, Soft, 1:11.808, +0.202
        4, @Running Out Of Ideas, IND, Soft, 1:11.839, +0.233
        5, @Last One, ECH, Medium, 1:11.962, +0.356
        6, @REALLY The Last One, KLO, N/A, N/A, N/A
- Qualifying results are considered valid if the expected format is met for all of the lines, and if they meet ALL of the following criteria:
    - The positions denoted are in descending order (1st to last) and continuous (no gaps);
    - The entries are ordered by outcome: those that set a valid lap first, then DNF, then DNS, then DSQ;
    - All drivers held a seat of the round's division when the round started;
    - The shorthand in the Team column of every line does indeed name one of the teams;
    - For every entry, the driver in the Driver column held a seat of the team identified in the Team column when the round started OR held one of the reserve team;
    - For every entry, the Tyre column either records no compound at all — being empty or "N/A" — OR names one of the five compounds a session may be run on;
        - The five are "Soft", "Medium", "Hard", "Intermediate" and "Wet", and there is no sixth. They are a closed set the bot itself defines and no league chooses.
        - Each is accepted under any of its spellings, matched without regard to case, spacing or punctuation: "Soft", "Softs" or "S"; "Medium", "Mediums" or "M"; "Hard", "Hards" or "H"; "Intermediate", "Intermediates", "Inter", "Inters" or "I"; "Wet", "Wets", "ExWets" or "W".
        - The compound recorded shall be the canonical name of the five, whichever spelling was submitted.
        - A compound outside the set shall be rejected, naming the five, rather than recorded.
        - An entry recording no compound is not an error. A tyre is a value the submission of a session need not carry.
    - For every entry, the Best Lap column either contains the strings "DNS", "DNF" or "DSQ" OR follows one of the following formats:
        - "seconds.milisseconds";
        - "minutes:seconds.milisseconds";
        - "hours:minutes:seconds.milisseconds".
    - For all entries aside the one in 1st position, the Gap column for the positions either contains the strings "N/A" OR follows one of the following formats:
        - "seconds.milisseconds";
        - "minutes:seconds.milisseconds";
        - "hours:minutes:seconds.milisseconds";
        - "+seconds.milisseconds";
        - "+minutes:seconds.milisseconds";
        - "+hours:minutes:seconds.milisseconds".
- For the 1st position, the Gap column's input is ignored entirely.
- For any given entry, if the Best Lap column contains "DNF" but the Gap column contains a valid value, the Best Lap for that entry shall be calculated by adding the Gap to the Best Lap of the 1st position driver.

#### Sprint Race and Feature Race
- The expected format for Race results is "Position, Driver, Team, Total Time, Fastest Lap, Time Penalties", with each line representing a different player's result.
    - An example input would be:
        1, @Just Some Guy, HTL, 46:23.569, 1:14.523, 0.000
        2, @Yet Another Guy, IND, +5.321, 1:14.232, 3.000
        3, @Making Up Stuff, JLT, +1:09.321, 1:14.332, 13.000
        4, @Running Out Of Ideas, IND, +1 Lap, 1:14.300, 0.000
        5, @Last One, ECH, DNF, 1:15.098, 10.000
        6, @REALLY The Last One, KLO, DSQ, N/A, 0.000
- Race results are considered valid if the expected format is met for all of the line, and if they meet ALL of the following criteria:
    - The positions denoted are in descending order (1st to last) and continuous (no gaps);
    - The entries are ordered by outcome: finishers on the lead lap first, then lapped drivers, then DNF, then DNS, then DSQ;
    - Among the lapped drivers, the number of laps behind does not decrease as the position increases;
    - All drivers held a seat of the round's division when the round started;
    - The shorthand in the Team column of every line does indeed name one of the teams;
    - For every entry, the driver in the Driver column held a seat of the team identified in the Team column when the round started OR held one of the reserve team;
    - For the entry in 1st position, the total race time follows one of the following formats:
        - "seconds.milisseconds";
        - "minutes:seconds.milisseconds";
        - "hours:minutes:seconds.milisseconds".
    - For all entries aside the one in 1st position, the total race time for the positions either contains the strings "DNS", "DNF" or "DSQ" OR follows one of the following formats:
        - "seconds.milisseconds";
        - "minutes:seconds.milisseconds";
        - "hours:minutes:seconds.milisseconds";
        - "+seconds.milisseconds";
        - "+minutes:seconds.milisseconds";
        - "+hours:minutes:seconds.milisseconds";
        - "x laps" (also Laps);
        - "+x laps" (also Laps).
    - The Time Penalties column follows the "seconds.milisseconds", "minutes:seconds.milisseconds" or "hours:minutes:seconds.milisseconds" format.
- Every time in either submission format shall be written with a dot and exactly three digits of milliseconds after it, and seconds and minutes written after a colon shall be two digits under sixty. It is the one form every time the bot reads is written in, a driver's signup lap times included. Decided 2026-09-21 (#362).
- This is not a hard requirement, but it is presumed that the Time Penalties input have already been added to the Total Time, so no further calculations are required.
- In preparation of further functionality, the data tables on which race results are saved shall possess two extra columns for Post-Stewarding Total Time and Post-Race Time Penalties.
- It is always presumed that the Total Time column already includes the time noted in the Race Time Penalties
- If the Total Time column specifies "DNS", "DNF" or "DSQ", then these drivers shall not be eligible to receive points
- If the Total Time column specifies "DNS", "DNF" or "DSQ", the Fastest Lap column shall be `N/A` or a time in the formats above, and a paste with any other value on such a row is refused, naming the row and the cell.
- In all other cases, drivers are eligible for scoring.
- The fastest-lap bonus is normally awarded to the driver whose Fastest Lap time is the lowest across all valid entries in the submitted block. In the rare case where two or more drivers share the exact same fastest-lap time, an optional **FL override line** may be given as the first or the last line of the submission block, in the format `FL: <@user_id>`, to explicitly designate the fastest-lap holder. A race block with an `FL:` line at both ends is rejected, saying only one may be given, and in an amendment that ends the amendment as any rejected block does. The override bypasses time-based comparison entirely and does not change or replace any of the per-driver Fastest Lap fields. If the override names a driver not present in the submitted results, or one with no recorded Fastest Lap time (`N/A`, or no time on a DNF, DNS or DSQ row), the submission is rejected, and so is a resubmission or an amendment paste, which ends the amendment. If no override is provided and a tie occurs, the driver whose row appears first in the submission (i.e. with the lower finishing position) receives the bonus implicitly. The FL override is race-only: a qualifying submission, resubmission or amendment paste carrying an `FL:` line, at either end or both, is rejected, saying the line is only for race sessions (never the race-only "only one may be given"), with any errors in its rows listed after that reason, and in an amendment that ends the amendment as any rejected block does. Decided 2026-12-04 (#758).
    - Where the paste has other mistakes too, an override naming a driver who is not in the results, or has no recorded Fastest Lap, shall be listed last among them, the driver named by mention as the rest are. That a driver is not in the results shall be said only once every row can be read, an unread row being perhaps theirs. A driver listed twice has no recorded Fastest Lap only where neither row has one. A race paste holding only one `FL:` line is refused for having no result lines alone. Decided 2026-12-25 (#975).

#### One driver, one team, for the whole of a round
- A driver shall be recorded under one team across every session of a round. A submission recording a driver under a team different from the one another active session of that round already records for them shall be rejected, naming the driver, the team already recorded by its name, and the session recording it, named as the round names its sessions. Decided 2026-12-09 (#720).
- The criteria above tie a driver to the team they held when the round started, but are applied to one session at a time, and a driver of the reserve team is tied to no team at all, being free to stand in for any. Neither closes this case, and a reserve standing in for two different teams within one round would otherwise be recorded.
- The constructor standings graphic places each driver who drove a team's cars in a round upon one of those cars, and cannot place one driver upon the cars of two teams. That is guaranteed here, at the moment the input is given and where it can be named and corrected, rather than discovered when a graphic is drawn.

### After submission of results
- Once the results for all sessions in a round are submitted and validated, the results shall be output into the configured results channel for the division in a prettier table-like format. The results to be output are as follows:
    - Qualifying sessions: Position, Discord display name, Team, Tyre, Best Lap, Gap, Points Gained
    - Race sessions: Position, Discord display name, Team, Total Time, Fastest Lap, Time Penalties, Points Gained (if any)
- Every posting of results or standings shall name a team by its name, never by a mention of its role.
- The points conferred to each driver will be determined by the points configuration applied to each session: points are attributed by finishing position and, depending on the settings of the configuration (points for fastest lap and placement limit for fastest lap points), for the lowest lap time as well.
- A driver who did not start, or was disqualified, receives neither position points nor the fastest-lap bonus. A driver who did not finish receives no position points but remains eligible for the bonus.
- The fastest-lap bonus shall go to the holder of the session's fastest lap or to nobody. Where that driver is not eligible for it — they did not start, were disqualified, or finished below the configuration's fastest-lap position limit — no driver shall receive the bonus for that session, and it shall not pass to the next fastest lap. Decided 2026-11-23.
- The posted results of a race session, as a table and as a graphic, shall name who set the fastest lap, whether or not it scored the bonus, so that a lap set outside the points, in a sprint that confers no bonus, or by a retirement is still shown; the points column alone shows whether the bonus was earned. The holder is the driver with the lowest Fastest Lap time or, where a `FL:` line names one, that driver. A driver who did not finish counts. A driver who did not start or was disqualified, and has a lap time, is passed over, the next fastest lap being named in their place, and so is a `FL:` line that names such a driver. Where two drivers share the lap and no `FL:` line settles it, the driver who scored the bonus is named, otherwise the one classified higher. This does not pass the bonus on: scoring is as the paragraph above has it, and the standings graphics mark a fastest lap only where the bonus was awarded. Decided 2026-11-30.

#### The three states of a round's results
- Every results and standings posting shall carry a label naming the state the round has reached, and each new state shall replace the posting of the one before it rather than adding to it.
    - **Provisional Results** — every session submitted, no sanction applied.
    - **Post-Race Penalty Results** — stage one of the review committed.
    - **Final Results** — stage two of the review committed. The round is settled.
- A round re-submitted through the resubmit button shall be published as provisional again, as Provisional Results like any other.
- Where a session was cancelled, the results channel shall carry a note to that effect in place of a table, in the session's place among the tables. It is posted with the round's Provisional Results, once every session is submitted, and recorded as that session's results message, so that it is removed and posted again whenever the round's results are posted again. Decided 2026-10-13. A resubmission carries the message of each table it replaces onto the table that replaces it, so that the amended table or note comes up and the earlier one comes down after it.

#### Corrections to the rendering of the table
- A time penalty shall be rendered in seconds, signed, and to the precision with which it was recorded: a penalty of a whole number of seconds carries no decimal part, and one carrying a fraction of a second is rendered to three decimal places. Five seconds is "+5s" and five and a half "+5.500s". A penalty is never rounded to a whole second for display, and never rounded away from zero.
    - This is the rendering the image module re-presents. The graphic derives nothing of its own, so the table and the graphic shall render a penalty by one and the same code and cannot differ.
    - Corrected 2026-08-13. The table formerly rendered every penalty column by an integer division of its milliseconds, showing five and a half seconds as "+5s", a fraction below one as "+0s", and a credit of five and a half seconds applied on appeal as "-6s".
- The best lap column of a qualifying table shall be emptied for an entry that was classified and set no time.
    - An entry that did not finish, did not start or was disqualified carries its outcome in that column instead, whatever lap may have been recorded for it: the outcome displaces the lap rather than standing in for a missing one.
    - Corrected 2026-08-13. The column formerly fell back to the outcome wherever no lap was held, so a classified entry with no lap printed the word "CLASSIFIED" where a lap time belongs, while a disqualified entry holding a lap printed the lap.

### Revising results
#### Penalties and appeals are settled in the submission channel
Penalties are not applied by a command. Once every session of a round has been submitted or cancelled, the submission channel remains open and carries the round through two review stages before it closes. Each stage is worked from buttons, and the results are published under three headings in turn: provisional, post-race penalty, and final. These are the labels the league reads on the posted results; the round's own lifecycle states, which the two reviews move it through, are set out in the [core specification](core_specification.md).

- Any message posted in the submission channel while it is in a review stage shall be deleted, with a reply saying why, each a job of the round's lane. While that lane is stopped the message stands. A resubmission in progress is exempt.
- Every button in both stages shall be usable by holders of the server's manager role.
- A round in which every session was cancelled shall skip both stages: each session's note is posted in the results channel and recorded, the channel closes and no standings are computed for that round. **The round ends cancelled** (decided 2026-10-23, "Fold in: round cancelled"), as a job of the queue that shall not be discarded, as the core specification sets out, and is announced as a round called off is; the channel closes after. Where it is a resubmission that enters every session as cancelled, the round's standings from its earlier submission are withdrawn and the messages that posted them deleted, its earlier results tables give way to the session notes, and the standings of the later rounds are worked out again without it and posted again, each as a job of its own named for deletion or repost by hand where one was discarded.
- **Opening a round's review shall be a change carried out on the queue, as the core specification's "How a change is carried out" has it.** Decided 2026-10-05.
    - It shall be asked for when the last session is submitted or entered as cancelled, when a resubmission replaces the round's results, and when a resubmission is cancelled, lapses or fails.
    - A paste answers no command, so the submission channel shall be told after the last paste that the provisional results and standings are being posted, the penalty review following, with the number of its job, and, where the queue is stopped, that they are posted once the stopped job is cleared. The submission, the staging and the resubmission run on the round's lane, an amendment on its own, and the opening is the league's: the stage-one prompt follows on the round's lane.
    - The round's results and standings shall be posted first, as Provisional Results, a resubmission included, and the stage-one prompt after them. A post that fails stops the queue and is tried again like any job, and the prompt waits behind it.
    - A post discarded shall leave the round's results unposted and be named, with the commands that post them; the prompt shall still be posted.
    - Where the save that opens the review, or the post of the stage-one prompt, is discarded, the bot shall ask at once for the review to open again, so that a fresh prompt replaces the dead one. The jobs that ask for it again, and those that close a review's opening, the penalty and appeals approvals and the appeals review's opening, and the job that marks a resubmission, shall not be discarded: Discard on them shall be refused, as the core specification sets out, since the round would otherwise be left in its review with no prompt, never final, until the bot restarts. Decided 2026-10-23. Where every table of the round's results and standings went out, none shall be posted again; where a table's post was discarded as well, every table shall be posted afresh, replacing any that went out. Where the save was discarded, nothing was changed, and the reply shall say so and that the review is being opened again. Decided 2026-10-05, "Discard reopens the review".
    - Where a table's post or the stage-one prompt's is discarded, the opening shall be recorded in the log channel as `Incomplete` rather than `Success`, naming each table not posted, with the commands that post it, and the prompt as not posted and being posted again. Where the prompt's post was discarded as well as a table's, the review opened again posts every table itself, so the tables not posted shall be named as posted again with the review, and the commands shall not be named. Decided 2026-10-06.
    - A request to open the review that the round no longer needs (it is cancelled or final, its channel is closed, or the stage has moved on) shall be dropped; one that finds the channel missing or unusable shall stop the queue, and the manager shall set the channel and press Retry.

**Stage one — post-race penalties.** The prompt shall carry:
- **Add Penalty** — opens its form at once, and the form holds the session, the driver, the sanction, a description and a justification. The session is chosen from a list of the round's sessions, under the names the review uses ("Qualifying" and "Race", and on a sprint round "Sprint Qualifying", "Sprint Race", "Feature Qualifying" and "Feature Race"). The driver is chosen from a list of the drivers in the round's results, from any session, each listed once under their current account, by name and in name order (case ignored, two of one name by user ID); a test driver is listed by its test name. Where the round has more than 25 drivers, which a list cannot hold, the driver is typed instead, as the account name, a test driver's test name or a mention (of any account the driver has held), a bare user ID, a name that matches nobody, or more than one driver, is refused with a plain message, the last asking for a mention instead. Decided 2026-12-15 (#593). Both texts are mandatory and both are published in the verdict. Everything is checked on submit: a driver absent from the chosen session's results is refused, naming the session. A form closed without being submitted leaves no trace. Every session the review names is named as the round names it, in the staged lines, the approval question, the replies, the refusals and the log lines of a staging and of an approval. Decided 2026-11-24/25 (#720), and 2026-12-08.
    - A description or justification holding a role mention, "@everyone" or "@here", in any case, shall be refused, saying which text holds it. A mention of a driver shall stand. Decided 2026-09-21 (#204).
    - A description or justification holding an emoji, whether one of the server's own or a standard one, shall be refused likewise, saying which text holds it and naming the emoji. A symbol that is text by default, such as a tick, a star or an arrow, is no emoji. Decided 2026-09-21 (#204).
    - A description or justification holding Discord markup shall be refused likewise, saying which text holds it and quoting the markup found: formatting (bold, italics, underline, strikethrough, code, spoilers), a heading, quote or subtext line, a masked link, and a mention of a channel, a time or a command. A list and a bare link are no markup. Decided 2026-09-21 (#204).
    - A verdict shall notify nobody but the people it mentions, whatever its texts hold. A role mention posted in one shall notify none of the role's holders, and "@everyone" or "@here" nobody.
    - The sanction shall be either "DSQ" or a whole number of seconds, positive or negative. Fractions of a second shall be rejected.
    - A sanction of no seconds shall be rejected, the refusal pointing to no further action. Decided 2026-09-24 (#138).
    - A driver may instead be given **no further action**: a finding that the incident was investigated and no penalty follows. It shall alter no classification, and its verdict shall name the driver and the incident and say that no penalty follows, never reading as a sanction. Decided 2026-09-24 (#138).
        - No further action shall be given by entering "NFA", in any case, in place of the sanction. Decided 2026-09-24.
        - Its verdict shall carry "No further action" where a sanction's verdict carries the sanction, in the textual announcement and on the graphic alike. Decided 2026-09-24.
    - "DSQ" invalidates the entry, which is ranked last in that session.
    - A number of seconds is added to the driver's total race time.
    - For "Sprint Qualifying" and "Feature Qualifying", only "DSQ" and no further action are accepted.
    - A negative sanction shall be rejected where its magnitude exceeds the time penalties the driver already carries in that session, counting anything staged in the same review, or where it would produce a negative total race time.
    - A driver not present in the chosen session's results shall be rejected.
- **No Penalties / Confirm** — proceeds with no penalty applied. Where penalties are staged, it shall first ask for confirmation that they are to be discarded. The staged attendance pardons shall be kept. The confirmation is a private panel that closes in place, with no buttons: its act's button reads "🗑️ Clear and proceed with no penalties" beside "Keep it", the question ending by saying so; the button closes the panel reading "✅ Confirmed. The outcome follows.", "Keep it" "↩️ Kept. Nothing was done from this confirmation.", a refusal because the review has moved on the refusal's words, and a lapse that nothing was done from it and that "No Penalties / Confirm" is to be pressed again if it is still needed, the cancel and the lapse each recorded in the log channel. Decided 2026-12-01 (#750), 2026-12-25 (#979).
- **Approve** — proceeds with what is staged. It shall be unavailable while no penalty is staged, whatever attendance pardons are.
- **Resubmit Initial Results** — discards the staged penalties and attendance pardons, takes down the prompt and any approval message, and restarts collection in the same channel from the first session.
    - The resubmission shall supersede the round's submitted results rather than delete them. The submitted results shall stand, published and counted, until every session has been submitted again, and shall then be replaced all at once, each amended table taking the place of the one it amends and the earlier posted table coming down once the new one stands. Decided 2026-09-17 (issue #210) and 2026-10-23, "Fix it for all".
    - Team agreement across the sessions of the round shall be checked against the sessions of the resubmission, not the results being replaced.
    - Its pastes shall be judged by the round's lineup, as the first submission's were.
    - The resubmission shall carry a button labelled "Cancel", usable by league managers. Pressing it shall end the resubmission, keep the submitted results, and post the stage-one prompt again. The staged penalties and pardons it discarded shall not be restored. Decided 2026-09-17.
    - Cancel shall end the resubmission at any step, including while the points configuration of a session is being chosen. Decided 2026-09-30.
    - **However a resubmission ends, every message still offering its points configurations shall close in place**, saying "ℹ️ This choice is closed: the resubmission ended." and carrying no buttons, whether it ends by Cancel or by a restart. A press on one that still stands shall be refused and shall not enter its session in a later resubmission. Decided 2026-12-01 (#750).
    - The press shall be recorded as one entry in the log channel, naming the member who pressed and every staged penalty and pardon discarded. Cancelling shall be recorded as a cancellation naming who cancelled, saying the earlier results stand and that the button is pressed again to start over.
    - A cancelled resubmission shall post "Resubmission cancelled. The earlier results stand." in the channel, and record the cancellation in the log channel, only once the stage-one prompt is back. Decided 2026-10-05.
    - A resubmission that fails before its results are saved shall end as a cancelled one does, and say so in the channel.
    - A resubmission that fails before any session is pasted (the round is gone, or the division's data cannot be read) shall be recorded as the button's failure, naming who pressed it and saying the earlier results stand.
    - A restart during a resubmission shall keep the submitted results and restore stage one, saying in the channel that the sessions entered so far were lost, and recording in the log channel a lapse naming who started the resubmission. Decided 2026-09-30.
        - Where the submission channel is gone, the resubmission shall still be ended and its lapse recorded, and nothing posted in the channel. Decided 2026-09-30.
    - The resubmission shall be refused where the submission channel no longer exists, and nothing shall be discarded.
- **Attendance Pardon** — stages an attendance pardon, per the attendance module specification.
- One **Remove** button per staged penalty, and one per staged attendance pardon.

**Approve** on the prompt shall commit stage one at once. **No Penalties / Confirm** shall instead post an approval message carrying **Make Changes**, which returns to staging with the list intact, and **Approve**, which commits. Committing shall apply every penalty, recompute positions, times and points for the sessions affected, republish the round's results and standings under the post-race penalty state, recompute the standings of every later round, and post one verdict per decision to the division's verdicts channel.

- **A control of stage one shall act only while stage one is the round's current stage.** Decided 2026-09-23 (#402). Once stage one is committed, while a resubmission is collecting, or once a newer prompt has replaced the one pressed, a button or form of the stage shall be refused, saying why, and shall change nothing.
- **After a restart, every button of the prompt, the approval message, the appeals prompt or the appeals approval message it left behind shall be refused privately as "⛔ This is no longer in use. Nothing was changed.", and recorded,** the message left as it stands until the new prompt replaces it. Decided 2026-12-01 (#750).
- Committing stage one shall take down its prompt and its approval message, once the republished results and standings are posted.
- **Committing stage one shall be a change carried out on the queue.** Decided 2026-10-05.
    - A second commit pressed while the first is in hand, whether waiting, being applied or stopped on a failure, shall be refused, as shall every other control of the stage.
    - The manager shall be told at once, seen by them alone, that the approval is under way, with the number of its job; and the reply shall be updated once it is done: "Round 3's reports are approved (Division 1): 2 penalties applied. Its appeals review is posted below." Where only pardons were staged the reply shall name the pardons granted, and where nothing was staged it shall say so. Where a job was discarded the reply shall say what was not done.
    - What the commit writes shall be saved together: the penalties, the recalculated points, the round's attendance, the standings of this round and every later one, and the round's new state. A failure of any of them, points that cannot be recalculated included, shall change nothing and leave the review open, and shall stop the queue; the round shall never be published as approved with its old points. Once a league admin discards that job, the reply shall say that nothing was changed and to press Approve again, and the review shall be asked for again at once, a fresh prompt replacing the dead one.
    - A commit queued before a newer prompt replaced the one pressed, or while the division is being amended, shall be refused when it comes to run.
    - The verdicts shall be announced beneath one heading, then the attendance sheet and the sanctions with the lineups they change, then the results and standings, each posted before the message it replaces is deleted, so that the tables show the seats as the sanctions leave them, and last the appeals prompt. A verdict or a post Discord refuses stops the queue and is tried again, save the appeals prompt, which shall stop the round's lane alone, as set out under stage two.
    - A restart while the commit is in hand shall finish it, every verdict announced once; nothing shall warn that the penalties may already have been applied.
- **Every press of stage one that changes the review shall be recorded in the log channel**, naming the member who pressed, the round and what was staged, removed or cleared: each penalty and pardon staged, each Remove, each clearing, **No Penalties / Confirm** once its approval message is posted, **Make Changes**, and **Approve**. **No Penalties / Confirm** where the submission channel can no longer be reached shall be refused: it tells the member the approval message could not be posted and records that it could not, and starts nothing. A post Discord refuses in a channel that exists stops the round's lane instead, and so does a deletion it refuses of the approval message when it is withdrawn, which is never passed over (decided 2026-11-11, #284). Decided 2026-09-30; 2026-10-20.
- A penalty, a pardon or a correction staged, removed or cleared, and the redraw of the review that shows it, shall be jobs of the round's lane. A staging made while the lane is stopped is kept and shown when it clears, a restart losing staged items as it always has and deleting, with the old prompt, the approval message that confirmed them, and a redraw Discord refuses stops the lane. **Approve** is refused while a staging is still to be shown, and an approval whose message was replaced meanwhile is refused too. An attendance sheet or a lineup whose channel is not set stops the queue, naming the command that sets it. Decided 2026-10-13.
- The approval message shall be withdrawn when anything staged changes or **Make Changes** is pressed, and a second one shall replace the first: the new one is posted first and the old one deleted by a step after it, so that a post Discord refuses leaves the old one standing, and a deletion it refuses stops the round's lane with both standing. This holds for stage two's approval message as for stage one's (#783). Its buttons shall act only on the approval message last posted.
- The approval message shall list the attendance pardons staged, which its **Approve** grants, and shall not say that nothing is staged while any is. Their justifications stay in the log channel (#403).
- **The prompt and the approval message shall warn of the sanctions approving applies.** Decided 2026-11-25 and 2026-12-04 (#722). On a first pass, each carries, after the pardons, the attendance module's warning of each driver the approval takes to or over a limit, the staged pardons counted, so the manager can pardon first; it is redrawn as a pardon is staged or removed, and says that no sanction applies where the round is the division's last. Nothing is added where attendance is off or nobody reaches a limit. An amendment's report stage, which sanctions nobody, carries none.
- **A prompt, an approval message or an appeals prompt too long for one message shall be sent as many as it needs, and nothing cut.** Decided 2026-12-04 (#722). Its buttons stand on the last message, and every message of it is kept, redrawn, replaced, taken down and, after a restart, refused and replaced together, as the one message was.

**Stage two — appeals.** Committing stage one shall post a second prompt to the same channel, carrying **Add Correction**, **No Changes / Confirm**, **Approve** and one **Remove** per staged correction. A correction takes and validates the same values as a penalty, no further action included, and is the surface for overturning one. On an amendment, whose approval of this stage applies its sanctions, the prompt carries the attendance module's warning of them after the staged corrections, as the first pass's prompt does, and its approval message carries the same warning where somebody reaches a limit (#783).

**Every press of stage two shall be recorded likewise** (**Add Correction**, each **Remove**, each clearing, **No Changes / Confirm** once its approval message is posted, **Make Changes** and the approvals), as shall every refusal, **No Changes / Confirm** where the submission channel can no longer be reached included. Decided 2026-09-30; 2026-12-15 (#783).

- **A control of stage two shall act only while the round is awaiting its appeal verdicts.** A second approval pressed while the first is in hand, whether waiting, being applied or stopped on a failure, shall be refused, and corrections shall be applied once, even where the appeals review is asked for again after a restart. Once the approval is under way or done, **Add Correction**, **Remove** and the approval controls shall be refused, saying why, and shall stage nothing. Decided 2026-09-30, and 2026-10-05.
- **The clearing of the staged corrections is a staging, followed by the approval message.** Where corrections are staged, **No Changes / Confirm** shall first ask for confirmation that they are to be discarded, in a private panel that closes in place, with no buttons, as the penalty review's does: **🗑️ Clear and proceed with no corrections** reads "✅ Confirmed. The outcome follows.", **Keep it** reads "↩️ Kept. Nothing was done from this confirmation." (and is recorded, as the penalty review's cancel is), a refusal because the review has moved on says why, and a lapse says that nothing was done from it and that "No Changes / Confirm" is to be pressed again if it is still needed. **Add Correction** opens the same form as **Add Penalty** at once, and the approval's log lines name each session as the round names it. Decided 2026-12-08 (#720).
    - **Clearing the list shall be a staging of its own, as the penalty review's is, and the approval message shall follow it.** Once the member confirms, the list is cleared as a job of the round's lane and the approval message is then posted, as a change asked just after it and carried out after it. Where the submission channel cannot be reached the press is refused before anything is cleared, the member told the approval message could not be posted, and the corrections stay staged. Approving, which commits, is then the approval message's **Approve**. This withdraws the rule of 2026-12-01 (#750) that the clearing and the appeals approval are asked and saved together. Decided 2026-12-15 (#783).
- Where the appeals prompt of stage two cannot be posted after stage one is committed, the round's lane shall stop at the post, the prompt being the submission channel's own, and the bot shall try again like any job. Where a league admin discards the post, the manager's reply to the approval, while it can still be updated, shall say that the reports are approved and the appeals review could not be posted, the log channel alone saying so after that; the approval's entry in the log channel shall be marked incomplete, and the appeals review shall be asked for again at once, so that it is posted as a change of its own and not left until the bot restarts. Decided 2026-10-05, replacing the rule of 2026-09-30; 2026-10-20.

**Approve** on the prompt shall commit stage two at once. **No Changes / Confirm** shall instead post an approval message in the submission channel carrying **Make Changes**, which returns to the appeals review with the list intact, and **Approve**, which commits, as stage one's does; the round stays in review and nothing is reposted until then. With nothing staged the message reads "✅ **No corrections staged.** Approve to finalise the round with no correction applied.", and on an amendment "✅ **No corrections staged.** Approve commits the amendment with no correction applied.". With corrections staged, it lists them, and its Approve commits them, as stage one's does; on an amendment it then says its Approve commits the amendment. Committing stage two shall apply any staged corrections, republish the round's results and standings under the final state, post a verdict for each correction, recompute the standings of every later round, mark the round final, and delete the submission channel. Decided 2026-12-15 (#783).

- **Approving stage two shall be a change carried out on the queue.** Decided 2026-10-05.
    - The manager shall be told at once that the approval is under way, with its job number, and the reply updated once it is done: "Round 3's appeals are approved (Division 1): 1 correction applied. The round is final." A discarded job shall be named in it. The approval deletes the submission channel the manager pressed it in, and the reply with it: the outcome shall then be told in the interaction channel in its place, as one line naming the round, the division and the manager who approved, mentioning nobody, followed by anything not done and the notices of the images, as the reply would have carried them; a reply is never updated in a channel the approval has deleted, nor an error recorded for it, whether the change ends or stops. Decided 2026-11-30 (#705).
    - The corrections, the recalculated points, the standings from the round on, the round's final state, its division's status and the closing of its submission channel's record shall be saved together, before any post. A stop afterwards leaves a final round with no review to restore, and finishes on restart: the verdicts announced, the posts made and the channel deleted.
    - Where the division is done, the season's wind-down shall be asked for as a change of its own.
    - A round left final with its submission channel still open, as an older run could leave it, shall have the channel closed when the bot starts, and not be reviewed again.
    - Where the save is discarded, the appeals review shall be asked for again at once, as stage one's is.

#### Amending a submitted session
- <NEW COMMAND> A "results rounds amend" command shall be a league admin's, amending a round already final overwriting the classification the league raced with nothing to put it back. It shall intake a division name and round number mandatorily, and optionally, a session name as well, which the command suggests from the round's own sessions under the round's own names ("Qualifying" and "Race" on a normal round, the sprint's four on a sprint round) and which it refuses, saying so plainly, where what was given names none of the round's sessions as the round names them. Decided 2026-12-09 (#720). Where the session is omitted, the bot shall ask which sessions to amend, and any number of the round's sessions may be chosen.
    - The command shall be refused for a round that has not been marked final by both review stages.
    - The amendment shall be carried out in a channel created for the purpose, private to the server's admin role, carrying a button to abandon it.
    - The points configuration recorded for each amended session shall be kept where it is still attached to the season; otherwise the user shall be asked to choose one for it.
- **An amendment shall cover as many of a round's sessions as the user chooses.** Decided 2026-09-21. A round's reports and appeals are reviewed together, so the amended sessions shall share one amendment: each shall be entered in turn, in running order, and nothing written until the last is in; their reports and appeals shall be reviewed together; and the division rebuilt once.
    - Each paste shall be judged by the round's lineup, as a first submission's is, so that a driver who raced, or held a seat when the round started, may be entered though since sacked, released or moved. Decided 2026-12-25 (#947).
    - A paste that is refused shall end the whole amendment, the pastes already accepted included, and nothing shall be written. The sessions are not asked for again one by one: the user prepares every classification before starting. Decided 2026-09-21.
    - A refused amendment, whether a paste is refused or a classification leaves out a driver who carries a verdict, deletes the amendment's channel and the reason said in it. Once the channel is deleted, the refusal shall be told in the interaction channel as one line naming the round, the division and who opened the amendment, nobody pinged, saying that nothing was changed, the command to run again and the reason. Decided 2026-12-25 (#949).
        - Every mistake found shall be given, however many. A single one stays on that line; several are listed one to a line beneath it, each starting "- ", in the log channel's line as in the interaction channel. A list too long for one message is divided between two mistakes, a mistake being cut only where it is longer than a message by itself, nobody pinged by any part. Decided 2026-12-25 (#975).
    - Each classification, and each choice of points configuration the user is asked for, shall be awaited for a set period, counted from when the prompt appears: a paste typed in time counts though its turn waits. Where it passes, the amendment shall end as a refused paste does, and the user who ran the command shall be told that it expired and may be run again (#135). The session choice lapsing, or being cancelled, shall be recorded as a lapse, or a cancel, naming the member, saying that nothing was amended from the choice, and the lapse shall be answered as a lapse. The choice is a private panel that closes in place, with no buttons: **Continue** reads which sessions are being amended, in racing order, and that the outcome follows (and with none chosen is refused, the panel left as it is), **Cancel** that the amendment was cancelled, and a lapse that the choice lapsed, that nothing was amended from it and to run the command again if it is still needed. Decided 2026-12-01 (#750), 2026-12-25 (#979).

- **An amendment shall replay the round's lifecycle in three stages.** Decided 2026-09-20 (#345). A round is amended the way it was raced, so that a corrected round is indistinguishable from one submitted correctly the first time.
    - **Stage one — the classification.** The corrected results shall be re-inserted. Nothing shall be posted.
    - **Stage two — the reports.** The reports the round already carries shall be shown back, each able to be kept, changed or removed, and further ones added. The round's attendance pardons shall be amendable in this stage, and in this stage alone. The first pass's resubmission of the whole round shall not be offered; a classification is redone by abandoning the amendment and starting another.
    - **Stage three — the appeals.** The appeals the round already carries shall be shown back on the same terms.
    - Approving a stage of an amendment shall not move the round. The round is already final: it shall not be returned to either review state, its division shall not be finished a second time, and its season shall not be wound down again.
    - A stage approved without change shall leave the round's decisions exactly as they stood.
    - A stage shall be approved once. A second approval of the same stage shall change nothing, and one pressed while the first is in hand shall be refused.
    - **Approving a stage of an amendment shall be a change carried out on the queue.** Decided 2026-10-05. The report stage's reports and points are written together and its prompt and approval message taken down, then the appeals stage's prompt posted. The last stage's corrections, points, pardons, standings, attendance and release are saved together, then the division's replay posted and the superseded announcements and the amendment's channel removed. A restart during a stage in hand finishes it. The last stage's approval deletes the amendment's channel, and the reply with it: the outcome shall be told in the interaction channel as one line naming the round, the division and who approved, nobody pinged, followed by what could not be posted and the notices of the images, as under approving stage two. Decided 2026-11-30 (#705).
    - **An amendment's last stage asks before it commits, as the first pass's stage two does** (#783): its **No Changes / Confirm** posts the approval message, in the amendment's channel, and its **Approve** commits the amendment. Decided 2026-12-15.
    - Approving an amendment's reports shall take down its prompt and approval message. A control that would change a report or an attendance pardon after that shall be refused, saying why. Decided 2026-09-23 (#402).
    - Everything an amendment says names its sessions as the round does ("Race", and "Feature Race" on a sprint round), never by the stored code: its opening and the channel's prompts, the refusals of a second amendment and of a session the round lacks, the refusals of a paste (the team a driver is recorded under in another session of the round included) and the log lines that carry them, the lines of its first stage, its lapses (a restart, a timeout) and its two approvals, the reports' and the appeals', which list its sessions ("sessions: Race"). Decided 2026-12-08, widened 2026-12-09 (#720).
- **A division shall have one amendment open at a time.** Decided 2026-09-21. An amendment of any round of a division in which another amendment is still open shall be refused, and the refusal shall name the round, the sessions and the channel of the open one. The last stage of an amendment reposts the whole division, and would otherwise publish the other's unapproved classification.
- **A round shall not be amended while its division has a job of a review on the queue.** Decided 2026-10-05. The command shall be refused while any change naming a round of the division is waiting, being carried out or stopped on a failure: a review opening, either approval, an amendment's stage, or a cancellation of a round of the division or of the division, or an amendment of a round of the division with `/round amend`. It shall be refused too in every division of a season while an approval of a change to that season's points is waiting, being carried out or stopped, whose reposts would publish the amendment's corrections before they are approved (decided 2026-10-06, "Refuse it"), and while that season's completion, cancellation or abort is waiting, being carried out or stopped, whose final classification would publish them (decided 2026-10-09). The refusal shall name the job it waits on and say to let it finish, or to press Retry or Discard on its notice, then amend again, and shall be recorded in the log channel as a refusal. Any other job for another division, or a bot-wide one, shall not block it. Otherwise a review queued before the amendment began would publish its unapproved standings.
- **A division with an amendment open shall commit nothing else.** Decided 2026-09-21. While an amendment of one of its rounds is open, the submission of any other round of the division, first or resubmitted, shall refuse every commit: a session's results, a session entered as cancelled, and the approval of either review stage. The "results standings sync" and "results rounds sync" commands shall be refused for the division likewise. The refusal shall name the round being amended and its channel, and the submission shall remain open for the user to try again once the amendment has ended. An amendment's first stage recalculates the division from its unapproved classification, which the other round's postings would otherwise publish.

- **A verdict shall survive an amendment.** A penalty or appeal verdict shall follow its driver onto the amended classification, keeping its justification, its author and the time it was given. An amendment shall not discard the record of why a driver's result changed.
    - Where a driver carrying a verdict is absent from the corrected classification, the amendment shall be refused, and the refusal shall name the driver.

- **An amendment shall touch the sessions it amends and no other.** Decided 2026-09-20 (#345). A round's other sessions keep the decisions they already carry: their reports and appeals are not reopened, not rewritten and not re-applied. A session's decisions are reviewed by including that session in the amendment.

- **An amendment shall publish nothing until its last stage is approved.** The classification is recorded as it is entered, but the league continues to read the round it raced until the reports and appeals have been settled — a round part-way through an amendment shall not be published as provisional.

- **An amendment shall rewrite a round's decisions, not add to them.** Decided 2026-09-20 (#345). Approving a stage shall leave the round carrying exactly the reports, appeals and attendance pardons that stage held — no more and no fewer.
    - The round's existing records shall be removed before the approved set is written, so that a decision kept is kept once rather than twice, and a decision removed in the stage is removed from the round.
    - Every decision shall be shown back in its stage before this happens, so that what is written out again carries the justification, the author and the time it was originally given.
    - It follows that amending a round twice shall leave it as the second amendment settled it, and shall not compound the sanctions of the first.

- **An amendment not carried through shall be undone.** Decided 2026-09-20 (#345). The first stage commits the corrected classification, so an amendment whose later stages are never approved would otherwise leave a round scored from one classification and published from another.
    - Where the report and appeal stages are not approved within a set period, the round shall be put back as it stood before the amendment began, and the league told in the log channel that the amendment lapsed and may be run again. Nothing shall be reposted, nothing having been posted.
    - The period shall run from the moment the corrected classification is written and cover both stages together. Approving the report stage shall not extend it: the user prepares the review beforehand. Decided 2026-09-21.
    - Abandoning an amendment with its button, or a restart that finds no stage in hand, shall undo it on the same terms rather than leave it part-made.
    - A failure part-way through a stage shall not undo the amendment: the stage's approval is a job, tried again and retried like any job, and writes nothing of the stage until its save is made. While it is stopped, or while the prompt of the next stage waits behind a stopped job, the amendment neither lapses nor can be cancelled (Cancel shall say the stage is being approved), and a Retry shall approve it even after the half-hour. Once a league admin discards it, the amendment shall be left at its stage with nothing in hand: the next sweep undoes it where its half-hour has passed, and otherwise the manager may press Approve again before it does. Decided 2026-10-05.
    - A reports approval that lands after the half-hour keeps the deadline, never extended: the reply shall say that the half-hour has passed and the amendment will be undone in the next few minutes, and to run the command again, and shall not say that the appeals stage is posted. Decided 2026-10-05.
    - A restart that puts the round back shall be recorded as a lapse naming who started the amendment. Where the restart finds nothing to put back (the amendment never had its results) it shall be recorded neutrally: who started the amendment, that a restart ended it, and what to run. It shall not be called a lapse. Decided 2026-09-30, and 2026-10-05.
    - An amendment cancelled, or lapsed, shall be recorded in the log channel naming the member who cancelled it, or who started it, with what became of the round and the command to run again beneath.
    - Cancelling an amendment with its button deletes the amendment's channel, and the reply with it: what became of the round shall be told in the interaction channel, as one line naming the round, the division and who cancelled, nobody pinged, saying whether the round was put back as it was, or that nothing was written, and the command to run again. Decided 2026-11-30 (#705).
    - Once its last stage has been approved, an amendment can no longer be abandoned.
    - An amendment abandoned before its classification was inserted has nothing to undo, and shall simply end.
    - **The undoing shall be armed when the module is switched on,** and again at each restart where it is on, so that an amendment left unapproved is put back after its half-hour from the switch-on, without waiting for a restart. Where it cannot be armed, the module shall stay on, the queue shall not stop, and the reply shall say that the check that undoes an amendment left unapproved is not set, and that restarting the bot sets it, and the log channel shall record the failure naming the kind of fault, as for any work after a setting. Decided 2026-11-11 (#440).

- **An amendment that stops on a fault is a stopped job.** Decided 2026-10-20, replacing the 2026-09-28 rule that the user be told of the fault in a reply of its own. A fault of the bot's own in any step of an amendment — the classification, a paste's turn, the posting of a stage's prompt — shall stop that job like any job's: the stop notice in the log channel names the kind of fault in plain words, never its detail, with Retry and Discard, and Retry carries on. A fault in a paste's turn or a stage's prompt stops the amendment's own lane alone; one in the classification stops the league's. Where the command's own acknowledgement can still be updated, it shall say the request is stopped; a step that has none is reported by the stop notice alone. Nothing is undone by the fault: the round is not put back because of a failure, only by Cancel or the half-hour. Where the amendment's channel cannot be reached to open the appeals stage, the amendment's lane stops at that post, and once a league admin discards it the reply shall say so; the amendment then lapses at its deadline or is cancelled, and the command is run again. The reply that follows a Discard shall name what was not done.

- **An amendment shall rebuild everything the division's channels show**, in the order a league reads them: each round's report verdicts, then its appeal verdicts, the attendance sheet and the sanctions it owes, and then the results and the standings of every round, so that the tables show the seats as the sanctions leave them.
    - Every round of the division shall be reposted, in round order, and not the amended round alone — a repost being a new message, reposting one round alone would leave the channel out of sequence.
    - All of a round's verdicts shall be announced, in order, and not only those the amendment changed.
    - In every channel the replacement shall be posted before what it replaces is removed, so that a failure part-way leaves the league what it already had. A post that fails stops the queue and is tried again.
    - A results table or standings message posted in a channel the division has since been given another for shall be replaced in the division's present channel, the old one deleted after, from the channel it was posted in. Standings kept as text are posted afresh there rather than edited where they stand. Decided 2026-11-24 (#645).
    - An edit or a deletion Discord refuses of a message being replaced stops the queue in the same way. A refusal other than the message being gone shall never be passed over, nor met by posting a second table beside the old one, which would leave two standing (decided 2026-11-11, #284). Where the message is gone, the replacement is posted afresh.
    - A round's superseded verdict announcements, and the banner heading them, shall be removed only once every one of that round's replacements has been posted. Where one could not be, the originals shall be left standing, and the league told which, with a way to find each.
    - A round left with no verdict at all shall have its superseded announcements and their banner removed likewise. A banner that also heads an attendance sanction card shall be kept, the card being no verdict and staying where it is. Decided 2026-09-21.
    - A sanction card the rebuild owes shall be posted beneath the banner the rebuild posts for the round it falls due at, and where the rebuild posts no banner for that round it shall raise one of its own, so that no card reads as belonging to an earlier round; the round may then show two banners, the old one standing over its earlier card. Decided 2026-11-30 (#712).
    - The attendance sheet shall be reposted once, against the round the running totals stand at, there being one live sheet rather than one per round.
    - Where any of it could not be posted, the league shall be told rather than left to find out from a channel out of order.

#### A verdict that was not announced shall be reported
Every penalty and every appeal correction is announced in the division's verdicts channel. The announcement is the only thing that tells a driver why their classification changed, so a verdict that never reaches the channel shall be reported rather than passed over.

- A verdict that Discord refuses shall stop the queue and be tried again, as text where it was a graphic, like any job (the core specification's "How a change is carried out"), and so shall the heading over a round's verdicts, the verdicts waiting behind it, and the heading an approval announcing no verdict raises over its attendance sanction cards, the cards waiting behind it (decided 2026-10-06). Decided 2026-10-05, replacing the rule that one verdict that cannot be announced shall not stop the rest.
- A verdict a league admin discards shall be named in the log channel, under an entry marked `Incomplete`, with the driver it was owed to, and the league manager who approved the review shall be told the same in their own reply, the other verdicts going ahead. A heading discarded shall be named as not posted, the verdicts or sanction cards it would have headed then standing beneath none.
- A division with no verdicts channel set shall be reported, not skipped: the queue stops at the round's heading, and again at each verdict or sanction card once the heading is discarded. A verdicts channel is one of the three a division shall have before its season's placements are confirmed, so a round reaching a verdict without one is a fault.
- **A verdict announcement shall record the message it was posted in**, so that it can be replaced or removed. Decided 2026-09-20 (#345, #189), withdrawing the rule that the bot shall not announce a decided verdict a second time.
    - An amendment replaying a round shall remove the announcements of the classification it replaces and announce the round's verdicts afresh.
    - A superseded announcement that is left standing shall be named, and the league told that it is still standing, rather than a clean replacement being claimed.
    - Where a verdict could not be announced at all, the report shall still direct the manager to post the decision themselves once the cause is repaired.
    - Disabling the module once the season's placements have been confirmed shall remove the season's announcements, as set out at the head of this specification. Decided 2026-09-21 (#189).
- An automatic attendance sanction is a verdict for this purpose and is no exception to the rule above. Re-running the sanctions shall not announce one that already applied, the driver no longer being a candidate, so such a sanction shall be reported as applied but not announced.
- The decisions themselves stand regardless. The penalties are applied, the corrections hold, and only the announcement is outstanding.

#### Attendance that was not recorded shall be reported
Approving a penalty review records who attended the round and awards the attendance points. Both write to the league's record, and that record feeds the auto-reserve and auto-sack thresholds.

- The record shall be saved in the same save as the penalties and the points, so that a failure of it fails the approval whole: nothing is changed, the review stays open, the queue stops at that job, and once it is discarded the manager is told that nothing was changed and to press Approve again. Decided 2026-10-05, "Whole approval fails".
- The distinction is between a record that is wrong and a posting that is missing: a failed sheet or announcement leaves the record right, and shall not be reported as though the record were at fault.

#### A republication that does not land shall be reported
Committing either review stage, and amending a submitted session, republish the round's results and the standings of every later round; approving a change to a season's points republishes every raced round of every division. Where any of that could not be posted, the league shall be told rather than left to find out from an empty channel.

- The republication shall post each replacement before it deletes what it replaces. Where a post fails, what is already posted shall be left standing, so the worst outcome is that the league keeps the older version rather than losing both. Decided 2026-10-05, replacing the rule that the republication establishes a channel can receive a posting before it deletes.
- A post that fails shall stop the queue and be tried again, and the stop notice shall name what it posts and where, and no sync command while the bot is still trying it, a sync posting a second copy. A post a league admin discards shall be named in the log channel, under an entry marked `Incomplete` rather than `Success`, ending with the commands that finish the job once the cause is repaired: "results rounds sync" and "results standings sync", or, where the season is pending completion and they are refused, re-running the round's amendment. A deletion discarded shall be named with a link to each old message it left, for deletion by hand; one discarded before it ever ran names the several messages its job lists each by its number in their channel, and a single message by its channel alone.
- Where the revision was worked from a button, the league manager who approved it shall be told the same in their own reply, in place of a plain success.
- A channel a division has never been given shall not be reported. Nothing is posted for it and nothing is owed.
- The revision itself shall go through regardless. The penalties are applied, the corrections stand, the round's state moves on and the championship is recalculated; only the posting is outstanding.

## Standings
### Design
- Standings have two forms: driver standings and team standings. In both, the ranking criteria shall be as follows, in order:
    - 1st - Total number of points (higher is better);
    - 2nd - If equal on points, the number of wins (1st place finishes) is compared, with the tiebreaker being won by the one with the most wins;
    - 3rd - If equal on wins, the number of 2nd place finishes is compared, with the tiebreaker being won by the one with the most 2nd places; 
    - 4th - If equal, then 3rd place finishes is compared, and so on until a difference arises.
    - 5th - If at the end both drivers are still tied, then the first to take the highest position will win the tie-breaker (e.g. 0 1st finishes, 1 2nd finish for both drivers, first one to have gotten 2nd wins).
    - 6th - If both are still tied, an entry that has taken part in at least one session shall rank above one that has taken part in none.
    - 7th - The final tiebreak, applied where every criterion above has failed to separate two entries: alphabetically by the name of the team, with the reserve team after every named team and a driver holding no seat in the division after the reserves; alphabetically by the name of the driver within a team; and, where two drivers carry the same name or two teams the same name, the smaller identifier first — the driver's Discord user ID, or, for two teams, the team added to the division first. Drivers are ordered on the name the standings are drawn under, so that the order and the sheet agree. The name is the one resolved at the moment the standings are computed: where a driver has since been renamed, a round reposted later may place two entries tied on everything the other way about, which is accepted and is not a fault. The last step is what makes the order total: display names are not unique on Discord and two drivers can genuinely share one.
    - NOTE: For countback tiebreakers, only Feature Race sessions are relevant.
- A driver who has appeared in a division's driver standings shall remain in them for the rest of the season, whether or not they still hold a seat in the division.
- In driver standings, all drivers that have partaken in a division are ranked according to their total accrued points and finishes in each round of said division.
- In team standings, all teams are ranked according to the total points and finishes accrued by those driving their cars in each round of said division.
    - This means that, in the case of Reserve drivers who may drive for Team A in one round and Team B in another, will have their points and finishes in the first go to Team A in the standings, and to Team B in the latter.
    - A team shall stand as one entry for the whole season, whatever role it has held: a change of its role shall neither split it nor move its points.
- Both standings are recalculated after the results of each round are submitted and validated, with the points obtained in that round added to the total.
    - The standings after a round count every round of the division numbered up to and including it, in whatever order the rounds were added to the calendar. A round added after a later one counts towards that later round's standings all the same, and a round numbered after it counts towards none of them, even where it has since been run.
- Beyond the postings after each round, both standings shall be posted on the two occasions that bracket a season:
    - Upon the season's placements being first confirmed, an **opening classification** shall be posted to the standings channel of each division, holding every driver and every team upon nought points. It is the grid as it stands before a round has been run.
        - Nothing has been scored, so the countback above separates nobody: it is ordered by the final tiebreak alone, which is the rule stated rather than derived.
    - Upon the season completing, a **final classification** shall be posted to the same channel, holding the classification of the last round of the division for which results were posted. A division which ran no round publishes none, and neither does a division that was cancelled (decided 2026-10-09).
- Neither posting carries message text where it is drawn as a graphic; where it is written out as text, it is headed by the phrase naming the occasion — "Opening Classification" or "Final Classification".
- Neither posting replaces a standings message: a standings message belongs to the round it was posted for, and neither of these stands after a round. Both are posted beside the standings of the rounds, and "results standings sync" reaches neither. Neither is reposted, save that the opening classification is posted again, in the place of the earlier one, upon a cancellation in a division with no round raced, as "Submitting round results" sets out (decided 2026-12-25, #930). Beyond that, only the league's setting to keep the latest standings alone qualifies this, as the rule below sets out, and then only for the opening classification. The IDs of each division's opening and final classification are recorded against the division, so that switching results off deletes the opening classification with the other standings messages (decided 2026-11-12); the final classification belongs to a completed season, which switching results off never reaches.
- **The standings channel keeps every round's standings, or only the latest, as the league chooses.** Decided 2026-12-04 (#721). A "results standings keep" command, for league managers, takes `rounds`: "Every round" or "Only the latest". It is one setting for the league and no division's own, and a league that never chose keeps every round's standings and the opening classification, as the paragraphs above say. It is not a season's: it may be changed at any time results is on — with no season, in setup, being raced or pending completion — and it is kept when results is switched off. It is refused where results is off. Changing it to the value it already holds changes nothing and says so. Under "only the latest":
    - Each round's standings, once posted, replace those of every earlier round of the division, and the first round's replace the opening classification. The replacement is posted before what it replaces is removed, each removed from the channel it was posted in, and a deletion Discord refuses stops the queue, the old message standing, as in an amendment's rebuild.
    - "The latest" is the last raced round of the division in round order, whose standings count the most rounds. Wherever this specification has the standings of every round reposted — an amendment's rebuild, the amendment of a points system, "results standings sync", the carry into a new channel, and the standings of later rounds recalculated after a correction — only the latest raced round's standings are posted. A round reviewed after a later one counts in the standings of the latest round all the same. Where the latest round's results are withdrawn, the standings of the raced round before it go back up; where none is left, the channel stays empty until the next round is raced.
    - The final classification is posted beside the last round's standings and nothing removes it. Results are untouched: every round's results stay posted, and "results rounds sync" posts every round's results as before.
    - **Changing the setting changes every division's standings channel at once**, as a job of its own on the league's lane for each division of the live season (set up, being raced or pending completion), a division called off included, and none where there is no live season: a completed or cancelled season is an archive and is never changed. The reply says so. Where the jobs could not be asked, the setting stays saved, and the reply says the channels were not changed and names the command that does it: "results standings sync", or, where the season is pending completion and it is refused, re-running the round's amendment.
        - To "only the latest": the division's latest raced round's standings are posted afresh, and then the standings of every earlier round and the opening classification are deleted, each from the channel it was posted in. The final classification stays.
        - To "every round": the standings of every raced round are posted afresh, in round order, each old message deleted after its new one. The opening classification is not brought back: the channel reads Round 1 to the latest, as though the setting had always been "every round".
        - A division with nothing raced is left as it stands, its opening classification kept, and so is a division without a standings channel.
        - A division with an amendment open is left to the amendment's rebuild, which applies the setting when it is approved: the log channel says so, and that "results standings sync" does it once the amendment ends. Posting now would publish the amendment's unapproved standings.
        - A job reached after results has been switched off, or after the setting has been switched again, or with its division gone, is dropped, the log channel saying why.
        - A division's standings channel that is set but gone, or that the bot cannot post in, stops the queue for the league to put it right and press Retry, as the carry into it would. A post Discord refuses stops the queue and is tried again, and one a league admin discards is named in the log under an entry marked `Incomplete`, a deletion discarded with a link to each old message it left for deletion by hand, or, where it never ran, with each of the several messages its job lists by its number in their channel, and a single message by its channel alone.
- The failure of either shall never prevent a season's placements from being confirmed nor the season from completing, and the failure of one division shall not prevent the others. Upon confirmation the opening classification of each division shall be a job on the queue: a picture of it Discord refuses is replaced by its text in the same try, and a text Discord refuses stops the queue until it is retried. Once a league admin discards it, the confirmation names it. Upon the season completing, the final classification of each division shall be a job on the queue: a picture of it Discord refuses is replaced by its text in the same try, and a text Discord refuses stops the queue until it is retried. Once a league admin discards it, the completion names it, the division then having none and no command posting it again. A division cancelled has none. Decided 2026-10-09.
    - A retry shall first remove any part of it already posted, from the channel it was posted in, and then post it whole. A removal that fails shall stop the queue again.
    - A part left standing once a league admin discards the job shall be named in the confirmation, with its channel and message, to be deleted by hand.
- When the results of a session are amended or when penalties are applied, the standings of all rounds after the one modified (including) shall be recalculated by the bot.
- A driver's results are specific to one division. Assuming a driver participates in two different divisions, the points gained by driving in Division X are accounted for in the standings for Division X only, and their standing in Division Y is unaffected.
- Driver and Team standings are to be saved at round-scope: this makes it easier to organize information and to trace the progress of a championship. As such, the following information shall be saved for each driver and team within the standings table recorded in each round (which pertains to the state after a round):
    - Discord ID (driver standings) / the division's team (team standings)
    - Total points (so far)
    - Finishes place n
    - nth place first obtained on Round Number
        - NOTE: There will be a "Finishes place n" entry for each place a driver has finished in. If there are no entries for a given place, then it is assumed that the drivers finished 0 times in that position.
        - NOTE: There will be a "nth place first obtained on Round Number" for each place a driver has finished in. If there are no entries for a given place, then it is assumed that the drivers finished 0 times in that position.

### Detailed functionality specification for standings
- The commands of this section belong to a season being raced, the standings setting apart (below). Each of them — the reserves setting, the standings sync, the rounds sync, and every command of the mid-season points amendment — shall act upon the season the server holds live, and shall be refused where the season is pending completion or has ended. The mid-season amendment's toggle is also refused while the season is in setup. A completed or cancelled season is an archive and is never changed; and once every division of a season is finished or cancelled there is nothing left to repost that anybody will race under, the season's points are settled, and amending the results of a round already final is the only correction still open, which reposts of its own accord. That is the ground for refusing the sync commands, not for refusing the bot's own posts: a cancellation's own repost of the latest standings is not refused by it, and is made whatever the stage of the season.
    - It follows that amendment mode left switched on when a season reaches Pending completion cannot be switched off again. Nothing shall prevent the season being completed on that account, and the modification store shall simply never be applied.
    - Where a repost that followed an amendment could not be delivered, the line telling a league manager how to finish it shall name a command that is actually available: the two sync commands while the season is being raced, and re-running the round's own results amendment once the season is pending completion.
- <NEW COMMAND> A "results reserves toggle" command takes the name of a division and applies to that division alone. When toggled on, drivers belonging to the Reserve team will be relevant for the driver standings, and will therefore show up in the classification. When toggled off, drivers belonging to the Reserve team will accrue points all the same, but will not show up in the driver standings. Reserves shall be shown by default.
    - A press shall be resolved when it is asked: the command shall switch to the state opposite the one it read then, and where it finds that state already in place when it runs, it shall change nothing and shall say so.
- <NEW COMMAND> A "results standings sync" command will take as input the name of a division. It shall delete every standings message the bot holds for that division and post the standings of each round that has results afresh, in round order, each under the state that round has reached. It is a change of the queue, acknowledged as under way and its reply updated with the outcome, the standings recomputed when its job runs; a post or a deletion Discord refuses stops the queue.
- <NEW COMMAND> A "results standings keep" command takes `rounds`, "Every round" or "Only the latest", and sets what the league's standings channels keep, as the rule under Standings sets out. It belongs to the league and not to a season, so it lies outside the rule above: it may be used at any time results is on, a season pending completion included, and is refused only where results is off. It is a change of the queue, acknowledged as under way and its reply updated with the outcome, and it is recorded in the audit and the log like any setting of the league; a value already held changes nothing and says so.
- <NEW COMMAND> A "results rounds sync" command will take as input the name of a division. It shall delete every session results message the bot holds for that division and post the results of every session of every round afresh, in round order, each under the state that round has reached. It shall ask the change queue for the repost, each session's table posted and the one it replaces deleted after it, in round order; a table Discord refuses stops the queue and is tried again as text. The command shall be acknowledged at once and the reply updated with the outcome, saying it synced or naming any table a league admin discarded; a sync waiting on the queue shall be refused when its turn comes where an amendment of the division has opened, or the season has reached pending completion or ended, meanwhile. Decided 2026-10-11.
- A driver whose placement is not yet committed shall not appear in any results or standings, and shall accrue nothing from a round run before it is.
- Every driver holding a committed non-reserve seat of a division shall appear in the driver standings from the outset, on zero points, whether or not they have taken part in a round. Every non-reserve team of the division shall likewise appear in the team standings.
- If a driver that was assigned only to the reserve team in a given division is then moved to a configurable team, the points they have accrued as a driver will stand all-the-same, and will be reflected on their position on the standings.

Name of commands is not mandatory, a better one may be used instead.
