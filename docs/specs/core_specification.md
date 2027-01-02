# Core

## Concepts
- [COR-CON-001] This document specifies what the bot is before any module is switched on: the league it runs for, the seasons it holds, and the divisions, rounds, tracks, teams and drivers a season is built from. None of these can be switched off, and every module is built upon them.
- [COR-CON-002] Each module's own document specifies that module: [signup](signup_module_specification.md), [results and standings](results_module_specification.md), [attendance](attendance_module_specification.md), [weather](weather_module_specification.md) and [image](image_module_specification.md). This document names a module only to place it, and cites what the module's document rules.
- [COR-CON-003] League - One Discord server. One bot serves one league, and every record it keeps is that league's.
- [COR-CON-004] Season - One championship a league runs, numbered, raced on a stated edition of the game.
- [COR-CON-005] Division - One championship within a season, with its own drivers, calendar, role and channels.
- [COR-CON-006] Tier - The standing of a division within its season. Tier 1 is the highest.
- [COR-CON-007] Round - One race weekend in a division's calendar.
- [COR-CON-008] Format - The shape of a round's weekend: normal, sprint, endurance or mystery.
  - [COR-CON-009] A message a league reads shall name it as Normal, Sprint, Endurance or Mystery, save where it lists the values a manager is to type.
- [COR-CON-010] Session - One part of a round that is qualified or raced. A round's sessions follow from its format and are configured by nothing else.
- [COR-CON-011] Track - One circuit the bot ships knowledge of.
- [COR-CON-012] Team - A constructor a driver races for. A team holds seats.
- [COR-CON-013] Seat - One place in a team, held by at most one driver.
- [COR-CON-014] Full-time seat - A seat in any team other than Reserve.
- [COR-CON-015] Driver - A person who holds a driver profile upon the server.
- [COR-CON-016] Committed - Of a placement, confirmed, as [COR-PLC-001] has it.
- [COR-CON-017] Principal division - The highest-tier division in which a driver holds a full-time seat, as [COR-PLC-003] has it.
- [COR-CON-018] Module - An optional part of the bot, switched on by a league admin.
- [COR-CON-019] League manager - A member holding the manager role, who runs the league through the bot.
- [COR-CON-020] League admin - A member holding the league admin role, who governs the bot upon the server and may undo a league entire.
- [COR-CON-021] Server owner - The owner of the Discord server, as Discord has it.
- [COR-CON-022] Not held - Of a session, entered as `CANCELLED` in place of its results.
- [COR-CON-023] Called off - Of a round, cancelled by a command. A round that ended cancelled because every session of it was entered as not held was not called off.

## Setting the bot up
- [COR-SRV-001] "bot init" shall establish the bot upon a server, taking four settings at once:
  - [COR-SRV-002] the manager role, which a member shall hold to command the bot at all;
  - [COR-SRV-003] the league admin role, which a member shall hold to govern the bot and to do what may undo a league entire;
  - [COR-SRV-004] the interaction channel, in which the bot accepts commands, save those that run from any channel; and
  - [COR-SRV-005] the log channel, in which the bot records what it did, what it could not find, why something fell back, and what failed.
- [COR-SRV-006] Each of the four shall have a command changing it alone: "bot manager-role", "bot admin-role", "bot interaction-channel" and "bot log-channel".
- [COR-SRV-007] These five commands shall run from any channel, being what repairs the four settings.
- [COR-SRV-008] Each is a league admin's, and shall accept the server's administrator permission in place of the league admin role, a server that has no such role having no other way to gain one.
- [COR-SRV-009] The four single-setting commands shall be refused before the bot is established, naming "bot init".

### What initialising checks
- [COR-SRV-010] "bot init" shall be refused, in this order: used outside a server; by a member who may not; where the bot serves a league on another server; while a factory reset is still cleaning up [COR-FAC-002]; where either channel is gone or lacks a permission the bot needs there; and where the bot is already established here.
- [COR-SRV-011] The bot needs of the interaction channel View Channel and Send Messages, and Attach Files where a lineup or calendar picture is on, a season's reviews posting their pictures there.
- [COR-SRV-012] It needs of the log channel View Channel and Send Messages.
- [COR-SRV-013] Both channels shall be judged when the command is given and again as it claims the server. The refusal shall name each permission missing in both, and claim nothing.
- [COR-SRV-014] A channel may not be both. One given as both the interaction channel and the log channel shall be refused, as [COR-CHN-005] has it.
- [COR-SRV-015] The command shall run once. A second run shall be refused rather than overwrite what stands, naming the commands that change a single setting, and neither channel shall be judged.
- [COR-SRV-016] A refusal made before the bot is established shall be written to the host's log alone, there being no log channel.
- [COR-SRV-017] One that fails shall save nothing, the member being told so and to run it again. It shall hold up nothing else. With no log channel yet, the failure shall be recorded in the host's log alone, and the reply shall say so.
- [COR-SRV-018] Once done, the reply shall name the four settings, one line in the new log channel shall record them, and one entry shall be audited.
- [COR-SRV-019] Where a pack kept test mode on, the reply shall say that the bot is to be restarted before the "driver" and "signup" commands show correctly.

### One league
- [COR-SRV-020] One bot shall serve one league. Initialising claims its server while the bot serves none, and initialising upon any other server shall be refused, saying that the bot already serves a league elsewhere.
- [COR-SRV-021] Initialising upon a server after a pack shall claim that server and set the four settings afresh, keeping what the pack kept.
- [COR-SRV-022] Upon any server but its league's, the bot shall refuse every command but `!sync` and act on nothing that happens there. It shall stay in that server rather than leave it.
  - [COR-SRV-023] The host's log shall say, at each start and as it joins one, that it sits in more than one server.
- [COR-SRV-024] While the bot serves no server, after a pack or before it is first established, it shall take no command but "bot init" and "bot factory-reset", and shall refuse every button and form it has posted, wherever it is pressed, save the panel of that factory reset.

### What the bot needs of the server
- [COR-SRV-025] Beside what each channel asks, the bot needs these permissions of the server itself: Manage Channels, to create and delete the private channels it opens; Manage Roles, to give and take the roles of drivers; Read Message History, to find its own posts; and Manage Messages, to delete several of them at once and the messages of members it turns away.
- [COR-SRV-026] Manage Roles is checked as a role the bot is to grant is set, and the last two before "test-mode purge". Manage Channels is not checked beforehand: work that needs it stops when it is reached, as [COR-QUE-030] has it.

## Who may do what
- [COR-WHO-001] A driver shall need no role, save the league's base role to sign up, and no command. A driver reaches the bot through the buttons it posts and through the channels it opens for them.
- [COR-WHO-002] Two tiers of authority shall govern the commands, and every command shall sit in one of them and no other:
  - [COR-WHO-003] A **league admin** shall hold the league admin role; and
  - [COR-WHO-004] a **league manager** shall hold the manager role.
- [COR-WHO-005] The league admin role shall carry the league manager's tier within it. A member holding it shall command the bot without also holding the manager role.
- [COR-WHO-006] Both tiers shall be roles the league configures, and a permission of the server shall be a route to neither,
  - [COR-WHO-007] save for the five commands of [COR-SRV-008].
- [COR-WHO-008] A server holding no league admin role shall refuse every league admin command, naming the command that sets the role. It shall not fall back to the administrator permission.

### What each tier does
- [COR-WHO-009] A league admin governs what the bot is upon the server, and does everything that may undo a league entire:
  - [COR-WHO-010] establishing the bot, repairing its four settings and packing it for another server;
  - [COR-WHO-011] switching a module on or off;
  - [COR-WHO-012] every command of test mode, save the test mode forms of "driver" and "signup", which keep the member forms' tiers, "signup start" excepted;
  - [COR-WHO-013] whatever destroys what a league is built from and that nothing puts back: deleting or cancelling a division, a round or a season; completing or aborting a season; removing a team; sacking a driver; amending the results of a round already final; approving an amendment of a season's points; and deleting a points configuration; and
  - [COR-WHO-014] arming the timed work of every round of a season again at once, being a sweep of the whole season.
- [COR-WHO-015] A league manager runs the league: its seasons, divisions, rounds, teams, drivers and seats; the configuration of every module and the templates and artwork it draws from; the channels each division posts to; and the results, standings, verdicts, check-ins and signups that follow.
  - [COR-WHO-016] What another command undoes is a league manager's: closing a signup window, unassigning a driver, rejecting a driver, discarding an amendment not yet approved.
  - [COR-WHO-017] So are moving a driver, and releasing one from a division though no command puts that back.
- [COR-WHO-018] Where no specification states a tier, the command is a league manager's.
- [COR-WHO-019] "bot factory-reset" alone shall stand outside both tiers. It shall be the server owner's and nobody else's, whatever roles or permissions they hold.
- [COR-WHO-020] The owner of the Discord application, whatever their roles, may type `!sync` to send the bot's commands to Discord again. It is taken on any server and in a direct message, answered where it was typed, and ignored from anybody else.

### Where a command is given
- [COR-WHO-021] A command shall be given in the interaction channel, save the five of [COR-SRV-007] and "bot factory-reset", which run from any channel.
- [COR-WHO-022] One given in any other channel shall be refused, the member alone seeing it.
  - [COR-WHO-023] A thread of the interaction channel is another channel.
- [COR-WHO-024] A command shall be judged in this order: whether the bot is established, whether it is given in the interaction channel, and whether the member holds the tier. Its own refusals come after.
- [COR-WHO-025] A refusal shall give the role a member needs by its name and mention nobody.
- [COR-WHO-026] What a command answers shall be seen by the member alone. Only these are shown in the channel:
  - [COR-WHO-027] a season's review, with its pictures and its question, and the notice put in its place;
  - [COR-WHO-028] the notice that pictures are being drawn, or that a season's posts are being made;
  - [COR-WHO-029] the outcome of a change whose own reply can no longer tell it, as [COR-QUE-010] and [COR-QUE-011] have it; and
  - [COR-WHO-030] what a member asked to be shown there, as "team lineup" may be, and the answer to `!sync`.

### Buttons
- [COR-WHO-031] A tier shall govern the action and not the command alone. A button that offers an action shall ask the tier that action belongs to, which may be higher than that of the command that posted it.
- [COR-WHO-032] A button the bot offers a driver in their own channel shall ask no role, and shall answer that driver alone. The buttons offered there to a league manager ask the manager's tier.
- [COR-WHO-033] A button of the hub's panel shall ask nothing. Whoever can see the hub may press it.
- [COR-WHO-034] A channel the bot opens to the manager role shall be opened to the league admin role on the same terms.
- [COR-WHO-035] Nobody, a league admin included, shall decide on their own signup [SGN-REV-004], nor give themselves a sanction, a correction, a finding of no further action or an attendance pardon [RES-REV-004]. Core and the modules built bar nothing else to a member for acting upon themselves.
- [COR-WHO-036] Changing the manager role or the league admin role shall leave the permissions of every private channel already open, and of the signup channel, as they stand.
  - [COR-WHO-037] The league gives the new role its access there, and takes away the old one's, by hand, and the command's reply shall say so.
  - [COR-WHO-038] A channel opened afterwards is given the roles as they then are.

## The league's roles
- [COR-ROL-001] Two roles shall describe a member's standing in the league, whichever modules are on:
  - [COR-ROL-002] the **base role**, held by the league's members; and
  - [COR-ROL-003] the **driver role**, held by its drivers.
- [COR-ROL-004] The base role shall be granted by the league and never by the bot, save where it is replaced as [COR-ROL-022] has it. A module that reads it says what it governs.
- [COR-ROL-005] The driver role shall be granted when a driver's signup is approved, and taken whenever the driver returns to Not Signed Up.
  - [COR-ROL-006] With the signup module off it shall be granted instead when the driver's placement is confirmed, where the league has set one.
- [COR-ROL-007] Neither shall be required unless a module requires it, as signup does [SGN-MOD-031].

### Setting them
- [COR-ROL-008] "bot base-role" and "bot driver-role" shall set them, each a league manager's and a change on the queue.
- [COR-ROL-009] The driver role shall be one the bot can grant. The command shall refuse, judging it as it is given and not again, and saying why:
  - [COR-ROL-010] `@everyone`;
  - [COR-ROL-011] a role managed by Discord or a bot;
  - [COR-ROL-012] any role, while the bot lacks the permission to manage roles; and
  - [COR-ROL-013] a role at or above the bot's own highest.
- [COR-ROL-014] The base role may be any role that [COR-ROL-028], [COR-ROL-030] and [COR-ROL-032] do not bar, `@everyone` included.
- [COR-ROL-015] Either set to the role it already holds shall change nothing, as [COR-LOG-009] has it, and neither the hub's permissions nor the signup channel's shall be set again.
- [COR-ROL-016] The base role set to another shall set the hub's permissions again [COR-HUB-007], and the signup channel's [SGN-SET-013].
- [COR-ROL-017] Setting either while it is not fixed shall give the new role to nobody and take the old one from nobody.
- [COR-ROL-018] No command clears either. Each can only be set to another role.
- [COR-ROL-019] Switching a module off shall clear neither. A pack shall clear both, a role belonging to its server.

### Once the configuration is confirmed
- [COR-ROL-020] Confirming a season's configuration shall fix both until the season ends. The command shall then be refused.
- [COR-ROL-021] A role never set shall stay unset until the season ends.
- [COR-ROL-022] One no longer on the server may nonetheless be replaced, and the replacement shall be granted, the base role included, to every driver who is Unassigned or Assigned and was not created by test mode.
  - [COR-ROL-023] With the signup module off, a replaced driver role shall be granted only to those holding a committed placement in the live season, the others being given it as their placement is confirmed.
  - [COR-ROL-024] The reply and the log channel shall say how many were given it and name every driver who could not be.
  - [COR-ROL-025] A replaced base role shall remind the league that its other members need it too, save where it is `@everyone`.
  - [COR-ROL-026] Where the grant itself cannot be carried out the role shall still be saved, its failure recorded in the log channel, and the reply shall say that the role is saved and to give it to the drivers by hand.

### Roles kept apart
- [COR-ROL-027] Neither the league admin role nor the manager role shall be `@everyone`, the base role or the driver role.
  - [COR-ROL-028] Neither the base role nor the driver role shall be set to the league admin role or the manager role.
  - [COR-ROL-029] One role may serve as both the league admin role and the manager role.
  - [COR-ROL-030] A team's role, the Reserve team's included, shall be neither the league admin role, the manager role, the base role nor the driver role, and none of those four a team's role.
  - [COR-ROL-032] A division's role shall be none of those four, nor a team's role, and none of those a division's role while its season is live.
  - [COR-ROL-031] "bot init", the command of each role, "team add", "team modify", "division add", "division duplicate" and "division amend" shall refuse it, naming what holds the role and changing nothing, as the command is given and again as it is carried out.

## Channels
- [COR-CHN-001] Four channels may be configured for the server: the interaction channel, the log channel, the hub channel and the signup channel.
- [COR-CHN-002] Eight may be configured for each division: those of its weather forecasts, lineup, calendar, results, standings, verdicts, check-in calls and attendance.
- [COR-CHN-003] Each shall be a text channel of the server.
- [COR-CHN-004] The bot shall post in these, in the private channels it opens itself, and in the server owner's direct messages during a factory reset, and nowhere else. The answer to `!sync` alone is given where it was typed, and deletes itself.

### One purpose to a channel
- [COR-CHN-005] A channel shall serve one purpose upon a server. Every command setting a channel shall refuse one already set as any other, naming what holds it.
  - [COR-CHN-006] The rule holds across the server and not within a division alone: two divisions shall not share a channel for the same purpose.
  - [COR-CHN-007] A channel set to the use it already has shall be refused in its own words, nothing being changed.
  - [COR-CHN-008] A channel recorded against a completed or cancelled season shall not be held to it.
  - [COR-CHN-009] One of a cancelled division shall be, until the season ends.
  - [COR-CHN-010] A channel kept by a module that is switched off shall not be held to it. Another setting may take it, and the module shall give it up as [COR-MOD-015] has it.

### What the bot needs of a channel
- [COR-CHN-011] A command setting a channel shall refuse one where the bot lacks a permission that channel's use needs, naming each in Discord's own words and saying that nothing was changed.
- [COR-CHN-012] These are the needs of the channels core uses. Each module's specification states those of its own.

| Channel | Permissions |
|---|---|
| Interaction | View Channel, Send Messages; Attach Files while a lineup or calendar is posted as a picture |
| Log | View Channel, Send Messages |
| Hub | View Channel, Send Messages, Embed Links, Manage Channel, Manage Permissions |
| Lineup | View Channel, Send Messages, Embed Links; Attach Files while it is posted as a picture |
| Calendar | View Channel, Send Messages; Attach Files while it is posted as a picture |

- [COR-CHN-013] Attach Files is needed only where the league's picture choices, as they stand at the time, could post a picture there.
- [COR-CHN-014] A channel shall be refused, in this order: where another setting holds it, where it has that use already, where it is gone from the server, and where a permission is lacking.
- [COR-CHN-015] It shall be judged when the command is given and again as the change starts, and before anything is written, so that a refusal leaves everything as it stood.
- [COR-CHN-016] Where the bot cannot tell, because the server is not to be had or Discord answers with an error, the channel shall not be refused and shall be set.
  - [COR-CHN-017] The signup channel alone is excepted where the server is not to be had: the command shall fail with nothing changed, the member being told to run it again.
  - [COR-CHN-018] An output switched to a picture, and the image module switched on, are judged otherwise [IMG-SET-016].

### Setting a division's channels
- [COR-CHN-019] "division lineup-channel" and "division calendar-channel" shall set the two channels of a division that are core's, each a league manager's, taking the division and the channel. The others are set by their module's commands.
- [COR-CHN-020] The channels of a division may be set from the season's Placements stage until the season ends, Pending completion included, so that one lost may be repaired. A command setting one with no season active shall be refused.
  - [COR-CHN-021] A results or standings channel that still stands may not always be moved [RES-CHN-015].
- [COR-CHN-022] A division's channels belong to its season. Once the season has ended they are no longer set, repaired or read as holding a channel.
- [COR-CHN-023] Setting one shall say whether it was set for the first time or moved from another channel.
- [COR-CHN-024] A lineup or a calendar standing in the old channel shall stay there until the next one is posted, which goes to the new channel and takes the old one down.

### How a message is written
- [COR-CHN-025] A list whose items carry a bullet, in any message the bot sends, shall be written as a Discord Markdown list, each item opening with a dash. No bullet character shall be typed.
- [COR-CHN-026] A member's name, whether their display name or their username, shall be written in code wherever the league's members at large cannot read the text: the log channel, a reply seen by one member alone, a channel the bot opens for a review, and a driver's signup channel.
  - [COR-CHN-027] A post or an answer members at large can read shall give it as plain text, as shall a picture, a file, and the choices of a menu or of a command's option.
  - [COR-CHN-028] A text naming only drivers created by test mode may leave their names as plain text.
- [COR-CHN-031] A text too long for one message shall be posted as several, in order, with nothing cut and no line of a list divided, save one naming several members, which is divided between their names. Where the text is one that is posted again, the new one replaces every message of the old.
- [COR-CHN-032] Where Discord refuses one message of such a text, those already posted shall be taken down before it is tried again. Where the post is discarded, any still standing shall be named, for deletion by hand.
- [COR-CHN-029] A refusal shall name what is wrong and, where there is one, what puts it right.
- [COR-CHN-030] Suggestions that cannot be made in time shall come back empty, and the command shall still take what is typed.

## The hub
- [COR-HUB-001] The hub is the one channel every member of the league may use. A league need not set one.
- [COR-HUB-002] "bot hub-channel" shall set it, a league manager's and a change on the queue. It shall set who may see the channel, and post the hub's panel there.
- [COR-HUB-003] It shall refuse a channel lacking a permission of [COR-CHN-012].
- [COR-HUB-004] The hub channel shall be visible to holders of the base role, or to every member where the league has set none, and to holders of the manager role and the league admin role. Nobody but the bot shall post in it.
  - [COR-HUB-005] Where the base role is set but no longer on the server the hub shall stay closed to members, and the command setting it shall say so.
  - [COR-HUB-006] Setting the hub shall replace every permission set on the channel before, those set by hand included.
- [COR-HUB-007] Changing the base role, the manager role or the league admin role shall set the hub's permissions again.
  - [COR-HUB-008] One of them set to the role it already holds shall not.
- [COR-HUB-009] A permission Discord refuses once the channel is set shall be reported in the reply and the log channel, and shall not undo the setting.
- [COR-HUB-010] Moving the hub to another channel shall post the panel in the new one and then delete it from the old, each a job of the change queue.
  - [COR-HUB-011] Every permission set on the old channel shall be cleared, those set by hand included.

### The panel
- [COR-HUB-012] The bot shall keep one panel in the hub channel, notifying nobody.
  - [COR-HUB-013] It shall be brought up to date whenever a module is switched on or off, and when the bot starts, as a job of the change queue.
  - [COR-HUB-014] One that has been deleted shall be posted again when it is next brought up to date.
  - [COR-HUB-015] Its buttons shall work across a restart.
  - [COR-HUB-016] One Discord refuses shall stop the change queue as any post does, and the setting stands.
  - [COR-HUB-017] So shall a hub channel no longer on the server, the notice naming "bot hub-channel".
- [COR-HUB-018] Its options shall be the modules', each offered as its module's specification says, and About. A module that is off offers none.
- [COR-HUB-019] A press on an option no longer offered shall be refused, seen by the presser alone, and the panel brought up to date.

### About
- [COR-HUB-020] About shall be offered always, after every module's option.
- [COR-HUB-021] A press shall answer the presser alone with the bot's name, the version it is running, the date and time that version was made, and a link to the project's repository. It changes nothing and shall record nothing.
  - [COR-HUB-022] The version shall be the one the bot read when it started: a release, as `v0.5.0`, or the latest release followed by the number of changes merged since it, as `v0.4.0-230`. Where it could not be told, the answer shall say that it is unknown.
  - [COR-HUB-023] The date and time shall be shown in each member's own time zone, and left out where they could not be told.

## The record of what changed
- [COR-LOG-001] Every change to a league's configuration shall be recorded twice:
  - [COR-LOG-002] as an audit entry stating who made it, when, in which division where one applies, what changed, and from what to what; and
  - [COR-LOG-003] as a line a person can read in the log channel.
- [COR-LOG-027] Every change a member makes to a driver's placement or account shall be audited as a change to the configuration is [COR-LOG-002]: assigning, unassigning, moving, releasing, sacking and turning down a driver, and changing the account they use, a merge included.
- [COR-LOG-004] Every command, button and form that changes something, or tries to, whoever uses it, shall record every outcome in the log channel: its success, its refusal and its failure and, where it asks for a confirmation, that confirmation cancelled, left to lapse, replaced by a newer one, or closed by a change to what it was drawn from.
- [COR-LOG-005] A view, a list and a preview change nothing and shall record nothing, their refusals included.
  - [COR-LOG-006] A preview's failure is recorded all the same, as any command's is, and what it was drawn without as the image specification says [IMG-LOG-003]. What the pictures of "team lineup" were drawn without is recorded too [COR-LIN-018].

### A line
- [COR-LOG-007] A line shall name the member, the command and its outcome, and state beneath it the values that were set, each in words a league reads, never by a column's name, a stored code or a database id.
  - [COR-LOG-008] A setting that changed shall state beside each value the one it replaced, as "(was …)", or "(was not set)".
  - [COR-LOG-009] A setting found already holding the value asked for shall state that value alone. The member shall be answered that nothing changed, nothing shall be saved, and no entry audited.
- [COR-LOG-010] The member shall be named by their display name on the server, in code, and their mention. One no longer on the server shall be named by their mention alone.
- [COR-LOG-011] A refusal shall be one line naming the member, what was refused and why.
- [COR-LOG-012] A cancel shall name the member who cancelled, and a lapse the member who started what lapsed, each with what became of it and what to do next beneath it.
- [COR-LOG-013] A command that changes nothing because nothing was asked of it, such as a form submitted unchanged, shall record that nothing was changed.
- [COR-LOG-014] A mention written into the log channel shall notify nobody, save the league admin role named in the notice of a stop [COR-QUE-074].
- [COR-LOG-015] A record too long for one message shall be divided across as many as it requires.

### What is recorded elsewhere, or not at all
- [COR-LOG-016] A refusal to someone on another server, to a command used in a direct message, or made before the bot is established, shall be written to the host's log alone, the member being answered as ever.
- [COR-LOG-017] A factory reset cancelled, left to lapse or replaced while the bot serves no server shall be recorded in the host's log alone.
- [COR-LOG-018] What a results paste typed into a submission channel records is for the results specification to say [RES-LOG-002].
- [COR-LOG-019] An answer typed into the signup wizard is a message and not a command: an accepted one records nothing, and one turned away records that refusal. An answer given by pressing a button is recorded.
- [COR-LOG-020] The decisions made on a driver's signup shall be audited as well [SGN-LOG-020].

### A line that cannot be posted
- [COR-LOG-021] A line the log channel cannot take shall be kept and tried again until it is delivered, across a restart and a restore [COR-SAV-022].
  - [COR-LOG-022] It shall be delivered to the log channel as it is set when it is delivered, so that a log channel set again takes the lines kept for the one before it.
  - [COR-LOG-023] Its delivery shall be recorded in the log channel, and a line still undelivered after about an hour reported there. Neither of those shall itself be kept: one the log channel cannot take is recorded in the host's log alone.
  - [COR-LOG-024] One line's delivery failing shall never stop the others being tried. A round of trying that fails, whole or for some of the lines, shall be reported by one line, not itself kept.
- [COR-LOG-025] The member whose command, button or form the line records shall be told so, seen by them alone, once however many of their lines fail, and after their reply where they have not yet been answered.
  - [COR-LOG-026] Where they can no longer be answered the host's log alone shall record it, and nothing shall be posted in the interaction channel.

## Private panels
- [COR-PAN-001] A private panel is a message seen by one manager alone that asks for one decision, a confirmation or a choice. The panels are core's and the modules' alike.
- [COR-PAN-002] Once it is answered, cancelled, refused for the state of what it acts on, replaced by a newer one on the same thing, closed by a change to what it was drawn from, or left to lapse, it shall be closed in place: its text replaced by what became of it, with no buttons left. A cancel, a lapse and a replacement send no message beside it. What a confirmed act came to is told in one of its own [COR-PAN-010].
- [COR-PAN-003] Only the member who ran the command may press it. Another's press shall be refused, reading "⛔ Not your action.", and shall leave the panel as it stands.
- [COR-PAN-004] A second press arriving before the first has closed it shall be refused, saying that the confirmation has already been answered, and recorded.
- [COR-PAN-005] The change confirmed shall be judged again as it comes up to run, as every request is.

### How it reads
- [COR-PAN-006] It shall offer a button naming its act, led by an emoji, beside "Keep it".
  - [COR-PAN-007] The act's button shall be red, save one that destroys nothing.
  - [COR-PAN-008] One with three answers, or a choice among several things, keeps buttons of its own.
- [COR-PAN-009] It shall stand for two minutes, save where its own specification says otherwise.
- [COR-PAN-010] The act's button shall close it reading "✅ Confirmed. The outcome follows."
- [COR-PAN-011] "Keep it" shall close it reading "↩️ Kept. Nothing was done from this confirmation.", change nothing, and be recorded as a cancel.
- [COR-PAN-012] A lapse shall change nothing and be recorded. It shall read "⏱️ This confirmation lapsed. Nothing was done from it.", followed by the command to run again, or the button to press again, if it is still needed.
  - [COR-PAN-013] What to do again shall also name what the confirmation was about: the round and its division for a round's cancellation, the division for a division's, the points configuration being removed, and the module being switched off.
- [COR-PAN-014] A lapse and a "Keep it" shall say that nothing was done from that panel, and claim nothing of how things stand, since the same change may have been made another way meanwhile.

### What destroys what cannot be had back
- [COR-PAN-015] Cancelling a round, a division or a season, aborting a season, a pack and a factory reset shall each ask first, in such a panel, naming what will be destroyed and ending "**This cannot be undone.**" No word shall be asked to be typed.
  - [COR-PAN-016] One that would be refused shall be refused at once, with no panel.
  - [COR-PAN-017] The buttons shall read "🗑️ Cancel round 3", "🗑️ Cancel the division", "🗑️ Cancel the season", "⛔ Abort the season", "📦 Pack" and "💥 Erase everything".
- [COR-PAN-018] Core's other panels are the amendment of a round, "✏️ Amend round 3"; a restore, "♻️ Restore", which closes reading "♻️ Staging the restore…"; and the clearing of the bot's old posts, "🗑️ Delete the old messages". The question of [COR-SAV-026] has three answers. The modules' specifications name their own.
- [COR-PAN-019] These ask nothing first: deleting a division or a round, removing a team, sacking a driver, and completing a season.

### Two panels at once
- [COR-PAN-020] One panel shall be open on one thing. A new one shall replace an older one on the same thing, whoever opened it.
  - [COR-PAN-021] The older shall close reading "ℹ️ A newer confirmation has replaced this one. Nothing was done from this one." It shall record no cancel and no lapse, then or at the next start.
  - [COR-PAN-022] One line shall record it, naming both members, "↪️ `/round cancel` started by … was replaced by a newer one from …", with "Nothing was done from the older one." beneath.
  - [COR-PAN-023] A panel already answered keeps the text of its answer.
- [COR-PAN-024] The same thing is the same act on the same target. Panels on different things, such as cancelling round 2 and cancelling round 3, or cancelling round 3 and amending it, stay open side by side.
  - [COR-PAN-025] A setting holding one value is one thing whatever value is asked.
  - [COR-PAN-026] Two amendments of one round asking for different changes both stay open, and two asking for the same change are cut to the newer.

### A button nothing answers any longer
- [COR-PAN-027] A press on a button or menu whose panel has closed, or that a restart has left behind, shall be answered and recorded, naming the member and the control, and never left to Discord's "This interaction failed".
  - [COR-PAN-028] On a private message, its text shall become "⛔ This is no longer in use. Nothing was changed.", with no buttons.
  - [COR-PAN-029] On a public message, and where Discord will not make that edit, the member shall be refused privately and the message left as it stands.
  - [COR-PAN-030] A press from another server, or made while no server is claimed, shall get the refusal any button's does.
- [COR-PAN-031] A press made while the bot is still starting shall not be called no longer in use. The member shall be told privately "⏳ The bot is starting. Try again in a moment. Nothing was changed.", the press recorded and the message left as it is. One the start-up ends in time for goes to the button itself.
- [COR-PAN-032] One panel left open when the bot stopped is recorded as [COR-RST-011] has it.

## When a command fails
- [COR-FLT-001] A command, button or form that fails before it finishes shall tell the member who used it, seen by them alone, naming what failed, that the fault lies in the bot and not in anything they entered, that it did not finish, and that it may have been partly done.
  - [COR-FLT-002] One that undoes itself on failure shall say, in place of "may have been partly done", what became of the change and what to do next.
  - [COR-FLT-003] The reply shall not name the exception.
- [COR-FLT-004] The failure shall be recorded in the log channel, naming the member, the command, button or form, and the kind of fault. The full detail shall go to the host's log alone.
  - [COR-FLT-013] While the bot serves no server there is no log channel, and every failure, of its own work included, shall be recorded in the host's log alone, [COR-LOG-004], [COR-FLT-011] and [COR-RST-023] notwithstanding. The closing line of a factory reset [COR-FAC-013] is still posted.
  - [COR-FLT-014] The reply shall say where the failure is recorded: in the log channel or, where there is none or the bot cannot read which it is, in the host's log. So shall the answer that Discord refused a `!sync`.
- [COR-FLT-005] The reply and the record shall each be made though the other cannot be.
- [COR-FLT-006] A fault met while a results amendment is carried out is a stopped job, not a reply of its own [RES-AMD-073].
- [COR-FLT-007] Where the bot's handling of something that happens on Discord fails, such as a message typed, a member leaving or the bot connecting, one line shall name the event and the kind of fault, and say that the detail is in the host's log.
- [COR-FLT-008] So shall it where a timed job or the bot's own background work fails, naming the job.
  - [COR-FLT-009] A job that repeats shall run again at its next time.
  - [COR-FLT-010] A portrait that cannot be fetched is no fault of the daily update as a whole, and is handled as the image specification says.
- [COR-FLT-011] Such a line shall be kept and delivered later as any other [COR-LOG-021], save that for a failed round of trying kept lines.
- [COR-FLT-012] Where a step of the catch-up after a restart fails for some rounds and not as a whole, the line shall name each of those rounds as a league reads it, "round 2 in **Pro**", and one no longer there as "a round no longer there". One that fails as a whole names no round.

## How a change is carried out
- [COR-QUE-001] Every change to what the league holds shall go through the change queue, whoever or whatever asks for it: a command, a button, a timer or the bot's start.
- [COR-QUE-002] A **change** is what was asked for; a **job** is one piece of it: the saving of what was asked, a message put up or put right, or a role or a channel given, taken, made, locked or deleted. Each job has a number of its own, never reused, and a restored state and a factory reset carry the numbering on.
- [COR-QUE-003] The jobs stand on **lanes**. A lane's posts are made in the order they fell due, and saves are carried out one at a time across all the lanes [COR-QUE-090].
- [COR-QUE-004] A change cut off by the bot stopping shall be finished when it starts again, as [COR-RST-003] has it.
- [COR-QUE-005] "bot pack", "bot factory-reset" and the "test-mode backup" commands are carried out off the queue. Each has rules of its own on what the queue holds meanwhile [COR-PAK-003] [COR-FAC-003] [COR-SAV-014].

### What the member is told
- [COR-QUE-006] A member's change shall be acknowledged at once as under way, with the number of its first job, and the acknowledgement updated with the outcome once the change is done.
  - [COR-QUE-007] So shall every button press, a conversation's included, privately.
- [COR-QUE-008] An acknowledgement can be updated for fourteen minutes, and not once the bot has restarted.
- [COR-QUE-009] An outcome that comes later shall be recorded in the log channel alone,
  - [COR-QUE-010] save that of a confirmation of placements, which shall then be told in the channel the review was read in [COR-CNF-053], and that of [COR-QUE-011].
- [COR-QUE-011] A change that deletes the channel its acknowledgement stood in shall not try to update it. Its outcome, as well as being recorded, shall be told in the interaction channel as one line naming what was done to what and who pressed, nobody being pinged.
- [COR-QUE-012] A request the bot cannot carry out shall be refused at once, saying why.
  - [COR-QUE-013] A check-in answer the lock bars is the exception, acknowledged and then refused [ATT-ANS-014, ATT-ANS-028].
- [COR-QUE-014] Its rules shall be judged again as it comes up to run. One refused then shall be refused as ever, and the lane goes on.
- [COR-QUE-015] A request repeating a change that has not started, with nothing else asked for since on its lane, shall be refused, saying so. So shall one asking for what can be done only once and already has been.
  - [COR-QUE-016] A change meant to be repeated shall not be refused, a calendar or a division's results posted again on demand among them.
  - [COR-QUE-017] Where a specification says a change can be done only once at a time, a press asking for it while it is queued, running or stopped shall be refused, whatever stage it has reached.

### The lanes
- [COR-QUE-018] There shall be a lane for the league, one for each division, one for the hub and one for each conversation the bot keeps with members in a channel of its own: a driver's signup channel, a round's submission channel and an amendment. In every specification "the change queue" is the league's lane unless another is named.
- [COR-QUE-019] A division's lane carries its check-in answers and its posts: forecasts, check-in calls, the calendar, the lineup, attendance sheets, results, standings and verdicts. The hub's lane carries the hub alone. The league's lane carries everything else: the season and its review, signups, settings, whatever touches several divisions at once, every job of a button that is not an answer in a conversation, the creation of a conversation's channel, and its deletion where a league change ends it. What touches several divisions is saved once, on the league's lane, and the posts that follow join each division's own.
- [COR-QUE-020] A conversation's lane carries the answers typed or pressed in its channel, what is posted there for them, and its own timers [SGN-WIZ-053, SGN-WIZ-062, RES-CON-028].
  - [COR-QUE-021] What it hands the league, such as a signup sent for review or an approval, is asked of the league's lane, the member seeing only the mark on their message until that work arrives [SGN-WIZ-063], save the line of [RES-SUB-053].
  - [COR-QUE-022] One that ends itself deletes its channel on its own lane.
- [COR-QUE-023] A lane stops alone. A stuck job of one lane holds back nothing of another's, save what waits for it [COR-QUE-093].
- [COR-QUE-090] Saves shall be carried out one at a time, oldest first across all the lanes among those that are ready. A save that first needs something done on Discord, or posts put up, is ready once that is finished, and is judged again then. No stuck post holds up a save.
- [COR-QUE-024] A change that ends a conversation, such as a season's end returning a driver mid-signup, shall mark it ended. Its waiting turns are then dropped as no longer due, and one already stopped stays stopped until Retry or Discard finds it so.
  - [COR-QUE-025] A round's cancellation closes its submission: a paste whose turn comes before the channel is deleted is refused there [RES-SUB-044], and one whose turn comes after is dropped.
  - [COR-QUE-026] A conversation's waiting or stopped turns do not hold off a league change that ends it.
- [COR-QUE-027] A message typed into a conversation's channel shall be marked ⏳ at once, and answered when its turn comes.
  - [COR-QUE-028] One typed while an earlier one waits shall be deleted, with a note naming its author, that the earlier one is still waiting and this one was not taken. The note stays.
  - [COR-QUE-029] A timed window runs from when the bot showed the question, so an answer typed in time counts though its turn waits.

### What stops a lane
- [COR-QUE-030] A post that fails, whether because Discord failed or for any other reason, shall be stuck until it goes up, is discarded or is no longer needed, and shall hold back the later posts of its lane. It shall hold back no save.
  - [COR-QUE-031] A change asked for meanwhile shall be acknowledged and saved all the same, and its posts shall wait their turn.
  - [COR-QUE-032] The member whose saved change is followed by a stuck post shall be told so while their acknowledgement can be updated [COR-QUE-096].
  - [COR-QUE-033] A save the bot asked for that fails, whose check cannot be made, or whose check refuses it for a reason the league can put right, shall be tried again as a post is, and holds back only what waits for it.
  - [COR-QUE-034] A member's change whose check cannot be made is not tried again: nothing is saved, as [COR-QUE-092] has it.
- [COR-QUE-035] Every message the bot posts, edits or deletes is a job of a change, tried and cleared as "Clearing a stop" has it. An edit or a deletion that fails holds back nothing, and nothing holds it back. A role or a channel that cannot be given, taken, made, locked or deleted holds back nothing but what waits for it. The messages that are not such jobs are:
  - [COR-QUE-036] a line of the log channel [COR-LOG-021];
  - [COR-QUE-037] a reply to a member's command, button or form;
  - [COR-QUE-038] the notice of a stop [COR-QUE-075];
  - [COR-QUE-039] a factory reset's clean-up and its messages; and
  - [COR-QUE-040] the note of [COR-QUE-028] with its deletion, and the mark on a typed message.
- [COR-QUE-041] A line of the log channel and the notice of a stop are kept and posted again. The others, once Discord refuses them, are not tried again.

#### The kinds of failure
- [COR-QUE-091] A failure shall be taken as one of five kinds: not allowed; no longer needed; for the league to fix, such as a channel not set or deleted, or a missing permission; temporary, such as a network fault or a busy database; or the bot's own fault.
  - [COR-QUE-097] A request that is not allowed is refused, saying why. One no longer needed is refused where a member asked for it, and dropped where the bot did. A job that fails in one of the other three ways is tried and told as "Clearing a stop" has it, save a member's save.
- [COR-QUE-092] A member's change whose save fails, or whose work on Discord needed first fails, shall be undone, never left waiting on later tries. The member shall be told that nothing was saved, that the fault lies in the bot and not in anything they entered, to try again, and where it is recorded [COR-FLT-001, COR-FLT-014]. A busy database is tried three times first. What had been done on Discord for a save that will not go through (a member's that is refused or fails, or the bot's own that is dropped or discarded) is taken back by a job of its own.

#### Waiting, and what is ending
- [COR-QUE-093] A job may wait for another, on any lane. A post that is waiting steps aside and lets the posts behind it go, and no two kinds of post wait for each other.
- [COR-QUE-094] A post is **still waiting** for a round or a season until it is up, is discarded, is deleted by hand or is no longer needed. Where a specification holds a step back for posts still waiting, the refusal shall name each such post, with its job's number and its notice. An edit, a role and a channel are never among them.
- [COR-QUE-095] While something the league holds is being ended, a change to it shall be refused, saying so, save one whose specification says it may still be made. One the bot asked for is dropped.

#### What does not stop it
- [COR-QUE-042] A change to one of a league's settings shall not stop its lane when it fails. It shall be recorded as a failure naming the kind of fault, and the lane goes on:
  - [COR-QUE-043] a fault in its save, in its check as it comes up to run, or in work the save waits on saves nothing, the member being told so and to ask again;
  - [COR-QUE-044] what such work had changed on Discord is taken back, and what cannot be taken back is told in the reply and the record; and
  - [COR-QUE-045] a fault in work that follows the save leaves the setting saved, and says what was not done.
  - [COR-QUE-046] Posts made again after a setting are a change of the bot's own, and stop the lane as any other, an attendance penalty's recalculation among them [ATT-SET-032].
  - [COR-QUE-047] Switching the results or the signup module off, and switching test mode, are not settings for this purpose.
- [COR-QUE-048] The roles that follow a driver, team or division command's change shall not stop it where Discord refuses to give or take them. The change stands, and its reply and its line in the log channel name each role not given or taken, to be put right by hand.
  - [COR-QUE-049] So it is with the driver role an approved signup gives [SGN-REV-018].
  - [COR-QUE-050] The roles given as placements are confirmed, and those taken as a season ends, do stop it.
  - [COR-QUE-051] The roles an attendance sanction moves are the attendance specification's.
- [COR-QUE-052] The swap of the "driver" and "signup" commands [COR-TST-017] shall not. The reply and the line shall say that they could not be changed and will be put right when the bot next restarts, never that the change is to be run again.
- [COR-QUE-053] Taking down the buttons of a signup shall not [SGN-WIZ-061]. The answer, the fresh panel or the closing stands, and one line names the driver's channel and says that the buttons could not all be removed and that a press of one is refused.
- [COR-QUE-054] Taking the buttons off a private panel shall not. One line names the member and the command, and says the same.

#### Repairs overtake a stop
- [COR-QUE-055] A setting that repairs the bot shall run past a stopped job at the head of the league's lane: the four settings of the bot, the hub channel, the signup channel, and each of a division's channels.
  - [COR-QUE-056] The stopped job stays stopped, and every other change still waits behind it. The lane still carries out one change at a time.
  - [COR-QUE-057] Asked while the lane is not stopped, such a setting waits its turn like any other.
  - [COR-QUE-058] What follows it as a change of its own, such as the hub's panel posted again, waits behind the stop.

### Clearing a stop
- [COR-QUE-059] The bot shall try a stuck job again one minute after it first failed and then every five minutes, for as long as it is needed, and at once when it starts again. A job stuck on a fault of the bot's own shall be tried once more, a minute after, and then only when the bot starts again. A turn of a conversation that has since ended gets no try of the bot's own [COR-QUE-024]. Where the bot can see that what the league must fix still stands, it shall send nothing. A stuck post shall be tried at once too when a change saves what it needs, such as another channel for it.
  - [COR-QUE-088] A notice posted once the bot has stopped trying shall not promise that it will.
- [COR-QUE-060] A league manager or a league admin may press **Retry** on its notice at any time.
- [COR-QUE-061] A league admin may press **Discard** on its notice, which drops that one job. The request's later jobs shall run on, each judging whether it is still due, and the request's outcome shall say what was not done. The notice of a failed edit offers Retry alone.
  - [COR-QUE-062] Where a change's check failed before it started, Discard shall drop the whole change, unless its first job is one that may not be discarded.
  - [COR-QUE-063] Where that change is a confirmation of placements whose member can no longer be told, the channel the review was read in shall be told that nothing was confirmed.
  - [COR-QUE-064] A discarded job that a results review stands on has the review asked for again at once [RES-REV-019, RES-REV-069, RES-REV-093, RES-REV-123, RES-REV-130].
- [COR-QUE-065] A stop shall clear by itself where its job is found no longer due, or its request is refused at its check.
- [COR-QUE-066] A press by a member who may not make it, on a notice whose job no longer stops the lane, or while the job is being tried, shall be refused and recorded, the last saying to press again once the try has ended.

#### What may not be discarded
- [COR-QUE-067] A job whose loss could stop a season from being started or completed, or would leave the league no way to put it right, shall not be discarded.
  - [COR-QUE-068] Discard on one shall be refused and recorded, saying what would follow without it, and to put right what stopped it and press Retry. The job stays stopped.
  - [COR-QUE-087] The notice of its stop, and every line posted of it after, shall say that it cannot be discarded and what would follow without it, and offer Retry alone in its words.
- [COR-QUE-069] Core's own are these. Each module's specification names its own.

| Job | Without it |
|---|---|
| Arming a season's timed work, once its placements are first confirmed | no round of the season would ever run |
| Arming an amended round's timed work | the round would never run |
| Saving the cancellation of a round, a division or a season, its timed work being already removed | the round would neither be cancelled nor ever run |
| Forgetting a review that was taken down | the next restart would tell its reviewer that it had expired |
| Saving the new lineup of a round moved ahead after it started [COR-AMD-034], or keeping in it the drivers of a session saved after | the round's results would be judged by the wrong seats |

- [COR-QUE-070] The modules' are named at [RES-SUB-010], [RES-SUB-055] and [RES-REV-022], [ATT-CAL-051], [ATT-RSV-004] and [ATT-RSV-009], and [SGN-WIZ-064] and [SGN-END-034].
- [COR-QUE-071] Arming a round's timed work again [COR-REA-011] may be discarded, since the command puts right what that leaves.

#### The notice of a stop
- [COR-QUE-072] Each problem shall have one notice in the log channel: one for the stuck post of a lane, one for the failed edits of a channel, and one for each other job. It names the job by its number, what it was, the request, who asked, the kind of fault, what puts it right, what waits for it, what the bot does next, and the channel where the lane is a conversation's. It has the Retry and Discard buttons, save that of a failed edit [COR-QUE-061]. It is changed only where the reason or what waits changes. A temporary fault is given a notice only if the second try fails too.
  - [COR-QUE-073] The kind of fault is in plain words, never the exception's type or message: that the bot could not read or write its database, that Discord refused or failed a request, that Discord could not be reached or did not answer, that the bot hit an internal fault, or the reason the job gave. It may name the permission missing, the channel and what puts it right.
  - [COR-QUE-089] Where the job was to post a picture that could not be drawn, the notice, and the record of a Retry that fails, shall also say why in plain words, with what to correct or whose the fault is save where a season's cancellation posted it, and, where a text was sent in its place, whether that was refused too, was not confirmed by Discord or could not be recorded. Where it was the picture Discord did not take, they shall say so, and that a further try posts the text or, where none is to be tried, draws the picture again; or, once the text has been sent, what became of that.
  - [COR-QUE-103] Where the text of a forecast or a mystery round's notice, posted in the same try as its picture [WTH-PST-027], failed too, the notice shall say that neither went up and that the next try may be a picture again.
- [COR-QUE-074] The league admin role shall be mentioned once for each problem: at once where it is for the league to fix or the bot's own fault, and where it is temporary after an hour, on a new notice that takes the old one's place. A conversation's notice mentions it only where no other conversation's stands. The lines that follow a notice mention nobody, and a restart mentions nobody again.
- [COR-QUE-075] A notice the log channel cannot take shall be kept and posted again, mentioning the role once, and the member warned as for any line.
- [COR-QUE-076] A later try of the bot's own that fails shall write no line in the log channel. A Retry that fails shall be recorded, naming who pressed it.
- [COR-QUE-077] A stuck job that goes through shall say so in the log channel, as shall a stop that clears of itself, and the buttons shall come off. Where no notice was owed, no such line is written.
- [COR-QUE-078] A Discard shall be recorded, naming the admin, the job and what was not done, and shall be audited.

### Posts that stand
- [COR-QUE-079] A post that takes the place of an earlier one, such as a calendar, a lineup, a results table or a forecast, shall be posted first, and the message it replaces deleted after, as a job of its own.
  - [COR-QUE-080] The earlier message shall be deleted from the channel it was posted in, even after the division's channel for it has changed.
- [COR-QUE-081] One Discord refuses, or whose channel is set and no longer on the server, shall be stuck [COR-QUE-030]. A picture that cannot be posted gives way to its text as its owner's specification says.
- [COR-QUE-082] A lineup, an attendance sheet, a forecast or a check-in call that is due and whose channel is not set, whatever asked for it, shall be stuck [COR-QUE-030] until it is set, its notice naming the command that sets it. What a results, a standings or a verdicts channel not set does is the results specification's [RES-OUT-035, RES-VER-015].
- [COR-QUE-083] Where a command makes a change of its own and then asks for such a post, its reply shall say what the command did, and the post shall follow on the queue.
- [COR-QUE-084] A post a league admin discards shall leave the message it would have replaced standing, and a deletion discarded shall leave both, each earlier message named for deletion by hand.
- [COR-QUE-085] A message the bot would delete that was already deleted by hand shall be left gone. One it would edit and finds gone is recorded in the log channel, or posted again where the bot keeps it up to date.
- [COR-QUE-086] While the posts of a season's review, of the first confirmation of its placements, or of an approval in the results flow are being made, a notice saying so shall stand where the person waiting is, and be deleted after the last: in the interaction channel for the first two, and in the round's submission channel for the third. It never stands where the posts go.
- [COR-QUE-096] Where a change is saved and posts follow it, its reply shall say that it is saved and what is being posted, and then that it is posted. Once a stuck post has its notice, the reply shall say that the change is saved, what is not up, why, and what happens next: that it will go up once the fault is fixed, that the bot will keep trying, or that a league manager can press Retry. A post then discarded, or found no longer needed, is said to be so, and not to have been posted. Where the reply can no longer be updated [COR-QUE-008], the log channel alone tells it [COR-QUE-009]. A post waiting behind a stuck one of its lane is said to be waiting, by the number of that job, once the stuck one has its notice. Past three posts the reply counts them, giving a line to no more than three of those not up and counting the rest. A command with a reply of its own keeps it, the line about its posts following beneath.
- [COR-QUE-098] The bot shall compare what the weather module's posts should be with what is up after every change it saves, when something of theirs falls due, as it starts, and when a message or a channel of theirs is deleted, and shall post, edit, move or delete to put any difference right.
- [COR-QUE-099] Such a post that somebody deletes by hand, or with its channel, shall stay deleted until something on it changes that calls for a new post, and the log channel shall say once that it was deleted.
  - [COR-QUE-105] Where somebody deletes one message of such a post that stands in several, the rest shall stay up until the post is replaced or due to come down, and the log channel shall say once that part of it was deleted.
- [COR-QUE-100] Where the bot cannot work out one such post, it shall leave that post as it is, and hold up neither the change nor the other posts. The log channel shall say so once, and again only after it has worked in between or after a restart.
- [COR-QUE-101] Such a post shall move to a new channel without notifying anybody [WTH-SET-012].
- [COR-QUE-102] Where the bot stopped while sending such a post, or did not learn whether Discord took it, it may send it again. Where a second copy may then stand, the log channel shall say so, naming its channel.
- [COR-QUE-104] Where the bot does not know whether Discord took such a post, and sends it no more because it is no longer needed or a league admin discarded it, or sends it to another channel instead, the log channel shall say that it may stand, naming its channel, and that it is to be deleted by hand if it is there.

## Modules
- [COR-MOD-001] Five modules shall be available: signup, results and standings, attendance, weather, and image generation.
  - [COR-MOD-002] Stewarding, statistics and help are intended and not built.
- [COR-MOD-003] "module enable" and "module disable" shall switch one on and off, each a league admin's.
- [COR-MOD-004] Every module shall be off until a league admin first switches it on. A bot with none on holds a calendar and nothing more.
- [COR-MOD-005] What switching a module on requires, what switching it off stops and what it depends upon belong to that module's specification.
  - [COR-MOD-006] Attendance needs the results module [ATT-MOD-007]. No other needs one.

### When one may be switched
- [COR-MOD-007] These are the stages of a season in which each may be switched:

| Module | On | Off |
|---|---|---|
| Signup | with no active season, or in Configuration | the same |
| Any other | until the season's placements are first confirmed | at any time but Pending completion |

- [COR-MOD-008] A switch shall be refused, in this order: where the season's stage does not allow it; where a module it needs is off, naming it; and where the module is already so.
- [COR-MOD-009] The configuration review and the review made before placements are first confirmed shall each show which modules are on and, for each, whether its switch can still change, in the same words.
  - [COR-MOD-010] The review made mid-season confirms no module choice, and shall not list them.
- [COR-MOD-011] A command of a module that is off shall be refused, saying so, save where the module's own specification has it run.

### Switching one on
- [COR-MOD-012] Switching a module off shall keep every setting of it, the channels and roles it names included, and switching it on again shall find them as they stood. Only one never switched on starts from its packaged values.
- [COR-MOD-013] On switching one on, each channel it kept for a division of the live season, and signup's own, shall be checked:
  - [COR-MOD-014] one no longer on the server shall be named in the reply, with the command that sets it again;
  - [COR-MOD-015] one another setting has taken meanwhile shall be cleared from the module and named in the same way; and
  - [COR-MOD-016] one lacking a permission the bot needs there shall keep the module off, the reply naming each such channel and what it lacks, and saying to give the bot them, delete it, or give it to another setting, and switch the module on again.
  - [COR-MOD-017] Of two modules that kept one channel, the first switched on again keeps it.
  - [COR-MOD-018] Where the check cannot be made, the module shall stay off, the member being told to switch it on again.
- [COR-MOD-019] What a module set on the server, and took off as it was switched off, shall be put back after that check and before the module is saved as on.
  - [COR-MOD-020] Where that fails part-way, or the module cannot then be saved, the module shall stay off and what was put back be taken back. What Discord will not take back shall be told in the reply and the log channel: what was left, where, and how to put it right.

### While one is off
- [COR-MOD-021] A module that is off shall produce nothing. The bot shall neither compute, record nor post any of its output, whatever path arrives at it: a timed job, a restart, or a command that amends work arranged while it was on.
  - [COR-MOD-022] The one exception is the note a module's switch-off posts in place of what it leaves standing, silently and once for a division, where its specification says so.
  - [COR-MOD-023] Nothing done meanwhile shall be recorded as that module's work, so that switching it on later does not find its work already done.
- [COR-MOD-024] Switching a module off shall stop its work and no other's. Timed work of a module still on shall go on for every round still to come.
- [COR-MOD-025] Where another module depends upon it, switching it off shall switch that one off too, and that shall be reported.

## When the bot stops
- [COR-RST-001] The bot is a program somebody shall keep running. While it is stopped nothing happens.
- [COR-RST-002] When it starts again it shall catch up with what came due meanwhile. A connection lost and found again is no restart, and catches up nothing.
- [COR-RST-003] A change cut off by the stop shall be finished, from the first step it had not done. No step done is done twice.
- [COR-RST-004] A job stuck when the bot stopped shall be tried at once when it starts again, save a turn of a conversation that has since ended [COR-QUE-024]. Its notice stands as it was, and nobody is mentioned again.
- [COR-RST-005] The catch-up shall end no season that a league admin did not ask to end. A completion, cancellation or abort cut off by the stop is finished as any change is.

### What the catch-up takes up
- [COR-RST-006] Each recovery shall be asked of the change queue, which carries it out, behind whatever was cut off or stopped on its lane.
- [COR-RST-007] The league's own shall be asked first, and then each module's, for those that are on: signup, results, attendance, weather, image. No module's is judged against another's.
- [COR-RST-008] The league's own are these:
  - [COR-RST-009] a season's review left standing is taken down as expired;
  - [COR-RST-010] the hub's panel is brought up to date, and posted again where it was deleted; and
  - [COR-RST-011] each private panel left open is recorded as lapsed [COR-RST-024].
- [COR-RST-012] The modules' are in their specifications: signup's from [SGN-RST-001], results' from [RES-RST-001], attendance's from [ATT-RST-001], weather's from [WTH-RST-001], and image's [IMG-RST-002].
  - [COR-RST-013] A signup channel held for deletion whose 24 hours have passed is deleted even where the signup module is off [SGN-RST-009].
- [COR-RST-014] Every other timer that fell due while the bot was stopped shall run at once, late, and its work judge whether it is still due.
- [COR-RST-015] What is missed is what no timer brings back: a message typed and a button pressed while the bot was stopped, a member who left the server meanwhile, and a daily update of portraits [IMG-POR-026].
- [COR-RST-016] Under test mode it leaves to "test-mode advance" what [COR-TST-040] names, and nothing else.

### While it catches up
- [COR-RST-017] Nothing a member does and nothing that happens on Discord shall change the league until everything that came due has been taken up.
  - [COR-RST-018] A member's request shall be shown by Discord as in progress, and answered, as under way or as refused, once the catch-up has asked for all it takes up. Their change is carried out after every one of those.
  - [COR-RST-019] A change a Discord event asks for shall be queued after them.
  - [COR-RST-020] A command that changes nothing shall still be answered at once, as shall a refusal a command makes before it asks anything of the queue.
  - [COR-RST-021] A command that acts off the queue, and those that must read what the catch-up leaves, among them "attendance sync" and the settings of attendance and signup, shall wait for it to end before they do anything but check who asked.
  - [COR-RST-022] A message typed into a conversation's channel while an earlier one is held shall be turned away as at any other time.
- [COR-RST-023] A step of the catch-up that fails, and a sync of the commands Discord refuses, shall be reported in the log channel [COR-FLT-012], and the others shall carry on.

### Panels left open
- [COR-RST-024] A panel open when the bot stopped shall be recorded as lapsed, naming the member who started it and the command, or the panel as it is named where no command opened it, and saying that it lapsed when the bot stopped.
  - [COR-RST-025] One job of the league's lane shall record them all, before anything a member asks for is taken up.
  - [COR-RST-026] It may be discarded, which leaves them to be recorded at the next start.
- [COR-RST-027] The bot shall note each panel as it opens and as it ends, by a job of the league's lane that is given no acknowledgement and writes no line of its own.
  - [COR-RST-028] One that fails stops the lane, its notice calling it "recording that a confirmation opened" or "recording that a confirmation ended". It may be discarded, losing at most one line of the log.
  - [COR-RST-029] The notice of the second shall say that discarding it may make the next start record the confirmation as lapsed, though it was answered, replaced or closed by a change.

## Packing the bot for another server
- [COR-PAK-001] The bot shall offer two ways to start over: a pack, which readies it to serve the same league from another server, and a factory reset, which returns it to a fresh install.
- [COR-PAK-002] "bot pack" shall be a league admin's. It shall ask first [COR-PAN-015].

### What stands in its way
- [COR-PAK-003] It shall be refused while any lane of the change queue holds a job, queued, running or stopped, the note that its own panel is open and a failed edit of a post apart. A pack ends such an edit.
  - [COR-PAK-004] The refusal shall name the job and its lane, and say to let the queue finish or, for a stopped job, to press Retry or Discard on its notice, and pack again.
- [COR-PAK-005] It shall be refused while the league has a season active. The refusal shall name the season and its stage, and the one command that ends it there: abort in Configuration and Waiting; cancel in Signups and Placements; in the three ongoing states, complete once every round is finished, or cancel; and complete in Pending completion.
  - [COR-PAK-006] A season with no stage, which only a damaged database gives, is told to be ended, with no command named.
- [COR-PAK-007] The queue shall be judged first, and the season not met until it is clear.
- [COR-PAK-008] Both shall be judged when the command is given, again as the button is pressed, and again as the pack is carried out.
- [COR-PAK-009] It shall be allowed while test mode is on.

### What it does
- [COR-PAK-010] It shall keep what belongs to the league: every driver profile with its accounts, history and portrait, those created by test mode among them; every completed and cancelled season; the team list; the points configurations; test mode; and every module setting that is not a channel or a role.
- [COR-PAK-011] It shall clear everything tied to the server:
  - [COR-PAK-012] the four settings, which frees the bot's claim on the server;
  - [COR-PAK-013] the base role and the driver role, the role of every team, the hub channel and the signup channel;
  - [COR-PAK-014] every signup under way, every log line still to be delivered, and every panel noted as open;
  - [COR-PAK-015] the record of which messages the bot posted; and
  - [COR-PAK-016] every piece of timed work but the daily update of portraits and the results module's sweep of lapsed amendments.
- [COR-PAK-017] It shall change nothing on Discord. The bot's messages shall stay on the server it leaves, and their buttons shall be refused from then on.
- [COR-PAK-018] It shall be written to the log channel as it begins, saying that it is under way, and audited with what it clears. Once it is done no log channel remains, so a fault after that point is written to the host's log alone.
- [COR-PAK-019] The reply shall count what was cleared, say what was kept, say that the messages left behind now refuse, and say to run "bot init" on the new server.

## Factory reset
- [COR-FAC-001] "bot factory-reset" shall be the server owner's alone. It may be given from any channel of a server the bot is not refusing, whether or not the bot is established there, and shall ask first [COR-PAN-015].
- [COR-FAC-002] A second one shall be refused while a clean-up is still under way, and so shall "bot init", which shall say to run it again once the clean-up has finished.
- [COR-FAC-003] It is not held by the change queue. What is queued, running or stopped is dropped with the league.

### What it does
- [COR-FAC-004] It shall first back up both the bot's databases on the host, never replacing an earlier backup.
  - [COR-FAC-005] Where the backup cannot be taken it shall go no further, and nothing is erased. That shall be recorded as a failure, as [COR-FLT-004] has it, and the reply shall say that nothing was erased.
  - [COR-FAC-006] Restoring one is the host's task and not a command's.
- [COR-FAC-007] It shall then erase the league. The bot shall hold only the packaged circuits and the Reserve team, no timed work, nothing in memory, and no claim upon any server.
- [COR-FAC-008] The reply shall name the backups and say that the clean-up is under way. Where test mode was on, it shall say that the bot is to be restarted before the "driver" and "signup" commands show correctly.

### The clean-up
- [COR-FAC-009] It shall then clean the server it was given upon, and no other:
  - [COR-FAC-010] it shall delete the channels the bot created there for signups, submissions and amendments; and
  - [COR-FAC-011] it shall delete the bot's own messages in every channel it posts to or reads from, in any season, save the line of [COR-FAC-013]. A message of anybody else shall never be deleted.
- [COR-FAC-012] A channel that cannot be cleaned shall be reported and passed over, and the clean-up shall carry on.
- [COR-FAC-013] However it ends, one line shall be posted in the log channel, naming the server owner who ran it, what was erased and how the clean-up ended. It shall be the one message the clean-up leaves. One that cannot be posted shall be written to the host's log.
- [COR-FAC-014] One cut off by the bot stopping is not taken up again. What it had left stays on the server, for the owner to delete by hand.

### Telling the owner
- [COR-FAC-015] Its progress shall be reported to the server owner in a direct message, edited as it goes and naming each channel before it is worked.
- [COR-FAC-016] However it ends, its closing report shall be sent as a new direct message, and the progress message deleted.
  - [COR-FAC-017] Where Discord refuses the new message, the report shall be edited into the progress message, which is kept.
  - [COR-FAC-018] A progress message that cannot be deleted shall be left.
- [COR-FAC-019] Where the owner cannot be sent a message, both shall go to the host's log alone.

## The life of a season
- [COR-SEA-001] A season shall stand in one of ten stages:
  - [COR-SEA-002] **Configuration**, while the league settles what the season is to be;
  - [COR-SEA-003] **Waiting**, while the season waits for its signup window to open;
  - [COR-SEA-004] **Signups**, while that window is open;
  - [COR-SEA-005] **Placements**, while the season is built and its drivers are placed;
  - [COR-SEA-006] **Ongoing**, while it is being raced;
  - [COR-SEA-007] **Ongoing, signups open**, while it is being raced and a signup window is open;
  - [COR-SEA-008] **Ongoing, placements**, while it is being raced and the drivers of that window are placed;
  - [COR-SEA-009] **Pending completion**, once every one of its divisions is finished or cancelled;
  - [COR-SEA-010] **Completed**, once it has been completed; and
  - [COR-SEA-011] **Cancelled**, where it was abandoned once it was being raced.
- [COR-SEA-012] Ongoing, Ongoing, signups open and Ongoing, placements are **the three ongoing states**.
- [COR-SEA-013] A signup is **unsettled** while its driver is Unassigned, Pending Admin Approval, Awaiting Correction Parameter or Pending Driver Correction.
- [COR-SEA-014] A season is **active** from the moment it is set up until its completion or cancellation has finished, or until it is aborted or cancelled before it is raced. A server shall hold at most one.
- [COR-SEA-015] A season is **raced**, or being raced, from the first confirmation of its placements.

### How it moves
- [COR-SEA-016] These moves and no others shall be made:

| From | To | When |
|---|---|---|
| Configuration | Waiting | the configuration is confirmed, the signup module being on |
| Configuration | Placements | the configuration is confirmed, the signup module being off |
| Waiting | Signups | the signup window opens |
| Signups | Placements | the window closes |
| Placements | Ongoing | the placements are confirmed |
| Ongoing | Ongoing, signups open | a signup window opens |
| Ongoing, signups open | Ongoing, placements | the window closes with a signup unsettled |
| Ongoing, signups open | Ongoing | the window closes with none unsettled |
| Ongoing, placements | Ongoing | the placements are confirmed |
| any of the three ongoing states | Pending completion | every division is finished or cancelled [COR-END-001] |
| any of the three ongoing states | Cancelled | the season is cancelled |
| Pending completion | Completed | the season is completed |
| Configuration, Waiting | deleted | the season is aborted |
| Signups, Placements | deleted | the season is cancelled |

- [COR-SEA-017] A season run in test mode moves as any other does.
- [COR-SEA-018] The configuration being confirmed is what leaves Configuration; the window opening, Waiting; and its closing, by command or at its close time, Signups. What the close does to the drivers still signing up is the signup specification's [SGN-WIN-045].
- [COR-SEA-019] Ongoing follows upon the placements being confirmed, whether from Placements or from Ongoing, placements, and a signup window opens from Ongoing alone among the ongoing states.
- [COR-SEA-020] A season reaches Completed and Cancelled only from a stage it was raced in. One aborted, or cancelled before it is raced, is deleted and reaches neither.
- [COR-SEA-021] No season shall be completed of its own accord. A league admin shall complete it.
- [COR-SEA-022] A completed or cancelled season shall never change. Every command that would change one shall be refused.

### Its number and its edition
- [COR-SEA-023] A season shall carry a number, one higher than the highest held by any season whose placements have been confirmed. It is the one shown in everything the bot posts.
  - [COR-SEA-024] It is provisional until the season's placements are first confirmed. One aborted, or cancelled before it is raced, takes none.
- [COR-SEA-025] A season shall carry the edition of the game it is raced on, named when it is set up.

### What each stage allows
- [COR-SEA-026] These are the acts that depend on the stage of the season. Whatever else a command requires is with that command. "Done" is of a season whose every division is finished or cancelled.

| Act | With no active season | Configuration | Waiting | Signups | Placements | The three ongoing states | Pending completion |
|---|---|---|---|---|---|---|---|
| Set a season up | yes | no | no | no | no | no | no |
| Change the team list | yes | yes | no | no | no | no | no |
| Change a team's role | yes | yes | yes | yes | yes | yes | no |
| Switch test mode | no | yes | no | no | no | no | no |
| Open a signup window | no | no | yes | no | no | in Ongoing alone | no |
| Create, copy, rename, amend or delete a division | no | no | no | no | yes | no | no |
| Replace a division's role no longer on the server | no | no | no | no | yes | yes | no |
| Add, import or delete a round | no | no | no | no | yes | no | no |
| Amend a round | no | no | no | no | yes | yes | no |
| Cancel a round or a division | no | no | no | no | no | yes | no |
| Set a division's channels | no | no | no | no | yes | yes | yes |
| Place, remove, turn down or re-key a driver | no | no | no | no | yes | in Ongoing, placements alone | no |
| Give a committed driver a further seat | no | no | no | no | no | yes | no |
| Move, release or sack a driver | no | no | no | no | no | yes | no |
| Arm timed work again | no | no | no | no | no | yes | yes |
| Abort the season | no | yes | yes | no | no | no | no |
| Cancel the season | no | no | no | yes | yes | yes | no |
| Complete the season | no | no | no | no | no | once it is done | yes |

- [COR-SEA-027] Once placements are first confirmed nothing shall be added to a season and nothing deleted from it.
- [COR-SEA-028] A cancellation is irreversible.

## Configuring a season
- [COR-CFG-001] "season setup" shall begin a season, in Configuration. It is a league manager's, and takes the edition of the game, a whole number from 1 to 9999.
  - [COR-CFG-002] Its start date shall be the date in UTC on which its setup is carried out.
  - [COR-CFG-003] It shall be refused while another season is active: that one is to be completed, cancelled or aborted first.
  - [COR-CFG-004] It shall be recorded by a line in the log channel and an audit entry, naming the season's number and edition.
  - [COR-CFG-005] One whose save a league admin discards begins no season, and the reply shall say so.
- [COR-CFG-006] In Configuration the league shall settle the team list and the team roles, which modules are on and their settings, and whether the season runs in test mode. No division, round or placement shall exist in it.
- [COR-CFG-007] The signup module may be switched and configured only in Configuration, or with no active season, with the exceptions its specification makes [SGN-MOD-006].
- [COR-CFG-008] The settings of every other module may be changed until the season's placements are first confirmed, and after that on the terms its own specification sets. The nationality switch alone is fixed sooner [IMG-SET-062].

### Confirming the configuration
- [COR-CFG-009] The configuration shall be confirmed by the button of the configuration review [COR-REV-010] and by nothing else.
- [COR-CFG-010] Confirming it shall require all that can be judged before the season has divisions:
  - [COR-CFG-011] what the signup module requires, while it is on [SGN-MOD-031];
  - [COR-CFG-012] every team's shorthand and full name to meet the rules of [COR-TEA-015], whether or not the image module is on; and
  - [COR-CFG-013] what each module that is on requires of its configuration alone, as its own specification sets out, and what [COR-CNF-023] has of pictures.
- [COR-CFG-014] It shall fix, for the rest of the season:
  - [COR-CFG-015] the team list;
  - [COR-CFG-016] the edition of the game;
  - [COR-CFG-017] test mode;
  - [COR-CFG-018] the base role and the driver role, save as [COR-ROL-022] has it;
  - [COR-CFG-019] the image module's nationality switch [IMG-SET-062]; and
  - [COR-CFG-020] whether the signup module is on and how it is configured, save its time slots, which are fixed once the season's signups first open [SGN-MOD-037], and a signup channel no longer on the server [SGN-MOD-008].
- [COR-CFG-021] The reply shall say what comes next: opening signups, or building the divisions. A line in the log channel and an audit entry shall record it.
- [COR-CFG-022] One whose save a league admin discards leaves the season in Configuration, to be reviewed again.
- [COR-CFG-023] Every check of [COR-CFG-010] that can change in between shall be made again when placements are first confirmed.

## The reviews
- [COR-REV-001] There are two reviews: "season config-review", run in Configuration alone, and "season placements-review", run in Placements and in Ongoing, placements alone. Each is any league manager's, and shall be refused in any other stage.
- [COR-REV-002] A review shall post its report publicly in the interaction channel, one message to a subsection, and end with a question and the button that confirms it.
  - [COR-REV-003] A subsection holding nothing shall not be posted.
  - [COR-REV-004] One too long for a message shall be divided over as many as it requires.
- [COR-REV-005] Nothing of a review shall notify anybody, save the notice put in its place, which notifies the reviewer.
- [COR-REV-006] It shall be posted on the change queue, in order, each picture in its division's block, after the lines that introduce it and before the finding that concerns it. A stopped queue holds the whole review.
  - [COR-REV-007] Where pictures are drawn, a notice that they are being drawn shall go first and be deleted once the last is up.
- [COR-REV-008] The reviewer's reply shall say that it is under way, and then that it is posted, naming the review and the notices of its pictures [IMG-PST-025].
- [COR-REV-009] The log channel shall record who ran it, once its question is posted.

### The configuration review
- [COR-REV-010] It shall show, in these messages:
  - [COR-REV-011] the season, its number and edition, and whether it runs in test mode; the modules [COR-MOD-009]; the base role and the driver role; and the team list, with each team's role;
  - [COR-REV-012] what each module that is on shows of its configuration: signup, attendance, the points configurations and weather; and
  - [COR-REV-013] the image outputs, or the nationality switch alone where the image module is off [IMG-REP-016].
- [COR-REV-014] Every fault that would prevent the configuration being confirmed shall be named at its end, in public.

### The placements review, before the first confirmation
- [COR-REV-015] It shall show, in this order:
  - [COR-REV-016] the season and the modules [COR-MOD-009], with any team whose names are at fault;
  - [COR-REV-017] the signup, attendance, points and weather configurations and the image outputs, in the same words as the configuration review;
  - [COR-REV-018] each division, highest tier first;
  - [COR-REV-019] every signup still unsettled, each named with where it stands; and
    - [COR-REV-073] One who has left the server shall be said to have left it.
  - [COR-REV-020] the question.
- [COR-REV-021] A division's block shall state its role, its lineup and calendar channels, and the channels of each module that is on, and show its calendar and its lineup as the league will receive them.
  - [COR-REV-022] A module that is off shall show no channel.
  - [COR-REV-023] It shall list every team with the drivers seated in it,
  - [COR-REV-024] and name each racing team that has no role, as a warning that withholds nothing. A Reserve team with none is not named [COR-TEA-053].
- [COR-REV-025] A calendar shall carry the faults of its division's own dates, posted directly after it whether it is drawn or not.
  - [COR-REV-026] They shall be reduced to two at most: the last round whose moment has passed, and the last round holding a moment of a module that has passed, where that is a later round.
  - [COR-REV-027] A round whose moment has passed shall not also be named for the module's moments it missed, nor any earlier round for either.
- [COR-REV-028] The review shall name every fault for which its confirmation would be refused [COR-CNF-002].
  - [COR-REV-029] Each is told privately to the reviewer. The teams' names, the configurations of points, the image outputs, the dates of a calendar and the unsettled signups stand at fault in the report as well.
  - [COR-REV-030] A picture that would not draw is shown as text, the review going on, and is told with what puts it right [IMG-PST-014], and that the review is then to be run again.

### The placements review, mid-season
- [COR-REV-031] Run in Ongoing, placements, it shall begin with its title alone and show, in this order: every division's lineup as it will stand once placements are confirmed, the drivers whose placement confirming will commit, every signup still unsettled [COR-REV-073], and the question.
  - [COR-REV-032] Every division's lineup shall be shown the same way: all drawn, where lineups are posted as pictures, each under a heading naming its division, and all as text where they are not.
  - [COR-REV-033] One that will not draw shall be shown as text and its fault named, and the question asked all the same [COR-CNF-027].
  - [COR-REV-034] A cancelled division shall not be shown.
  - [COR-REV-035] Where no placement is there to confirm it shall say so, and still ask the question where nothing stands in its way, confirming then returning the season to Ongoing.
- [COR-REV-036] It shall show none of the season's configuration, no calendar and no module.
- [COR-REV-037] Its question shall be withheld where anything of [COR-CNF-014] fails, each fault being told privately to the reviewer.

### The question
- [COR-REV-038] The question shall be a message of its own, naming the member who ran the review and who may answer it.
  - [COR-REV-039] It is public, so that a reviewer who may not confirm can put it to a member who may.
- [COR-REV-040] It shall be withheld altogether where the review found anything that would prevent the confirmation.
  - [COR-REV-041] A review whose question is withheld does not expire, and its report stays in the channel.
- [COR-REV-042] Its button shall be pressed only by the member who ran the review or by a league admin. A press by any other shall be refused, saying who may confirm.
- [COR-REV-043] It shall carry no other action. The season is amended by the commands that amend it, and reviewed again.
- [COR-REV-044] It shall stand for five minutes from its posting, whatever is pressed meanwhile.
- [COR-REV-045] What this section says of the button holds for both reviews alike.

### A press
- [COR-REV-046] A press shall be answered at once, privately, Discord showing it as in progress. The refusal, the question of [COR-SAV-026] or the acknowledgement then takes its place.
- [COR-REV-047] It shall be judged in this order:
  - [COR-REV-048] who is pressing;
  - [COR-REV-049] whether the review still stands: one whose five minutes have passed, or that is being taken down, is refused, saying to run it again;
  - [COR-REV-050] whether another press is being worked;
  - [COR-REV-051] whether a confirmation of the same season is in hand, waiting, being carried out or stopped, from this review or another, the job not being named;
  - [COR-REV-052] whether the season has changed [COR-REV-070]; and
  - [COR-REV-053] what the confirmation requires.
- [COR-REV-054] A press refused shall confirm nothing and be recorded, even while the queue is stopped.
- [COR-REV-055] A press that is refused, that is abandoned at the question of [COR-SAV-026], or that fails shall leave the review standing, to be pressed again until its five minutes pass, save as [COR-REV-060] has it.
- [COR-REV-056] While a press is being worked the review shall not expire. Where its five minutes pass meanwhile, it expires once the press has ended, unless the press confirmed it.

### When it comes down
- [COR-REV-057] A review shall be deleted, its question and every message of its report alike:
  - [COR-REV-058] once the queue has accepted the request for the confirmation, whatever then becomes of it;
  - [COR-REV-059] once its five minutes have passed;
  - [COR-REV-072] once its season is aborted or cancelled; or
  - [COR-REV-060] where the season has changed, by the end of a press.
    - [COR-REV-061] A press refused before the season is compared leaves it as it was.
- [COR-REV-062] One that expired or was closed shall have a notice posted in its place, naming the reviewer, saying which and, save where its season has ended, that it must be run again. One closed because the season has changed or ended shall not be said to have expired.
- [COR-REV-063] One standing when the bot stops shall be taken down as expired when it next starts.
- [COR-REV-064] An expiry shall be recorded in the log channel. Where an earlier press failed, the line shall say that it may have been partly done.
- [COR-REV-065] Messages of a review whose deletion a league admin discarded shall be named in the log channel, for deletion by hand.
- [COR-REV-066] The job that forgets a review taken down may not be discarded [COR-QUE-069].

### The evidence it is confirmed upon
- [COR-REV-067] The review shall record the state of the season as its report is computed, when the command is given and not when the queue reaches it.
- [COR-REV-068] The state is the whole of what the report describes: the season and its stage, its divisions, rounds, teams, seats and seated drivers, its unsettled signups, its channels, the modules that are on, whether it runs in test mode, the league's base role and driver role, the team list and each team's role, its points configurations, the configuration of each module, and the template and artwork files its pictures are drawn from.
  - [COR-REV-069] A portrait the bot obtained itself is no change.
- [COR-REV-070] The button shall refuse where that state has changed since, and so shall the confirmation when it is carried out. Either shall name the parts that changed, and confirm nothing. The report read is the report confirmed.
  - [COR-REV-071] A state that cannot be read counts as changed.

## Confirming placements
- [COR-CNF-001] Placements shall be confirmed by the button of the placements review and by no other means. No command shall confirm them.

### What it requires
- [COR-CNF-002] The first confirmation of a season's placements shall require:
  - [COR-CNF-003] that no signup of the season be unsettled;
  - [COR-CNF-054] that the role of every division not cancelled be on the server and one the bot can grant [COR-DIV-026];
  - [COR-CNF-004] the channels of [COR-CNF-015];
  - [COR-CNF-005] every check of [COR-CFG-010], save those on the league's roles, which the configuration fixed;
  - [COR-CNF-006] every team's names to meet the rules of [COR-TEA-015] once more, each at fault being named;
  - [COR-CNF-007] at least one division that is not cancelled;
  - [COR-CNF-008] the tiers of the divisions to run from 1 with no gaps;
  - [COR-CNF-009] at least one round in every division;
  - [COR-CNF-010] no two rounds of one division at the same moment;
  - [COR-CNF-011] no round whose moment has already passed, whatever the modules;
  - [COR-CNF-012] no round with a moment of a module that is on already passed, such as a forecast's or a check-in's; and
  - [COR-CNF-013] whatever each module that is on requires in its own specification.
- [COR-CNF-014] A confirmation made mid-season shall require only that no signup be unsettled, the roles of [COR-CNF-054], the channels of [COR-CNF-015], that no such placement stand in a division that is over [COR-CNF-055], and that a division be left to place drivers into [COR-CNF-045].
- [COR-CNF-015] Every division not cancelled shall have set its lineup channel, its calendar channel and every channel a module that is on requires of it. Each shall be on the server and one the bot can use as [COR-CHN-012] or its module's specification has it.
  - [COR-CNF-016] Each missing shall be named with its division and the command that sets it, and each the bot cannot use with the permissions it lacks there, in Discord's own words.
  - [COR-CNF-017] One Discord refuses to show the bot counts as lacking View Channel. One that cannot be looked up for any other reason shall not be counted missing.
- [COR-CNF-018] A moment falling exactly as the confirmation is made counts as passed.
- [COR-CNF-019] A cancelled round shall be exempt from both rules of dates.
- [COR-CNF-020] The refusal over dates shall name, for each division, the two rounds of [COR-REV-026] and no other, giving for the second the earliest due of its moments that have passed, whichever module's, and when it was due. One refusal answers for every module.
- [COR-CNF-021] A confirmation failing any requirement shall be refused with nothing committed. It may name the first kind of fault alone, the review being what names them all.
- [COR-CNF-022] What can change while it waits on the queue shall be judged again as it is carried out, and each time its save is tried again: the state of the season, its dates, its channels, the roles of its divisions, whether pictures can be drawn, and every refusal of a module. One refused then confirms nothing, is told as any refusal is, and the queue goes on.

### Faults of pictures
- [COR-CNF-023] Until a season's placements have been first confirmed, these withhold both confirmations, each being judged at the review that can judge it: Inkscape absent; a template at fault that an output switched on draws; a folder of artwork that leads outside the bot's own; a missing tier colour; settings of driver portraits under which none would be fetched; a template too small for a division; and a calendar or a lineup of the season that will not draw.
  - [COR-CNF-024] Nothing of an output that is off, nor anything a cancelled division lacks, withholds one. The fault of an output that is off is shown as a warning.
  - [COR-CNF-025] What each fault is, and how it is worded, is the image specification's [IMG-REP-035].
- [COR-CNF-026] A picture the review drew and Discord refused shall be shown as text, and withholds nothing.
- [COR-CNF-027] From the first confirmation on, no fault of a picture, of a template or of the image module's settings shall hold up the season. Neither a later confirmation nor a driver being placed shall be refused for it. It shall be a warning, naming the fault, what will be posted as text and what puts it right.
- [COR-CNF-028] The confirmation shall draw nothing before it is pressed. What it posts is drawn afresh as it is posted, from the season as it then stands.

### What the first confirmation does
- [COR-CNF-029] In one save, all of it or none:
  - [COR-CNF-030] every placement shall be committed;
  - [COR-CNF-031] the sessions of every round shall be created;
  - [COR-CNF-032] the points configurations attached to the season shall be recorded upon it as they stand; and
  - [COR-CNF-033] the season shall take its number and move to Ongoing.
- [COR-CNF-034] Every command shall treat it as ongoing from then on, while the grants and posts below are still under way.
- [COR-CNF-035] These shall follow, each a job of its own, in this order:
  - [COR-CNF-036] the season's timed work armed, the start of every round among it whatever the modules, save as [COR-TST-039] has it;
  - [COR-CNF-037] every placed driver not created by test mode granted their division's role and their team's; and
  - [COR-CNF-038] for each division, by tier, its lineup, its calendar, and its opening standings and attendance sheet as those modules' specifications have them.
- [COR-CNF-039] A driver whose team has no role shall be granted their division's alone.
- [COR-CNF-040] With the signup module off, and a driver role set, they shall be granted the driver role besides.
- [COR-CNF-041] A driver no longer on the server shall be passed over.
- [COR-CNF-042] While the posts are made, a notice shall stand where the review was read, "🎨 Posting lineups, calendars and opening classifications — one moment.", whether or not anything is posted as a picture. It shall be deleted once they are up.
- [COR-CNF-043] A job that fails shall stop the queue and never undo the confirmation. One discarded shall be named in the reply and the log channel, with what puts it right. The arming may not be discarded [COR-QUE-069].
- [COR-CNF-044] The confirmation shall be audited and recorded by one line, naming what was not done.

### What a confirmation mid-season does
- [COR-CNF-045] It shall be refused, as it is pressed and as it is carried out, where every division of the season is finished or cancelled, there being nothing left to place drivers into. The member shall be told so, and that the season's completion winds it down.
- [COR-CNF-055] It shall be refused too while a placement not committed stands in a division that is cancelled or finished, naming the driver, until they are placed elsewhere or unassigned.
- [COR-CNF-046] In one save it shall commit every placement not yet committed and return the season to Ongoing. One refused or discarded at that job commits nothing, the member being told to run the review again.
- [COR-CNF-047] Each driver whose placement it commits, save one created by test mode, shall then be granted their roles, as at the first confirmation, one a job,
  - [COR-CNF-048] one who cannot be fetched for any reason but having left stopping the queue.
- [COR-CNF-049] The lineup of each division holding such a driver shall be posted once, and no other.
- [COR-CNF-050] A job that fails stops the queue and never undoes the confirmation. Any of them may be discarded, and is then named with what puts it right.
- [COR-CNF-051] The reply shall give the number of placements confirmed and, where every lineup owed was posted, say that they were. Neither it nor the notice of [COR-CNF-053] shall suggest that the season had stopped.
- [COR-CNF-052] It shall be audited, and recorded by one line naming the season, the placements confirmed and each job discarded.

### Telling the outcome
- [COR-CNF-053] Where the member's own reply can no longer be updated [COR-QUE-008], the channel the review was read in shall be told how the confirmation ended: confirmed, refused as it came to run and why, or discarded before it began. That notice is a job of the queue.

## A season being raced
- [COR-ONG-001] A signup window opened while a season is raced shall leave the championship as it was: rounds, results, penalties, check-ins, attendance sanctions, sacking, cancelling and the switching off of modules all go on.
- [COR-ONG-002] So shall the placing of its drivers. A driver whose placement is not yet committed shall stand outside the championship until it is: they shall hold no role, appear in no lineup, results or standings, receive no check-in call and accrue no attendance points. A round run meanwhile is run without them.
- [COR-ONG-003] What may be done to a season being raced is at [COR-SEA-026] and, of its modules, at [COR-MOD-007].

### "season status"
- [COR-ONG-004] "season status" shall report the season being raced, from the first confirmation of its placements until it ends. It is a league manager's, private, changes nothing and records nothing. With no season being raced it shall say so.
- [COR-ONG-005] It shall be headed by the season's number, its stage and its start date.
- [COR-ONG-006] It shall name each division's next round: the first by date that is not called off, whose moment is still ahead and whose results have not begun. A division with none shall say so, and a cancelled one shall be marked. The divisions stand in the order they were made.
  - [COR-ONG-007] Under test mode it moves on as "test-mode advance" races the rounds.
- [COR-ONG-008] It shall list every round of each division by its moment, with its number, its track, or "Mystery", and its moment. One called off is listed as called off and carries nothing else.
- [COR-ONG-009] Under every other round, raced or not, it shall carry one line for each module that is on and has work for the round, giving where the round stands in it and each step in order: run, still to run and when, or passed over.
  - [COR-ONG-010] A step of a module that is off, or one the league has switched off, is not reported.
  - [COR-ONG-011] A forecast or a mystery round's notice never posted for a round whose race has been run is passed over, and so is a last notice never posted before its deadline ran.
  - [COR-ONG-012] The results line gives the round's stage (not yet open, results to enter, in reports, in appeals or final) and, once its submission has opened, each of its sessions as in, pending or not held.
  - [COR-ONG-013] With the results module off, a line for the round's start stands in place of the results line.
- [COR-ONG-014] A step still to run shall be given the time its timer is held for, or, for a step of the weather module, the moment it is due. A step of the weather module is never marked as having no timer. One with no timer, that the change queue does not hold either, shall be marked as having none, since it will not happen by itself.
  - [COR-ONG-015] The report shall then end with what puts it right: "round rearm" for the round, or a league admin's "season rearm" for every round, and under test mode "test-mode advance".
  - [COR-ONG-016] In a cancelled division, a round raced before the cancellation keeps its lines. The clean-ups the cancellation carried out read as run and those it removed as passed over, and none is marked as having no timer.
  - [COR-ONG-017] A start left to "test-mode advance" [COR-TST-039] is marked as run by it, and not as having no timer.
- [COR-ONG-018] A long report shall be sent in parts, none parting a round from its steps.

## Ending a season

### Pending completion
- [COR-END-001] A season in any of the three ongoing states shall move to Pending completion as soon as every one of its divisions is finished or cancelled.
  - [COR-END-002] One with a signup window open, or still placing drivers, shall first be wound down:
    - [COR-END-003] its signup window is closed;
    - [COR-END-004] every placement not yet committed is discarded; and
    - [COR-END-005] every driver whose signup is unsettled, or whose placements were all uncommitted, returns to Not Signed Up, losing the driver role where they had it, their signup channel closed.
  - [COR-END-006] The window closes first, then the placements are discarded and the season moved on in one save, and then each driver's channel is closed or role taken, each a job of its own.
  - [COR-END-007] What it discarded shall be recorded in the log channel and audited. A season moved on with nothing to discard is recorded nowhere.
- [COR-END-008] It is the last moment a season's record may change. These may be done with the season and nothing else:
  - [COR-END-009] the results of a round already final may be amended, with everything that follows from it [RES-AMD-001];
  - [COR-END-010] the channels of a division may be set [COR-CHN-020];
  - [COR-END-011] the timed work a finished round still owes may be armed again [COR-REA-004]; and
  - [COR-END-012] the season may be completed.
- [COR-END-013] Every other command that would act upon the season shall be refused, saying why. No module shall be switched off then [COR-MOD-007].
- [COR-END-014] The final classification and the final attendance sheet shall be posted by completing the season and at no earlier moment, so that every correction made in Pending completion reaches them.

### While a season's end is in hand
- [COR-END-015] While a season's completion, cancellation or abort is waiting, being carried out or stopped, every request to end the season, to cancel one of its rounds or divisions, to amend one of its rounds once the season is raced, to amend a round's results, or to arm timed work again shall be refused at once, naming the job and saying to press Retry or Discard on its notice if it has stopped.
  - [COR-END-016] This is judged before the stage of the season.
  - [COR-END-017] A module's specification says which of its own commands are refused with them [SGN-WIN-056].
  - [COR-END-018] A cancellation or an amendment of a round, or a review, already in hand does not refuse the season's end: the queue carries it out first, and the end is judged when its turn comes.

### Completing a season
- [COR-END-019] "season complete" shall be a league admin's, and ask nothing first.
- [COR-END-020] It shall be refused:
  - [COR-END-021] in any stage but Pending completion, save that one whose every division is finished or cancelled is first moved there;
  - [COR-END-022] while a round of the season has its results being amended, naming the round and its channel; and
  - [COR-END-023] while a round is neither final nor cancelled, naming each, up to twenty, by its division and track.
- [COR-END-024] It shall be carried out on the change queue, in this order:
  - [COR-END-025] each division's final standings and final attendance sheet posted, as the modules' specifications have them, a cancelled division having none;
  - [COR-END-026] each driver's division roles, team roles and driver role taken;
  - [COR-END-027] the signup window closed, where one is open;
  - [COR-END-028] under test mode, what the test season has standing taken down [COR-TST-012];
  - [COR-END-029] in one save, a history entry recorded for every division each driver took part in, the driver pass run, test mode switched off, and the season marked completed;
  - [COR-END-030] the "driver" and "signup" commands swapped back, where test mode was on [COR-TST-017];
  - [COR-END-031] the channel closed of each signup the pass ended; and
  - [COR-END-032] the saved state of test mode deleted [COR-SAV-007].
- [COR-END-033] A job that fails shall stop the queue, a final posting among them. Nothing completes a season past a job that has not been cleared.
  - [COR-END-034] One discarded shall be named in the outcome, with what puts it right, and the log line shall say that the completion was incomplete.
  - [COR-END-035] Where the save was discarded nothing of the season's record is written. The outcome shall say so and invite the command again, which posts the final standings and sheets again.
- [COR-END-036] The portrait of each driver the pass deletes is discarded with them [IMG-POR-033].

### The driver pass
- [COR-END-037] The driver pass shall move every driver who is not at Not Signed Up there, ending any signup under way.
- [COR-END-038] It shall then delete every driver at Not Signed Up whose former-driver flag is false, with their placements and history entries. Their signups stay with the season [SGN-DAT-004].
- [COR-END-039] A driver whose flag is true shall be kept, and so shall every driver created by test mode, whatever its flag.

### Cancelling a season
- [COR-END-040] "season cancel" shall be a league admin's, and ask first [COR-PAN-015]. It is for a season that should not go on once its signup window has opened.
- [COR-END-041] It shall be refused in Configuration and Waiting, which "season abort" ends, and in Pending completion, which "season complete" ends.
- [COR-END-042] It shall be refused while any round of the season, in any division, is awaiting results, awaiting report verdicts or awaiting appeal verdicts, naming each such round and what it waits on.
  - [COR-END-043] A round awaiting results with no session entered is cancelled by itself, or has every session entered as not held. One with some entered has the rest entered. One whose results are in is taken through its reports and appeals.
- [COR-END-044] It shall be refused once a division of the season has finished, naming each. The rest are then cancelled one by one with "division cancel", and the season is completed.
- [COR-END-045] It shall be refused while a round of the season has its results being amended, naming the round and its channel.
- [COR-END-046] These shall be judged when the command is given, and again as the cancellation is carried out.

#### Before it is raced
- [COR-END-047] One cancelled in Signups or Placements shall be deleted, exactly as an abort deletes one [COR-END-061]. The reply and the log channel shall say that it was cancelled, and each signup under way ends, its channel deleted 24 hours on.

#### Once it is raced
- [COR-END-048] It shall be carried out on the change queue, in this order:
  - [COR-END-049] all its timed work removed;
  - [COR-END-050] in one save, every placement not yet committed discarded, and every division not yet cancelled cancelled with each of its rounds that is not run;
  - [COR-END-051] the cancellation told to each of those divisions [COR-CAN-025];
  - [COR-END-052] the drivers' roles taken, the signup window closed, and what a test season has standing taken down, as a completion does; and
  - [COR-END-053] in one save, a history entry recorded for every division each driver took part in, marked cancelled, the driver pass run, test mode switched off, and the season marked cancelled, what follows a completion's save following this one, save the last.
- [COR-END-054] No result shall be lost by it: a final round keeps its place and its results.
- [COR-END-055] The first save may not be discarded once the timed work is removed [COR-QUE-069]. One refused there cancels nothing, and has the timed work armed again [COR-REA-012].
  - [COR-END-056] The removal shall fail before it removes any, so that a refusal leaves every round as it stood.
  - [COR-END-057] Where the removal or the last save is discarded, the outcome shall say what was and was not cancelled, and invite the command again.
- [COR-END-058] The saved state of test mode shall be kept.

### Aborting a season
- [COR-END-059] "season abort" shall be a league admin's, ask first [COR-PAN-015], and be refused in any stage but Configuration and Waiting. From the moment signups first open a season is cancelled instead.
  - [COR-END-060] With no season active it shall say that there is none to abort.
- [COR-END-061] It shall delete the season and every record belonging to it, its signups included. The season takes no number and leaves nothing in the archive, and nothing is posted to its divisions' channels.
- [COR-END-062] It shall be carried out on the change queue: the signup window closed and what a test season has standing taken down; then, in one save, the driver pass run with no history recorded, test mode switched off and the season deleted; and then the commands swapped back, and each signup's channel closed or driver role taken.
  - [COR-END-063] A driver created by test mode is kept, at Not Signed Up, with the history it earned in earlier seasons.
  - [COR-END-064] The saved state of test mode shall be kept.
  - [COR-END-065] Where the save is discarded nothing is aborted. The outcome shall say so and invite the command again.

## The archive
- [COR-ARC-001] A completed season, and one cancelled once it was raced, shall be kept for good with everything belonging to it, never changed and never deleted: its divisions, rounds and their amendments, weather, results, standings, placements, points configurations, signups, signup windows and the configuration they were made under, and its record of changes.
- [COR-ARC-002] It shall be the source from which season history and statistics are drawn.
- [COR-ARC-003] A driver has taken part in a division once a placement of theirs in it has been committed, whatever becomes of that placement. One moved, released or sacked was part of every division they held a committed placement in.
- [COR-ARC-004] Each driver the pass keeps shall have a history entry for every division they took part in of a season that has ended, stating the season's number, the division's name and tier, and their final position, points and gap to the winner.
  - [COR-ARC-005] One who took part in two divisions of a season has an entry for each.
  - [COR-ARC-006] The entry shall record whether the division was cancelled.
  - [COR-ARC-007] A driver created by test mode has them as any other, and keeps them once test mode is off.
  - [COR-ARC-008] No command shows them yet.
- [COR-ARC-009] A driver the pass deletes leaves no placement and no history entry.

## Divisions
- [COR-DIV-001] A division shall stand in one of four states: setup until its season's placements are first confirmed; active once they are; finished once every one of its rounds is finished; and cancelled where it was called off.
  - [COR-DIV-002] It finishes by itself as its last round becomes final or cancelled, whichever act settled that round.
- [COR-DIV-003] The rounds, results, standings and attendance of one division shall never be read or changed for another's. What reaches across is the season's or the driver's own: names and tiers, a driver moved or sacked, and the season's end.
- [COR-DIV-004] Divisions shall be shown by ascending tier, tier 1 being the highest, save in "season status".
- [COR-DIV-005] A division shall be named by its name in what the bot shows. A command matches it whatever its capitals.
  - [COR-DIV-006] The "driver" commands and "team lineup" take its tier as well.

### Building them
- [COR-DIV-007] A division may be created, copied, renamed, amended or deleted only while its season is in Placements, save as [COR-DIV-030] has it. Each is a league manager's but the deletion, which is a league admin's. None asks first.
- [COR-DIV-008] "division add" shall create one, taking a name, a role and a tier.
- [COR-DIV-009] Its name shall be unique within its season, whatever its capitals, and shall hold no role mention, "@everyone" or "@here", no emoji, no Discord markup and no mention of a member. A name that breaks this shall be refused, saying which it holds.
  - [COR-DIV-027] It shall be at most 32 characters.
  - [COR-DIV-029] It shall be trimmed, and refused where nothing is left of it.
  - [COR-DIV-028] A number alone shall be refused, being how a tier is named [COR-DIV-006].
- [COR-DIV-010] Its tier shall be 1 or more, and unique within its season. The tiers may stand with gaps while the season is built, and shall have none when its placements are first confirmed [COR-CNF-008].
- [COR-DIV-011] It shall start with every team of the league's list, the Reserve team included, each with its seats empty.
- [COR-DIV-012] "division duplicate" shall create one from another, taking a new name, role and tier, and an offset in days and hours, either of which may be negative. Every round of the source shall be copied with its moment shifted by the offset, and the copies numbered afresh.
  - [COR-DIV-013] A copy with a round in the past shall warn of it and not be refused.
  - [COR-DIV-014] It shall inherit none of the source's channels,
  - [COR-DIV-015] nor any of its drivers.
- [COR-DIV-016] "division rename" shall change its name, and "division amend" any of its name, tier and role, one at least.
  - [COR-DIV-017] Changing a tier moves no other division, so two that are to swap pass through a tier that is free.
- [COR-DIV-018] "division delete" shall remove one with its rounds, sessions, teams and seats. It shall be refused while a driver is placed in it, until every one has been unassigned.
- [COR-DIV-019] The reply to each of these shall list the season's divisions as they then stand, with their tiers and roles.

### Its role
- [COR-DIV-020] Every division shall carry a role, held by its drivers.
  - [COR-DIV-026] It shall be one the bot can grant, on the terms of [COR-ROL-009], and no other division's of its season, naming that division. The roles it is kept apart from are at [COR-ROL-032].
  - [COR-DIV-030] One no longer on the server may be replaced with "division amend" in any of the three ongoing states, for a division not cancelled. The replacement shall be granted to every driver holding a committed seat of the division and not created by test mode, each by a job of its own, one no longer on the server being passed over.
  - [COR-DIV-031] The reply and the log channel shall then name every driver who could not be given it.
- [COR-DIV-021] The bot shall mention it and notify its holders in these posts and in no other:
  - [COR-DIV-022] a forecast of Phases 1 to 3, save as [WTH-PST-002] has it;
  - [COR-DIV-023] the check-in call;
  - [COR-DIV-024] attendance's notice of a division or a season cancelled [ATT-CAN-004]; and
  - [COR-DIV-025] weather's notice that an amended round's forecasts no longer stand, save one moved to another channel [WTH-SET-012] or brought back by a re-arming [WTH-AMD-024].

## Rounds
- [COR-RND-001] A round shall belong to one division, and state a moment, a format and a track.
- [COR-RND-002] Its moment shall be kept in UTC. One given with a time zone shall be converted, save as [COR-RND-038] has it, and one given without read as UTC. Every command that takes one shall read it alike: a date and a time as "2026-06-14T18:00" writes them, a date alone being midnight.
- [COR-RND-003] A round's number shall never be entered. The rounds of a division are numbered from 1 in the order of their moments, and adding, deleting or re-timing one shall renumber the division.
  - [COR-RND-004] Cancelling a round shall renumber nothing. It keeps its place.
- [COR-RND-005] Two rounds of one division shall not be at the same moment. Every command that would make them so shall refuse.
  - [COR-RND-006] A cancelled round holds no moment. Another may be set at the moment it was, and the cancelled one is then numbered first.

### Its states
- [COR-RND-007] A round shall stand in one of six states:
  - [COR-RND-008] **not run**, before its moment has arrived;
  - [COR-RND-009] **awaiting results**, once its moment has passed and its results have not been entered, or are entered and wait for an earlier round of its division;
    - [COR-RND-010] One moved ahead after it started is still awaiting results [COR-AMD-034].
  - [COR-RND-011] **awaiting report verdicts**, once its results are posted and the reports against them are being judged;
  - [COR-RND-012] **awaiting appeal verdicts**, once those verdicts are posted and the appeals against them are being judged;
  - [COR-RND-013] **final**, once the appeal verdicts are posted and the results stand; and
  - [COR-RND-014] **cancelled**, where it was called off, or every session of it was entered as not held.
- [COR-RND-015] A round is **finished** when it is final or cancelled, the two ends of its life.
- [COR-RND-016] In a league that does not run the results module a round shall become final when its moment passes.
- [COR-RND-017] A round awaiting results or verdicts shall become final where the results module is switched off while its season is being raced. What else that destroys is that module's to say [RES-MOD-020].
- [COR-RND-018] A round whose every session is entered as not held shall end cancelled once the last is in, whether on a first submission or a resubmission.
  - [COR-RND-019] Ending it is a job that shall not be discarded [RES-SUB-055]. It shall be audited as cancelled, its division finished and its season moved on where it was the last.
  - [COR-RND-020] It shall be announced as a round called off is, in the same words, by jobs of the change queue, its calendar struck through. Nobody is mentioned.
  - [COR-RND-021] Its call and its forecasts stay until 24 hours after its scheduled start, unless its division or season is cancelled first [ATT-CAN-017, WTH-CAN-014]. Its forecasts come down too as its season is completed [WTH-STD-008].
  - [COR-RND-022] There being no command to reply to, each job discarded shall be named in the log channel alone, with what puts it right.
- [COR-RND-023] Where the results module is on, a round shall keep the lineup it started with, by which its results are judged [RES-CON-008]: each driver who then held a confirmed seat of its division, the Reserve team's included, with the team they held.
  - [COR-RND-024] It is taken as the round starts, or as the seats stand when the queue reaches it. No later change of seat shall alter it, save as [COR-AMD-034] has it.

### Adding and deleting one
- [COR-RND-025] A round may be added, imported or deleted only while its season is in Placements. Adding is a league manager's and deleting a league admin's. Neither asks first.
- [COR-RND-026] "round add" shall add one, taking the division, the format, the moment and the track.
  - [COR-RND-027] The format is typed as its name, whatever its capitals.
  - [COR-RND-028] One in the past is taken. The placements review names it, and the placements cannot be confirmed with it [COR-CNF-011].
- [COR-RND-029] A round of any format but mystery shall name a track the bot knows, and one it does not know shall be refused, naming what was typed.
  - [COR-RND-030] A mystery round shall name none, and one given a track shall be refused.
- [COR-RND-031] One that would give its division more rounds than its calendar can draw shall be refused, while that output is on and its template can be used, naming the ways out: a larger template, or the output switched off.
  - [COR-RND-032] An import is measured as a whole and not round by round.
- [COR-RND-033] "round delete" shall remove one from its division and renumber the rest.
- [COR-RND-034] The reply to each shall list the division's rounds as they then stand: number, format, track and moment.

### Importing many
- [COR-RND-035] "round add-bulk" shall add many rounds to one division, from a list written one round to a line as "datetime, format, track", the moment read as [COR-RND-002] has it.
- [COR-RND-036] "round add-xml" shall add rounds to several divisions, from a calendar written as XML.
  - [COR-RND-037] It holds one or more divisions, each carrying its name as an attribute and holding one or more rounds, each stating a datetime, a timezone, a format and a track. The rounds need not be in order.
  - [COR-RND-038] The datetime shall be stated in the local time of the timezone beside it, named in the IANA form, and converted to UTC upon it. One that carries a zone or an offset of its own shall be refused.
- [COR-RND-039] Both shall add to the rounds a division holds and never replace them.
- [COR-RND-040] Both shall apply every rule that adding one round applies, and refuse the whole import where any round fails one, adding nothing.
  - [COR-RND-041] The faults of what was pasted are named first, all at once, and once there are none, those against the season, all at once. Each names its line or its division.
  - [COR-RND-042] A division named twice, one with no name and one with no round shall be refused as well.

### Formats and sessions
- [COR-RND-043] The sessions of a round follow from its format and from nothing else:
  - [COR-RND-044] Normal: a short qualifying and a long race;
  - [COR-RND-045] Sprint: a sprint qualifying, a sprint race, a feature qualifying and a feature race;
  - [COR-RND-046] Endurance: a full qualifying and a full race; and
  - [COR-RND-047] Mystery: a qualifying and a race, for which results are given as for a normal round.
- [COR-RND-048] A mystery round has no sessions as far as the weather goes. What it receives in place of a forecast is the weather specification's [WTH-MYS-002].

## Amending a round
- [COR-AMD-001] "round amend" shall change a round's track, its moment, its format, or several of them at once. It is a league manager's.
- [COR-AMD-002] An amendment shall be judged and carried out as one change. Where any rule refuses any part of it none of it shall happen, the round stands exactly as it did, and the member shall be told so.
  - [COR-AMD-003] Once placements have been confirmed they are told every rule it broke, a track, a moment or a format that cannot be read being told first and alone.
- [COR-AMD-004] Every rule shall read the round as it will stand once amended: its new moment where one is given, its present one otherwise.
- [COR-AMD-005] One asking only for the values the round already holds shall change nothing, offer no confirmation, and be recorded as changing nothing. A round that may not be amended is refused as such, whatever was asked.
- [COR-AMD-006] One moving a round onto a moment another round of its division holds shall be refused, naming that round.
- [COR-AMD-007] A mystery round's track shall not be amended unless its format is in the same change.
  - [COR-AMD-008] A round made a mystery round loses its track, and is refused one given with it.
  - [COR-AMD-009] One made anything else from a mystery round shall be given a track in the same change.

### While the season is in Placements
- [COR-AMD-010] It shall be carried out at once, asking nothing. A moment already past is taken, as when a round is added [COR-RND-028].

### Once placements have been confirmed
- [COR-AMD-011] It shall ask first, in a private panel [COR-PAN-018] naming each change and what it costs: which forecasts will be withdrawn or will stand [WTH-AMD-018], and what becomes of the check-in call [ATT-CHG-014].
- [COR-AMD-012] A round shall not be amended:
  - [COR-AMD-013] once its results have been entered, since the drivers have reports and appeals to lodge against them;
  - [COR-AMD-014] once it has been cancelled;
  - [COR-AMD-015] while a cancellation of its division or of any round of it is waiting, being carried out or stopped, naming the job; nor
  - [COR-AMD-016] while its season's end is in hand [COR-END-015].
- [COR-AMD-017] A round may be moved to any moment still to come, and never to one already passed, whatever the modules.
  - [COR-AMD-018] Moving a round further out is the league's remedy for a circuit or a format that must be corrected late.
- [COR-AMD-019] Its track and its format shall not be amended once its moment has passed.
- [COR-AMD-020] Nor while a forecast drawn upon them still stands [WTH-AMD-001].
- [COR-AMD-021] One shall be refused too where the attendance specification refuses it for its check-in [ATT-CHG-006].
  - [COR-AMD-022] The check-in then stays as it is.

| The round | Its moment | Its track and its format |
|---|---|---|
| not run | to any moment still to come | while no forecast drawn upon them stands |
| started, no results entered | to any moment still to come | only with its moment moved ahead in the same change |
| results entered, final or cancelled | no | no |

### How it is carried out
- [COR-AMD-023] Its rules shall be judged again as it is confirmed and as it comes up to run. Where the answer has changed it shall be abandoned, the member invited to start again.
- [COR-AMD-024] It shall be carried out on the change queue: the round's timed work removed; the round, its record and the renumbering of its division saved together; its timed work armed again against the round as it then stands; and then each post, a job of its own.
  - [COR-AMD-025] It shall be audited, whatever the modules.
  - [COR-AMD-026] Where the removal or the save is discarded nothing is amended, and the outcome shall say so. Where it was the save, the timed work is armed again as it stood.
  - [COR-AMD-027] The arming may not be discarded [COR-QUE-069]. A round cancelled meanwhile, or whose results were entered, has nothing armed.
- [COR-AMD-028] What a module's share of the timed work becomes is for its specification to say, and a module that is off has none. The round's start shall be armed whatever the modules, save as [COR-TST-039] has it.
- [COR-AMD-029] One that goes through late shall catch up what fell due meanwhile, as a restart does: each module says what of its own is then given, posted late or given up [WTH-AMD-021, ATT-CHG-027]. A round still to be run whose moment has passed has its results submission opened at once, save under test mode.
  - [COR-AMD-030] So it is where its save was discarded or refused and the round is armed again as it stood. A job of that catching up a league admin discards shall be named in the outcome.
  - [COR-AMD-031] Each such job judges again, when it runs, whether it is still due.
  - [COR-AMD-032] Unlike a restart, it posts a late check-in call under test mode too.
- [COR-AMD-033] The division's calendar shall be posted again as the last of its posts [COR-CAL-006].

### A round moved ahead after it started
- [COR-AMD-034] Where a round is moved ahead after it started and before its results are in, its lineup shall be taken again as its new start comes, replacing the first. A driver seated in between may then be entered in its results, and one who lost their seat may not.
  - [COR-AMD-035] Until then the first stands.
  - [COR-AMD-036] A driver entered in a session already accepted keeps their place, under the team they held then, whatever has become of them since, and so does one of a session a restart has cleared.
  - [COR-AMD-037] A session accepted before the new start and saved after it, its points configuration chosen late, keeps its drivers with the teams it was accepted with.
  - [COR-AMD-038] A round whose results are in before its new start keeps the lineup it had.
  - [COR-AMD-039] Taking it again posts nothing and leaves the submission channel as it is.
  - [COR-AMD-040] Where the round's start is left to "test-mode advance" [COR-TST-039], it is taken only when the bot next restarts.

## Cancelling a round or a division
- [COR-CAN-001] "round cancel" shall call off one round, and "division cancel" a division with every round of it still to be run. Each is a league admin's, and asks first [COR-PAN-015].
- [COR-CAN-002] Each shall be allowed only in the three ongoing states.

### When a round may be cancelled
- [COR-CAN-003] A round may be cancelled before its moment and after it, until a session of it has been entered, with results or as not held.
  - [COR-CAN-004] From the moment results are entered the drivers have reports and appeals to lodge against them.
  - [COR-CAN-005] One with some sessions entered as not held has the rest entered, which ends it cancelled [COR-RND-018].
  - [COR-CAN-006] The refusal shall name the round and, while its submission stands open, the channel.
- [COR-CAN-007] Where its submission stands open with nothing entered, the cancellation shall close it and delete its channel [RES-SUB-046], a job of its own, naming the channel for deletion by hand where it is discarded.
- [COR-CAN-008] It shall be refused at once, naming the job, while a cancellation of the round or of its division, or an amendment of a round of its division, is waiting, being carried out or stopped.

### When a division may be cancelled
- [COR-CAN-009] A division shall not be cancelled while any round of it is awaiting results, awaiting report verdicts or awaiting appeal verdicts. The refusal shall name each such round and what it waits on, and the ways out are those of [COR-END-043].
- [COR-CAN-010] Nor while a round of that division has its results being amended, naming the round and its channel. An amendment in another division does not hold it up.
- [COR-CAN-011] Nor once it has finished, holding no round left to call off, nor once it is cancelled.
- [COR-CAN-012] It shall be refused at once, naming the job, while a cancellation of the same division, or an amendment of a round of it, is waiting, being carried out or stopped.
- [COR-CAN-013] Its final rounds keep their place and their results.
- [COR-CAN-014] It shall thereafter count for nothing in the season's tiers, standings and end.

### How it is carried out
- [COR-CAN-015] All of this shall be judged when the command is given, and again as the cancellation is carried out and as its save is made.
- [COR-CAN-016] It shall be carried out on the change queue: the timed work removed; then, in one save, what is cancelled recorded so, its division finished and its season moved on where it was the last; and then the announcement.
  - [COR-CAN-017] The removal shall fail before it removes any, so that a refusal leaves every round as it stood. Where it is discarded nothing is cancelled, and the outcome shall say so and invite the command again.
  - [COR-CAN-018] The save may not be discarded once the timed work is removed [COR-QUE-069].
- [COR-CAN-019] Where a session is entered after the check and before the save, the cancellation of the round, the division or the season shall be refused at its save, nothing being cancelled, and the timed work armed again [COR-REA-012].
  - [COR-CAN-020] A session whose save comes after that of the cancellation saves nothing [RES-SUB-045].
- [COR-CAN-021] Each round and each division cancelled shall be audited.

### Announcing it
- [COR-CAN-022] Core shall post no notice of its own. Telling the drivers that a round, a division or a season is off is the league's to do. What the bot owes them is that no module goes on as though it were not, and that the calendar stops showing it as though it would be run.
- [COR-CAN-023] Each module that is on shall say what the cancellation means for it, in its own channel and its own words, as its specification sets out: attendance [ATT-CAN-002], weather [WTH-CAN-001] and results [RES-OUT-042]. One that is off says nothing.
- [COR-CAN-024] For a division or a season attendance carries the one notification, mentioning the division's role. Every other note is silent.
- [COR-CAN-025] These divisions are told: of a round, its own; of a division's cancellation, that one; and of a season's, each not already cancelled.

#### A round called off
- [COR-CAN-026] A round's notices are given at the moments its own posts would have come: its check-in call; its first forecast, or a mystery round's notice; and its start. Those three events are kept as the rest of its timed work is removed, with the clean-up that takes its notices down.
  - [COR-CAN-027] One whose post is already up, or whose moment has passed, is given at once, on the terms each module sets.
  - [COR-CAN-028] The check-in and forecast notices are taken down 24 hours after the round's scheduled start [ATT-CAN-007, WTH-CAN-012], the forecast notice sooner where the season is completed first.
  - [COR-CAN-029] One whose moment comes with its module off, its season completed or its division cancelled is not posted. One whose moment passed while the bot was stopped is posted late, on the terms each module sets.
  - [COR-CAN-030] One given later that finds no channel set, or that a league admin discards, is named in the log channel alone. Whether it then waits for its channel is the module's to say [WTH-CAN-011].

#### A division or a season cancelled
- [COR-CAN-031] The forecasts and the check-in calls standing in each division told shall be taken down with it, those of a round already raced included, without waiting for the day after [WTH-CAN-015, ATT-CAN-022].
  - [COR-CAN-032] A call left standing because a league admin discarded its take-down when its own round was cancelled is not taken down again.
  - [COR-CAN-037] The check-in and forecast notices still standing of a round called off or not held earlier are taken down with them [ATT-CAN-042, WTH-CAN-018]. The notice of the division or the season stays.
- [COR-CAN-033] A season is announced before its roles are taken and before it is recorded cancelled, the division's role being mentioned.

#### What is posted again
- [COR-CAN-034] In each division told, the attendance sheet [ATT-CAN-029] and the standings [RES-STA-068] shall be posted again and then, last, the calendar [COR-CAL-006], each a job of its own.

#### What is not reached
- [COR-CAN-035] No announcement shall fail the cancellation. A notice, a deletion or a post Discord refuses, or whose channel is no longer on the server, stops the queue until it is retried or discarded, save a note or a deletion of the weather module's, which holds back no more than [WTH-CAN-004] and [WTH-STD-012] say. So does an attendance sheet whose channel is not set [ATT-CAN-035].
- [COR-CAN-036] What was not done shall be named in the reply and in the log channel, or in the log channel alone where it comes after the reply, with what puts it right: a notice's channel never set, with the command that sets it; each job discarded; and a deletion discarded, by what the post was, for deletion by hand.

## Arming a round's timed work again
- [COR-REA-001] A round's timed work, lost to a restore, a fault or a discarded job, may be armed again: by "round rearm", a league manager's, naming a division and a round, or a division alone for every round of it; and by "season rearm", a league admin's, for every round of the season.
- [COR-REA-002] Both shall be allowed in any of the three ongoing states and in Pending completion, under test mode too.
- [COR-REA-003] They shall be refused while the season's end is in hand [COR-END-015], for a season in any other stage, and for a division or a round not found. They shall be judged again as they come to run.
- [COR-REA-004] What each round owes shall be judged as it runs:
  - [COR-REA-005] one still to be run or awaiting its results owes all its timed work;
  - [COR-REA-006] one raced, or that ended cancelled because every session was entered as not held, owes its clean-ups of the day after alone; and
  - [COR-REA-007] one called off owes its notices not yet given, on the terms of [COR-CAN-026], and the clean-up that takes its notices down.
- [COR-REA-008] It shall be carried out on the change queue, each round by a job of its own, its standing timers taken down first, so that none is left and none runs twice. It catches up what fell due meanwhile as an amended round's arming does [COR-AMD-029], and repeats nothing already done.
- [COR-REA-009] It shall be answered once, naming the rounds being armed and those with nothing left. The log channel is told the same, and then once as each round is armed, naming the member, the round and what was armed. Nothing is audited, no configuration being changed.
- [COR-REA-010] A round that owes nothing by the time it runs shall be dropped. So shall one whose season has ended, the log channel being told.
- [COR-REA-011] An arming a league admin discards leaves the timed work as it stands, perhaps with none. The notice of the stop shall say so and name the command to run once the fault is cleared, and the outcome shall say that the round was not armed again.

### After a cancellation refused at its save
- [COR-REA-012] The timed work removed for a cancellation that is then refused shall be armed again as it stood, by the bot itself, each round by a job of its own.
  - [COR-REA-013] It judges what each round owes, and catches up, as [COR-REA-004] and [COR-REA-008] have it.
  - [COR-REA-014] The reply and the log channel shall say that the cancellation was refused and that the timed work is being armed again, naming each round for a division or a season.

## The calendar
- [COR-CAL-001] A division's calendar is the list of its rounds, posted in its calendar channel as text or, where that output is on, as a picture [IMG-CAL-001].
- [COR-CAL-002] As text it shall hold a heading naming the division, and a line for each round in the order of their moments, giving its number, its circuit, or "Mystery", and its moment in each reader's own time zone.
  - [COR-CAL-003] A cancelled round keeps its line, struck through and marked "Cancelled".
  - [COR-CAL-004] It notifies nobody.
- [COR-CAL-005] A calendar channel shall hold one calendar of the division, each replacing the one before [COR-QUE-079].
- [COR-CAL-006] It shall be posted:
  - [COR-CAL-007] when the season's placements are first confirmed;
  - [COR-CAL-008] by "division calendar-sync";
  - [COR-CAL-009] when a round of the division is amended; and
  - [COR-CAL-010] when a round of it is cancelled, by itself or with the division or the season, and when one ends cancelled because no session of it was held.
- [COR-CAL-011] A division whose calendar was never posted is left alone by an amendment and a cancellation.
- [COR-CAL-012] It shall also be posted again, for each division still being raced that has one posted: where it is a picture, when the zone, the clock or the date format the pictures use changes what it holds; and when the calendar output is switched on or off, or the image module is switched off while that output is on.
  - [COR-CAL-013] The command that changed the setting shall say so. Where those to post again cannot be found, the setting stays changed, and the reply shall say to run "division calendar-sync" for each division still being raced.
  - [COR-CAL-014] The calendar of a division cancelled or finished keeps its form until it is posted again on demand.
- [COR-CAL-015] "division calendar-sync" shall post one again on demand, a league manager's, naming the division. A cancelled division's may be, its rounds shown as cancelled.
  - [COR-CAL-016] It shall be refused, in this order: with no season active; before placements are first confirmed; once every division is finished or cancelled; where the division is not found; and where it has no calendar channel, naming the command that sets one.
  - [COR-CAL-017] Where the picture cannot be drawn it shall post nothing and leave what stands, saying what is wrong.
- [COR-CAL-018] On every other occasion a picture that cannot be drawn gives way to the text, the log channel recording it, naming the division, the problem and what puts it right:
  - [COR-CAL-019] to correct the calendar template, then run "division calendar-sync" while the season is still being raced;
  - [COR-CAL-020] where the fault is the bot's, or Inkscape is absent, what [IMG-PST-014] says; and
  - [COR-CAL-021] where a season's cancellation posted it, that nothing does and the text stands.
- [COR-CAL-022] A picture Discord refuses stops the queue, and is tried again as text.
- [COR-CAL-023] One that a league admin discards leaves the calendar before it standing. It shall be named in the reply, or in the log channel where there is no command to reply to, with "division calendar-sync" as what puts it right or, where a season's cancellation posted it, that nothing does.

## Tracks
- [COR-TRK-001] The bot shall ship a fixed list of 28 circuits. A league shall neither add, edit nor remove one.
- [COR-TRK-002] Each shall carry a number, the name of the circuit, the name of its grand prix, its location, its country, and the two parameters that govern the draw of its rain [WTH-DRW-010].
- [COR-TRK-003] A circuit shall be named by its number, by its name, or by the form the suggestions offer, whatever the capitals. Nothing else names one, its grand prix and its country included.
  - [COR-TRK-004] The suggestions match any part of "number – name", 25 being shown at most.
- [COR-TRK-005] "track list" shall list the circuits with their number, their name and their grand prix. It is a league manager's, private, and needs no season.
- [COR-TRK-006] A round shall record the name of its circuit.

## Teams
- [COR-TEA-001] The server shall hold a list of teams. It ships holding the Reserve team alone, and a league builds its own.
- [COR-TEA-002] It shall hold at most 20 teams, the Reserve team not counted. Adding another shall be refused, saying so. A list already longer is left as it is.
- [COR-TEA-003] The teams of a division shall be made from the list when the division is, with the names they hold then, so that a season keeps the names it ran under.
  - [COR-TEA-004] Every division of a season therefore fields the same teams.
- [COR-TEA-005] Every team but Reserve shall hold two seats.
- [COR-TEA-006] Wherever a division's teams or the server's list are shown, they shall stand in alphabetical order of their full names, whatever the capitals, the Reserve team last. The standings and the attendance sheets keep orders of their own.

### The three names
- [COR-TEA-007] A team shall carry a **full name**, a **shorthand** and a **role**, and no name does another's work.
- [COR-TEA-008] The full name is what is shown wherever a team is named to a league: every post, picture, review and list, and the reply and the log line of every command that acts on a team.
- [COR-TEA-009] The shorthand is the only way a team is typed, in a command and in a results submission.
  - [COR-TEA-010] A command that takes a team shall offer the shorthands as they are typed, each with its full name beside it and matching either, in the order of [COR-TEA-006], and send the shorthand.
  - [COR-TEA-011] It is matched whatever its capitals.
  - [COR-TEA-012] It names the team's artwork too [IMG-ART-005].
- [COR-TEA-013] The role is what the team's drivers are granted and what the team is mentioned by. It never names a team where one is typed.
- [COR-TEA-014] Where a team is typed, anything that is not a shorthand shall be refused, saying what it is: a role mention, "@everyone", "@here", a mention of a member, or a Discord ID typed out.

### The rules of the names
- [COR-TEA-015] Both names shall hold only letters, accented ones included, digits, spaces, `_` and `-`, and at least one letter or digit. One refusal covers all of it, quoting the name as typed.
  - [COR-TEA-016] A modifier letter, such as `ʼ`, `ˆ` or `ー`, is no letter here.
  - [COR-TEA-017] A name wrapped in underscores, such as `__GP__` or `_Echo_`, shall be refused as Discord markup.
- [COR-TEA-018] A full name shall be at most 32 characters, and unique across the list whatever its capitals. A letter typed with a combining accent is the same as the accented letter.
  - [COR-TEA-019] It shall not be "Unseated", in any capitals, which is what the standings and the attendance sheet show for a driver with no seat. One that merely holds the word is allowed.
- [COR-TEA-020] A shorthand shall be at most 16 characters, and may begin with a digit.
  - [COR-TEA-021] It shall reduce to a usable filename [IMG-ART-004], whether or not the image module is on: not to nothing, not to `reserve`, and not to the same as another team's.
- [COR-TEA-022] A shorthand shall not be another team's full name, nor a full name another team's shorthand. A team's own two may be the same word. The names are compared trimmed and whatever their capitals, so that `Golf-GP` beside `Golf GP` is allowed. The refusal shall quote the name and say whose it already is.
- [COR-TEA-023] These rules hold across the server for the list, and within a division for the teams of a season.
- [COR-TEA-024] Only the new names shall be judged when a team is changed, so that one named before a rule was made may still be put right.

### Its role
- [COR-TEA-025] A role shall belong to one team only, the Reserve team included. One another team holds shall be refused, naming that team. So shall the league admin role, the manager role, the base role and the driver role [COR-ROL-030].
- [COR-TEA-026] It shall be one the bot can grant. The refusals are those of [COR-ROL-009], made as the role is chosen, that of a role above the bot's saying to move the bot's above it.

### Changing the list
- [COR-TEA-027] A team may be added, removed or renamed only with no active season, or in Configuration.
- [COR-TEA-028] "team add", a league manager's, shall open a form taking a shorthand, a full name and a role.
- [COR-TEA-029] "team remove", a league admin's, shall remove one. The Reserve team shall not be. Nobody loses its role on Discord.
- [COR-TEA-030] "team modify", a league manager's, shall open a form holding what the team holds now: its shorthand, its full name and its role while the list may be changed, and its role alone otherwise.
  - [COR-TEA-031] Submitted as it opened, it shall change nothing.
  - [COR-TEA-032] The role may be changed in any stage but Pending completion, so that one deleted from the server may be put right.
  - [COR-TEA-033] A submission naming what may not be changed then shall be refused as a whole, saying which, nothing being written.
- [COR-TEA-034] Every driver holding a committed seat of the season being raced in a team whose role changes shall lose the former role and be granted the new one, each by a job of its own. One created by test mode holds none and is left alone.
- [COR-TEA-035] The team's results and standings stay with it: every round recorded before a change of name remains the team's.
- [COR-TEA-036] The reply and the log line of a change shall state what it replaced and what it set, "old → new".
  - [COR-TEA-037] The line gives both names, one unchanged as it stands with no arrow, and the role where the change set one. The reply gives only what changed.
  - [COR-TEA-038] A role is written as its name and its mention, as its mention alone where the server no longer has it, as `no role` where the team held none, and alone, with no arrow, where it is the one already held.
  - [COR-TEA-039] What was replaced is what the team held when the change was saved.
  - [COR-TEA-040] Where the shorthand reduces to another filename, the reply shall name the old and the new, so that the league may rename its artwork.
- [COR-TEA-041] Adding, removing and renaming a team, and changing its role, shall each be audited.
- [COR-TEA-042] "team list", a league manager's and private, shall show each team by its full name, its shorthand and its role, or that it has none. A list holding the Reserve team alone reads that no teams are configured.

### The Reserve team
- [COR-TEA-043] The Reserve team shall always exist, in the list and in every division. It shall not be added, renamed or removed, and has no limit of seats.
- [COR-TEA-044] Its role decides whether the league runs with reserves. It is set and cleared with "team modify", whose form for it holds the role alone, an empty field clearing it.
  - [COR-TEA-045] Once placements have been first confirmed a role it holds may only be replaced. A league whose Reserve team has none may still set one.
  - [COR-TEA-046] Clearing it shall be refused while any driver sits in a Reserve team of the season, a placement not yet committed and a driver created by test mode included, naming each.
  - [COR-TEA-047] Clearing it shall be refused while the attendance module is on and its auto-reserve is on, saying to set it to 0 first [ATT-SET-050].
  - [COR-TEA-048] These shall be judged again as the change comes up to run.
  - [COR-TEA-049] The reply and the log line give the role it held, an arrow, and the role it holds or `cleared`.
- [COR-TEA-050] A Reserve team with no role means that the league runs **without reserves**. A role since deleted from the server still counts as held, being something to repair.
  - [COR-TEA-051] No driver shall then be placed in Reserve, whether one by one, by a list or by a move. Each shall be refused, naming the command that sets the role, and the commands that place a driver shall not suggest it. "team modify" still does.
  - [COR-TEA-052] No lineup shall show the Reserve team.
  - [COR-TEA-053] Neither season review shall warn of that alone, the list still showing so [ATT-MOD-045].
  - [COR-TEA-054] What the check-in, auto-reserve, the previews and the signup wizard then do is in the specifications of attendance, image and signup.

## The lineup
- [COR-LIN-001] A division's lineup shows its teams and the drivers in their seats, posted in its lineup channel as text or, where that output is on, as a picture [IMG-LIN-001].
- [COR-LIN-002] As text it shall be headed by the division's name and give one team to a line, in the order of [COR-TEA-006], by its full name and the mentions of its drivers. The Reserve team follows beneath a dividing line, with every driver seated in it.
  - [COR-LIN-003] A team with nobody seated is not listed, nor is a free seat. A division with nobody seated says so.
  - [COR-LIN-004] A driver created by test mode has its test name beside the mention.
  - [COR-LIN-005] It notifies nobody.
- [COR-LIN-006] It shows the drivers whose placement is committed, the placements review apart.
- [COR-LIN-007] It shall be posted:
  - [COR-LIN-008] when the season's placements are first confirmed, for every division;
  - [COR-LIN-009] when placements are confirmed mid-season, for each division that gained a driver;
  - [COR-LIN-010] when a driver is moved, released, sacked or given a further seat, for each division that touches; and
  - [COR-LIN-011] when an attendance sanction moves or removes a driver.
  - [COR-LIN-012] Nothing else posts one, and no command posts one on demand.
- [COR-LIN-013] Each change posts the lineup of each division it touches once, asked of the queue once the change is saved.
- [COR-LIN-014] A lineup channel shall hold one lineup of the division, each replacing the one before [COR-QUE-079].
  - [COR-LIN-015] The last of a season stays where it stands, once its division is finished or cancelled and once the season has ended.
- [COR-LIN-016] A picture that cannot be drawn, or that Discord refuses, gives way to the text in the same try, the log channel recording it, naming the division, the problem and what puts it right: to correct the lineup template, the picture then being posted with the next change to the division's drivers; where Discord refused it, that next change alone; or, where the fault is the bot's or Inkscape is absent, what [IMG-PST-014] says.
- [COR-LIN-017] One that a league admin discards shall be named with what puts it right: that it is posted with the next change to the division's drivers.

### "team lineup"
- [COR-LIN-018] "team lineup" shall show the lineup of one division, or of every division by tier where none is named. It is a league manager's, changes nothing and records nothing but what its pictures were drawn without [IMG-PST-021], and replaces nothing in a lineup channel.
- [COR-LIN-019] It shall be refused while no season is being raced, Pending completion apart.
- [COR-LIN-020] It shows them to the member alone, or to the channel where its "public" option says so. A refusal is told to the member alone whatever it says. What a picture was drawn without is not told in the reply, only recorded [COR-LIN-018].
- [COR-LIN-021] Where lineups are posted as pictures it shall draw one for each division, ten at most to a message. Where one cannot be drawn none shall be shown, and that division named.
- [COR-LIN-022] Where the reply was to be public, its acknowledgement in the channel is deleted before the refusal. Where Discord refuses that, the channel is shown "The lineup could not be shown" and nothing of the problem.
- [COR-LIN-023] Where Discord refuses a later message of several, those sent stay and the member alone is told.
- [COR-LIN-024] As text it gives each division's teams, and under each its seats by number with the driver's display name, or "(empty)". Of the Reserve team it gives the seats taken alone.

## Drivers
- [COR-DRV-001] A driver profile shall be held for the server, not for a season, and belong to one person. A person shall hold at most one.
- [COR-DRV-002] It shall hold the driver's state, a former-driver flag, their accounts [COR-ACC-001] and their nationality.
- [COR-DRV-003] A member with no profile shall be treated as Not Signed Up.
- [COR-DRV-004] It shall be kept where the member leaves the server.

### Nationality
- [COR-DRV-006] A driver shall hold one nationality, or none, and every picture shall draw the one they hold now.
- [COR-DRV-007] While the signup module is on it is the one their approved signup gave [SGN-REV-019].
- [COR-DRV-008] A merge of two drivers keeps the kept driver's, else the other's.
- [COR-DRV-009] "driver nationality" shall set any driver's, or clear it where none is given, while the signup module is off. It is a league manager's, takes a value the signup wizard admits, and runs in any stage of the season.
  - [COR-DRV-010] It shall be refused for a value the bot does not know, naming it; while the signup module is on, saying that the nationality comes from the driver's signup; while the image module's nationality switch is off, naming the switch; and for a member with no profile.
  - [COR-DRV-011] It shall change nothing else, and draw nothing again. It shall be recorded and audited as any change is.

### The states of a driver
- [COR-DRV-012] A driver shall stand in one of seven states:
  - [COR-DRV-013] Not Signed Up: inactive, and able to begin a signup;
  - [COR-DRV-014] Pending Signup Completion: working through their signup;
  - [COR-DRV-015] Pending Admin Approval: their signup awaits a league manager;
  - [COR-DRV-016] Awaiting Correction Parameter: a league manager is choosing which answer is to be given again;
  - [COR-DRV-017] Pending Driver Correction: the driver has been asked for it;
  - [COR-DRV-018] Unassigned: approved, and not yet placed; and
  - [COR-DRV-019] Assigned: placed in at least one team.
- [COR-DRV-020] These moves and no others shall be made:

| From | To |
|---|---|
| Not Signed Up | Pending Signup Completion; with the signup module off, Assigned |
| Pending Signup Completion | Pending Admin Approval; Not Signed Up |
| Pending Admin Approval | Awaiting Correction Parameter; Unassigned; Not Signed Up |
| Awaiting Correction Parameter | Pending Driver Correction; Pending Admin Approval; Not Signed Up |
| Pending Driver Correction | Pending Admin Approval; Not Signed Up |
| Unassigned | Assigned; Not Signed Up |
| Assigned | Unassigned; Not Signed Up |

- [COR-DRV-021] What makes each move of a signup is the signup specification's [SGN-END-048].
- [COR-DRV-022] With the signup module off no driver is Unassigned: one is placed straight from Not Signed Up, a member with no profile being given one by being placed.
- [COR-DRV-023] A driver created by test mode shall come into being Not Signed Up, with no seat and no signup, and reach every other state as any driver does.
- [COR-DRV-024] No driver can be banned. That belongs to the stewarding module, not built.

### The former-driver flag
- [COR-DRV-025] The flag shall be false by default, and set once a driver has raced a round.
  - [COR-DRV-026] They have raced it only once it is final, and only by its final results.
  - [COR-DRV-027] An entry that they did not start does not count.
  - [COR-DRV-028] An amendment of a final round that leaves a driver no longer having raced it shall clear the flag, unless another final round marks them.
- [COR-DRV-029] A driver whose flag is true shall never be deleted. Reaching Not Signed Up clears nothing of their profile or their signups, so that the results they raced for remain theirs.
- [COR-DRV-030] One whose flag is false, and who reaches Not Signed Up by any route, is **pending deletion**.
  - [COR-DRV-031] They are not deleted at once but by the driver pass [COR-END-038], and may sign up again until then.
  - [COR-DRV-032] Every portrait the bot obtained for an account of theirs is discarded with them [IMG-POR-033].

### A member who leaves the server
- [COR-DRV-033] An Unassigned or Assigned driver who leaves the server keeps their state, their seats and their place in the standings, one line of the log channel recording it. What becomes of one still signing up is the signup specification's [SGN-END-001].
  - [COR-DRV-034] A past account leaving changes nothing and is not recorded.
- [COR-DRV-035] One who comes back is as they were. The bot does not give back the roles Discord took from them as they left.

## Placement into a division and team
- [COR-PLC-001] A placement shall be **committed** once placements have been confirmed with it standing, or at once where it is a committed driver's further seat [COR-PLC-013]. A driver who holds one is a **committed driver**; one placed or awaiting a place who holds none is an **uncommitted driver**.
- [COR-PLC-002] No command shall post a lineup or grant a role for a placement that is not committed.
- [COR-PLC-003] A driver's **principal division** is the division of the highest tier in which they hold a full-time seat. One who is full-time in tier 2 and a reserve in tier 1 has tier 2.
  - [COR-PLC-004] One who holds reserve seats alone, or none, has no principal division.
  - [COR-PLC-005] It is read from the seats they hold in a season as they stand, never kept and never set.

### Naming a driver
- [COR-PLC-006] The "driver" commands shall take a member of the server by Discord's own field, save as [COR-ACC-005] has it.
- [COR-PLC-007] One whose current account is no longer on the server shall be refused, naming them, save by "driver reassign", "driver reject", "driver unassign", "driver release" and "driver sack" [COR-ACC-003, COR-ACC-005].

### Placing one
- [COR-PLC-008] "driver assign", a league manager's, shall place a driver, taking the driver, the division and a team of it.
  - [COR-PLC-009] The driver shall be Unassigned or Assigned or, with the signup module off, Not Signed Up or Assigned. They become Assigned.
  - [COR-PLC-010] The season shall be in Placements, or in Ongoing, placements for a driver who is not committed.
  - [COR-PLC-011] A driver shall hold at most one seat in a division, and may hold seats in several.
  - [COR-PLC-012] The team shall have a seat free. The Reserve team always has one, save as [COR-TEA-051] has it.
  - [COR-PLC-039] No driver shall be placed or moved into a division that is cancelled or finished, and the refusal shall say which it is, save by an attendance sanction, which moves them within their division [ATT-SAN-002]. One may be moved or released out of it.
- [COR-PLC-013] A committed driver may be given a further seat, in a division where they hold none, in any of the three ongoing states. It is committed at once: the roles of the division and the team are granted and the division's lineup posted, nothing being taken.
- [COR-PLC-014] One that would carry a division past what its lineup, its attendance sheet or its standings can draw shall be refused, while that output is on and its template can be used. Once placements have been first confirmed it goes through with a warning [COR-CNF-027].
  - [COR-PLC-015] Every seat is measured against the rows of the attendance sheet, those of the Reserve team counted. One in the Reserve team is measured against the lineup's places for reserves as well, and one in any other team against the rows of the drivers' standings, where reserves do not count.

### Placing many
- [COR-PLC-016] "driver assign-bulk", a league manager's, shall place drivers from a pasted list, one to a line, as the driver's mention, the division and the team. Every line is judged as a single placement is, and where any is refused none is placed.
  - [COR-PLC-017] A past account stands for its driver's current one, and only the current one need be on the server.
  - [COR-PLC-018] A line is judged against the lines before it as well: a driver twice in one division, more drivers than a team has seats, and more than a template can draw have the later lines refused.
  - [COR-PLC-019] The list is judged in three passes, each naming every line it refuses with its number and the reason: the lines that cannot be read; the drivers, divisions and teams not found; and then the seats, the states and the rest.
  - [COR-PLC-020] Once the lines are read, the whole list is refused once, naming no line, where the season is in no stage drivers are placed in.
  - [COR-PLC-021] The reply gives how many were placed and how many of them were committed at once.
  - [COR-PLC-022] The roles of those are granted one job to a driver, and the lineup of each division they touch posted once.

### Taking one out
- [COR-PLC-023] "driver unassign", a league manager's, shall remove a driver from a division, in Placements or, for a placement not yet committed, in Ongoing, placements.
  - [COR-PLC-024] One with no other placement returns to Unassigned or, with the signup module off, to Not Signed Up.
- [COR-PLC-025] "driver reject", a league manager's, shall turn down a driver who is Unassigned, in Placements or in Ongoing, placements. They return to Not Signed Up and lose the driver role.
  - [COR-PLC-026] With the signup module off it turns down one who holds only uncommitted placements, removing them. No role is taken, none having been granted.
- [COR-PLC-027] "driver move", a league manager's, shall move a committed driver from their seat in one division to a team of the same division or another, in any of the three ongoing states.
  - [COR-PLC-028] It shall be refused where they already hold a seat in the division moved into, and for the team they already sit in.
  - [COR-PLC-029] The team shall have a seat free, as [COR-PLC-012] has it.
  - [COR-PLC-030] It is one change. The roles of the seat left are taken where no other seat of theirs maps to them, those of the seat taken granted, and the lineup of each division it touches posted once.
  - [COR-PLC-031] Points scored in a division stay there when a driver leaves it.
- [COR-PLC-032] "driver release", a league manager's, shall release a committed driver from one division, while they keep every other seat, in any of the three ongoing states.
  - [COR-PLC-033] It shall be refused for their only committed seat. Sacking or moving applies there.
  - [COR-PLC-034] The division's role is taken, and the team's where no other seat of theirs maps to it. The division's lineup is posted again.
- [COR-PLC-035] "driver sack", a league admin's, shall sack a committed driver in any of the three ongoing states: every seat freed, every division role, team role and the driver role taken, and the driver returned to Not Signed Up.
  - [COR-PLC-036] One who is not committed shall not be sacked: they are unassigned or turned down.
- [COR-PLC-037] None of these commands tells the driver anything.
- [COR-PLC-038] A driver no longer on the server is passed over as roles are given or taken. The reply of the command that acted on them shall say that they have left it.

## A driver's accounts
- [COR-ACC-001] A driver shall own every Discord account they have raced under. One is their **current** account and the others are past ones. Any of them identifies the driver.
- [COR-ACC-002] An account shall belong to one driver.
- [COR-ACC-003] Any account of theirs shall name them wherever a driver is named: a result, a penalty, a pardon, an appeal, an amendment, a command, a check-in. It is read at the moment of use, so that a submission or a review already open when the account changes accepts both.
- [COR-ACC-004] A driver shall be named to every command and form by a mention, and never by a bare identifier.
  - [COR-ACC-005] One created by test mode and, in a form and in "driver reassign", "driver reject", "driver unassign", "driver release" and "driver sack", an account no longer on the server are named by a mention typed as `<@id>`.
  - [COR-ACC-006] Where a form's driver field is typed, the list of drivers being too long to offer, it shall take an account name, a test name or a mention, of any account the driver has held.
- [COR-ACC-007] Nothing the league holds of a driver shall be rewritten when their account changes. A signup, a result, a standing and a history entry each keep the account they were written under.
- [COR-ACC-008] Their results, standings, points and history shall count them once, whichever account each stands under, and whatever is drawn or posted from then on names them by their current one. A message already posted is not rewritten.

### Changing it
- [COR-ACC-009] "driver reassign", a league manager's, shall make another account a driver's current one, the one it replaces joining their past ones.
  - [COR-ACC-010] The driver may be named by any of their accounts, and a past one may be made current again.
- [COR-ACC-011] It shall be allowed only in Placements and in Ongoing, placements.
- [COR-ACC-012] It shall be refused, changing nothing:
  - [COR-ACC-013] where the new account is not a member of the server;
  - [COR-ACC-014] where it would give a driver created by test mode a real account, or a real driver a test one;
  - [COR-ACC-015] where the new account is the driver's current one already;
  - [COR-ACC-016] where it is a past account of another driver;
  - [COR-ACC-017] while either has a signup in progress, saying to finish or withdraw it first; and
  - [COR-ACC-018] where the two cannot be merged [COR-ACC-030].
- [COR-ACC-019] The driver's roles shall belong to their current account: it is given the driver, division and team roles they hold, and the one replaced loses them where it is still on the server. With the signup module off the driver role moves only for a driver with a committed placement.
  - [COR-ACC-020] A role Discord will not move shall be reported, the change of account standing.
- [COR-ACC-021] A signup channel held open shall move to the new account, and still be deleted when it was due.
  - [COR-ACC-022] Where the new account holds one of its own, that one is kept and the other deleted.
  - [COR-ACC-023] Permissions Discord will not set there shall be reported, the change standing.
- [COR-ACC-024] Their portrait is not carried over [IMG-POR-033].
- [COR-ACC-025] The reply shall say whether the driver was given a new account, given back a past one or merged, and list their accounts, their state and whether they are a former driver.
- [COR-ACC-026] A past account shall not sign up [SGN-WIZ-007].
- [COR-ACC-027] Only the current account leaving the server is the driver leaving it.

### Merging two drivers
- [COR-ACC-028] Where the new account is another driver's current one, the two shall be merged into one driver who owns every account of both.
  - [COR-ACC-029] The one with a seat or a signup in the live season is kept, or otherwise the driver named. The other's results, history, seats, attendance and former-driver flag join it.
- [COR-ACC-030] It shall be refused where both hold a seat or a signup in the live season, and where both took part in one division of one season, by a confirmed seat or by results.
  - [COR-ACC-031] The same division by name in different seasons, and different divisions of one season, are no obstacle.
- [COR-ACC-032] An account with no profile but results or standings of its own is held to the same rule, and otherwise its records become the driver's.

## Test mode
- [COR-TST-001] Test mode lets a season be rehearsed, the bot being driven almost entirely by time. [Testing with test mode](../how-to/test-mode.md) says how to use it.
- [COR-TST-002] It shall be a state of the server, kept across a restart, chosen for a season and holding until that season ends.
- [COR-TST-003] Every "test-mode" command shall be a league admin's, and every one but the toggle shall be refused while test mode is off, judged at the moment it is given.
- [COR-TST-004] The toggle and the roster commands that change something shall each be a change on the change queue, recorded in the log channel and audited.
  - [COR-TST-005] A fault in the save of one stops the queue until it is retried or discarded. Discarded, nothing is changed, the reply saying so and to run the command again.

### Entering and leaving it
- [COR-TST-006] "test-mode toggle" shall switch it, and only while a season is in Configuration. Confirming the configuration fixes it for the season.
  - [COR-TST-007] It sets the state the member saw to its opposite. A second press while the first waits is refused as a repeat, rather than switch it back.
- [COR-TST-008] A server is either running a real league or under test. It shall not be switched on while the server holds a real driver in any state but Not Signed Up, the refusal giving how many.
- [COR-TST-009] Switching it on shall create two ordinary points configurations, "Standard" and "Half Points", and attach them to the season, but only where the server holds none of any name. Both are made or neither, each recorded as one a league made.
  - [COR-TST-010] It shall attach them at no other moment.
- [COR-TST-011] It shall be switched off by the toggle, and as its season is completed, cancelled or aborted.
- [COR-TST-012] As it is switched off, by either way, what the test left standing shall be taken down at once, each deletion a job of the change queue: every forecast and notice of weather, save the note of a cancelled division or season [WTH-TST-008, WTH-CAN-013], and every check-in call and notice of attendance [ATT-TST-029].
- [COR-TST-013] It shall never delete a driver it created. Each is left at Not Signed Up with its history, whether or not it raced, and holds no seat.
  - [COR-TST-014] While test mode is off such a driver takes no part in the league, and appears in no command, list, picture or count. It is usable as before once test mode is on again.
- [COR-TST-015] It shall relax no requirement of confirming placements. A season with a round already past, or with no points configuration attached, is refused as any other.
- [COR-TST-016] While it is on, a real driver shall not be placed, nor a member with no profile, and a real member pressing Sign Up shall be refused [SGN-WIZ-011].

### The commands it swaps
- [COR-TST-017] While test mode is on, the server shall show forms of "driver" and "signup" that act on a driver created by test mode as on a real one, in place of the members' forms, and the members' forms while it is off.
  - [COR-TST-018] The field naming a driver then takes a mention, offering the server's drivers by name as it is typed, in place of Discord's field for a member.
  - [COR-TST-019] "signup start" exists in the test form alone, and is a league admin's. Every other command keeps its tier.
  - [COR-TST-020] A test form given while test mode is off shall be refused.
- [COR-TST-021] They shall be swapped as test mode is switched on or off, by the toggle or at a season's end, and put right by a restart and by `!sync`, by the state held.
  - [COR-TST-022] One Discord refuses is reported as [COR-QUE-052] has it.
- [COR-TST-023] The reply to whatever swaps them shall tell the member to reload Discord before using them, and that a reload clears the replies only they can see. One Discord refused changes nothing and carries no such notice.
  - [COR-TST-024] A restore, a factory reset under test mode, and "bot init" where test mode was kept swap nothing. Their replies say that a restart is required, and to reload Discord after it.
- [COR-TST-025] A restart, or `!sync`, while no server is claimed shall take both off every server the bot is on.

### Advancing
- [COR-TST-026] "test-mode advance" shall run the next event due, at once, in the order the events would have come, without altering the moment any of them is set for.
  - [COR-TST-070] A round's start is taken out of that order: once the steps of the round before it are done, ahead of any step left of a round raced later, though that step be due sooner. Where a clean-up's timer stands, the start of a round raced later than the clean-up's own waits for it.
  - [COR-TST-027] The events are weather's phases and notices, the check-in's call, last notice and deadline, a round's start, and the clean-ups of the day after a round.
  - [COR-TST-028] Only a season in one of the three ongoing states or in Pending completion has any, the last its clean-ups alone.
- [COR-TST-029] The step is asked of the change queue, and the reply says that it is on the queue, or that it was not due where the queue drops it.
  - [COR-TST-030] With the results module off the reply names a round's start and not its submission.
  - [COR-TST-031] It is recorded in the log channel, naming the member, the step, the division and the round.
- [COR-TST-032] A step already run shall be passed over though its timer remains, and the next one due run in its place. It shall never answer that a step already run was not due.
  - [COR-TST-033] A weather step of a round whose race has been run is passed over, and named in the reply every time [WTH-TST-006].
- [COR-TST-034] A round called off is offered the three events it keeps [COR-CAN-026], each while its notice is still owed, and then the taking down of its notices. A weather note a league admin discarded, or whose division has no forecast channel set, is not offered [WTH-TST-007]. The reply names the notice and the channel it goes to.
  - [COR-TST-035] Its own time is not offered where neither a results channel nor a standings channel is set, nor anything of it once its division is cancelled.
- [COR-TST-036] It shall be refused while a round's submission is open and waiting for its results [RES-TST-005].
- [COR-TST-037] With nothing left it shall say so.
- [COR-TST-038] Test mode does not stop the clock. Every timer still runs at its own moment, save as the next two rules have it.
- [COR-TST-039] With the results module on and the weather module off, no round's start is armed under test mode: "test-mode advance" opens each submission in its turn.
- [COR-TST-040] A restart under test mode posts no late call, no late last notice and no late check-in or results notice of a cancelled round, and opens no submission. "test-mode advance" does [ATT-TST-028, RES-TST-004, RES-OUT-048]. The forecasts, a cancelled round's forecast note [WTH-CAN-009], the check-in deadlines and the clean-ups are caught up as at any restart.

### Drivers created by test mode
- [COR-TST-042] Test mode shall provide drivers with no Discord account, so that a division may be filled and raced.
- [COR-TST-043] One is created from a name alone, at Not Signed Up, with no seat, no signup and no nationality. It then signs up, by the wizard answered for it by a league admin or with others by [COR-TST-062], and is placed as any driver is. With the signup module off it is placed straight from Not Signed Up.
- [COR-TST-044] Its identifier shall be drawn from a range above any a real account can hold. One added singly takes the next above the highest held that no signup was ever made under.
  - [COR-TST-072] One too large for the bot to hold shall be refused.
- [COR-TST-045] Its name shall be held to the rules of a division's name [COR-DIV-009, COR-DIV-027, COR-DIV-029].
  - [COR-TST-071] Two shall not share a name.
- [COR-TST-046] It shall never be granted or lose a Discord role.
- [COR-TST-047] Every "driver" command shall act on it as on a real driver, in any stage they allow. A command that names it shall refuse text naming no driver, quoting it.
  - [COR-TST-048] "driver reassign" shall refuse it on either side, and a list of placements names it by mention alone.
  - [COR-TST-049] It is held to what a template can draw as any driver is [COR-PLC-014].
- [COR-TST-050] It shall be named by its test name, never by its identifier: in the reviews, in the list of unassigned signups and its export, and wherever a season's end names it.
  - [COR-TST-051] In the penalty and appeals reviews its test name stands beside its mention, wherever a driver is named. So it does in the log lines that record a review's approval and an amendment's.
  - [COR-TST-052] Its flag, and its name in every list, come as any driver's do: the nationality it holds, and the name of its latest signup where it has none in the season shown.

### Rosters
- [COR-TST-053] The roster commands shall run in any stage of a season, and be refused where the server holds none, save as each says.
- [COR-TST-054] "test-mode roster add" shall create one driver, by name.
- [COR-TST-055] "test-mode roster add-bulk" shall create a whole roster, from comma-separated values, one driver to a line, giving its identifier and its name. A header line shall be accepted and ignored.
  - [COR-TST-056] Each is created with the identifier given. One below the range is refused, its lowest being within it.
  - [COR-TST-057] Two of one identifier, and two of one name, shall be refused.
  - [COR-TST-058] One the server already holds at Not Signed Up, under the same name, is accepted and left as it stands, so that a roster may be pasted again whole. The reply counts those apart from the ones created.
  - [COR-TST-059] A line is refused, saying which it is, where its identifier is held under another name, by a real driver, or by a deleted driver's signup; and where the driver it names has signed up or is placed.
  - [COR-TST-060] Any fault refuses the whole roster, creating nothing. The faults of the text are named first, all at once, and then those against the server, all at once.
  - [COR-TST-061] One whose every driver is already held changes nothing, audits nothing and says so.
- [COR-TST-062] "test-mode roster sign-up-bulk" shall create drivers from such a list, with a nationality or a blank for each, and sign them up and approve them, leaving each Unassigned [SGN-TST-014].
  - [COR-TST-063] It runs only while signups are open and may be given.
  - [COR-TST-064] It is held to the rules of the roster above. A nationality is refused where the bot does not know it, or while the nationality switch is off.
- [COR-TST-065] "test-mode roster remove" shall remove one, naming it by mention, the field offering those test mode created and no other.
  - [COR-TST-066] It shall be refused, naming the first that holds: that it has ever signed up, and is never removed; that it has raced, and is never removed; that it carries the former-driver flag; or that it holds a confirmed seat, where "driver sack" comes first. So shall one whose signup is in progress.
- [COR-TST-067] "test-mode roster clear" shall remove every one seated in a division. It shall be refused as a whole where any of them may not be removed, naming each driver once by the reason.
  - [COR-TST-068] A removal and a clearing judge a placement in the live season alone.
- [COR-TST-069] "test-mode roster list" shall list them, or those of one division, each with its identifier, its state, its nationality and every seat it holds in the live season, each team by its shorthand and its full name.

## Saving a state and returning to it
- [COR-SAV-001] Four commands shall save the state of the bot and return to it: "test-mode backup save", "backup lock", "backup status" and "backup restore".
- [COR-SAV-002] Saving shall copy the league's database and the scheduler's together, replacing what was saved before: both or neither, a save that fails leaving the earlier pair.
  - [COR-SAV-003] Where there is no scheduler's database the state holds none, and none is left beside it.
  - [COR-SAV-030] It shall be refused while any lane of the change queue has a job in hand, waiting or stopped, naming it [COR-SAV-023], a failed edit of a post apart, which the bot makes again after a restore.
- [COR-SAV-004] The lock shall be set and unset by the same command, and record who set it and when. A state locked shall refuse to be saved over.
  - [COR-SAV-005] With nothing saved there is nothing to lock.
- [COR-SAV-006] "test-mode backup status" shall say whether a state is saved, when it was taken, its size, whether it can be read, and whether it is locked, by whom and since when. It records nothing.
- [COR-SAV-007] The saved state shall be deleted when test mode is switched off by the toggle and when a season under test mode is completed, a locked one with it. A season cancelled or aborted leaves it as it stands.

### Restoring
- [COR-SAV-008] Restoring shall ask first [COR-PAN-018].
- [COR-SAV-009] A saved state that cannot be read shall be refused before anything of the live state is disturbed.
- [COR-SAV-010] Restoring shall replace nothing while the bot runs. It prepares the replacement, both databases or neither, and the bot makes it as it next starts, before it opens either. The member shall be told that a restart is required.
  - [COR-SAV-011] A copy of the state replaced shall be kept on the host.
  - [COR-SAV-012] Where the state holds no scheduler's database an empty one is brought back, so that no timer it did not have is left.
  - [COR-SAV-013] A start that finds one of the two without the other, or one it cannot read, shall discard both, replace neither, and record in the host's log and by one line of the log channel that the restore was abandoned and nothing restored.
- [COR-SAV-014] Preparing one shall first stand the bot still: the job in hand finishes, and the rest waits.
  - [COR-SAV-015] Where that job has not finished within a minute, or the preparing fails, nothing is restored and the bot carries on, the member being told.
  - [COR-SAV-016] Where what was prepared cannot be removed after a failure, the bot stays still and the member is told to restart it.
- [COR-SAV-017] From the moment one is confirmed until the restart, the bot shall take nothing. Every command, button and form is refused, saying that a restore is being prepared and to try again in a minute or, once it is prepared, that one is waiting until the bot is restarted. No timed work runs and no change is carried out.
  - [COR-SAV-018] Each refusal is recorded.
  - [COR-SAV-019] What the bot asks of itself meanwhile waits, and is lost at the restart. A message typed keeps its waiting mark and is not acted on.
  - [COR-SAV-020] `!sync` is not refused.

### What a restored state holds
- [COR-SAV-021] It keeps the test mode it was saved with.
- [COR-SAV-022] It keeps the log lines the bot was still to deliver, and not those the saved state held.
- [COR-SAV-023] It brings back no change waiting on the queue,
  - [COR-SAV-024] and no open panel, those open at the restore itself included, none being recorded.
- [COR-SAV-025] It changes nothing on Discord. What was posted, created or granted since the state was saved stays as it is, and the bot no longer knows of it.

### Saving before placements are confirmed
- [COR-SAV-026] Under test mode, the first confirmation of a season's placements shall ask whether the databases are to be saved, once every check has passed and before anything is written.
  - [COR-SAV-027] It offers three answers: to save and confirm, to confirm without saving, and to abandon the confirmation. Each closes the question in place, saying what was answered, and abandoning says that nothing was approved or saved from it.
  - [COR-SAV-028] It stands for what remains of the review's five minutes. Left until then, it says that nothing was approved from it and to run the review again.
  - [COR-SAV-029] A state that cannot be saved shall not refuse the season. The member is told that it was not taken, and the confirmation goes on.

## Clearing the bot's posts
- [COR-PRG-001] "test-mode purge" shall clear the bot's own old messages from the channels it posts to. Outside it, a factory reset, and a change taking down several of its own posts, no command deletes the bot's messages in bulk.
- [COR-PRG-002] It shall delete no message of anybody else, and leave:
  - [COR-PRG-003] every message the bot holds a record of, in any season, whatever the switch of the module that holds it;
  - [COR-PRG-004] every message still carrying a button; and
  - [COR-PRG-005] every message posted once the clearing was confirmed.
- [COR-PRG-006] It shall take the one channel named, which may be any text channel of the server, or else every channel the bot posts to or reads from in any season, the private channels it opened itself apart.
  - [COR-PRG-007] The log channel is never cleared, and naming it shall be refused.
  - [COR-PRG-008] A channel named that is gone, or where the bot lacks View Channel, Read Message History or Manage Messages, shall be refused, naming the channel and the permission. Where none is named, one such is passed over and named.
- [COR-PRG-009] It shall first show, to the member alone, how many messages it would take from each channel, and ask [COR-PAN-018]. With nothing to take it shall say so, ask nothing and record nothing.
  - [COR-PRG-010] The messages are chosen when the clearing's turn comes. One posted after the preview and before the confirmation is taken.
- [COR-PRG-011] Confirmed, it is a change on the change queue, judged again at its turn, one job to a message.
  - [COR-PRG-012] One discarded is left standing, the outcome saying so, and one already deleted by hand is left gone.
  - [COR-PRG-013] Only the same clearing, of the same channel or of none, is refused as a repeat.
- [COR-PRG-014] It shall be recorded by one line, naming the member, how many messages were deleted in each channel, the channels passed over, and how many could not be deleted. It audits nothing.
- [COR-PRG-015] Keeping the messages, and leaving the panel to lapse, shall each be recorded once and delete nothing.
