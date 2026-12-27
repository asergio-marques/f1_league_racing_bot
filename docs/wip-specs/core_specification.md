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
- [COR-SRV-022] Upon any server but its league's, the bot shall refuse every command and act on nothing that happens there. It shall stay in that server rather than leave it.
- [COR-SRV-023] While the bot serves no server, after a pack or before it is first established, it shall take no command but "bot init" and "bot factory-reset", and shall refuse every button and form it has posted, wherever it is pressed, save the panel of that factory reset.

### What the bot needs of the server
- [COR-SRV-024] Beside what each channel asks, the bot needs these permissions of the server itself: Manage Channels, to create and delete the private channels it opens; Manage Roles, to give and take the roles of drivers; and Read Message History and Manage Messages, to find and delete its own posts.
- [COR-SRV-025] Only Manage Roles is checked beforehand, where a role the bot is to grant is set. For want of any other, the work that needs it stops when it is reached, as [COR-QUE-030] has it.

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
- [COR-WHO-020] The owner of the Discord application, whatever their roles, may type `!sync` to send the bot's commands to Discord again. It shall be ignored from anybody else.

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
  - [COR-WHO-030] what a member asked to be shown there, as "team lineup" may be.

### Buttons
- [COR-WHO-031] A tier shall govern the action and not the command alone. A button that offers an action shall ask the tier that action belongs to, which may be higher than that of the command that posted it.
- [COR-WHO-032] A button the bot offers a driver in their own channel shall ask no role, and shall answer that driver alone. The buttons offered there to a league manager ask the manager's tier.
- [COR-WHO-033] A button of the hub's panel shall ask nothing. Whoever can see the hub may press it.
- [COR-WHO-034] A channel the bot opens to the manager role shall be opened to the league admin role on the same terms.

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
- [COR-ROL-009] The driver role shall be one the bot can grant. The command shall refuse, saying why:
  - [COR-ROL-010] `@everyone`;
  - [COR-ROL-011] a role managed by Discord or a bot;
  - [COR-ROL-012] any role, while the bot lacks the permission to manage roles; and
  - [COR-ROL-013] a role at or above the bot's own highest.
- [COR-ROL-014] The base role may be any role, `@everyone` included.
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
  - [COR-CHN-021] A results or standings channel that still stands may not always be moved [RES-CHN-013].
- [COR-CHN-022] A division's channels belong to its season. Once the season has ended they are no longer set, repaired or read as holding a channel.
- [COR-CHN-023] Setting one shall say whether it was set for the first time or moved from another channel.
- [COR-CHN-024] A lineup or a calendar standing in the old channel shall stay there until the next one is posted, which goes to the new channel and takes the old one down.

### How a message is written
- [COR-CHN-025] A list whose items carry a bullet, in any message the bot sends, shall be written as a Discord Markdown list, each item opening with a dash. No bullet character shall be typed.
- [COR-CHN-026] A member's name, whether their display name or their username, shall be written in code wherever the league's members at large cannot read the text: the log channel, a reply seen by one member alone, a channel the bot opens for a review, and a driver's signup channel.
  - [COR-CHN-027] A post or an answer members at large can read shall give it as plain text, as shall a picture, a file, and the choices of a menu or of a command's option.
  - [COR-CHN-028] A text naming only drivers created by test mode may leave their names as plain text.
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
- [COR-LOG-004] Every command, button and form that changes something, or tries to, whoever uses it, shall record every outcome in the log channel: its success, its refusal and its failure and, where it asks for a confirmation, that confirmation cancelled, left to lapse, replaced by a newer one, or closed by a change to what it was drawn from.
- [COR-LOG-005] A view, a list and a preview change nothing and shall record nothing, their refusals included.
  - [COR-LOG-006] A preview's failure is recorded all the same, as any command's is, and what it was drawn without as the image specification says [IMG-LOG-003].

### A line
- [COR-LOG-007] A line shall name the member, the command and its outcome, and state beneath it the values that were set, each in words a league reads, never by a column's name, a stored code or a database id.
  - [COR-LOG-008] A setting that changed shall state beside each value the one it replaced, as "(was …)", or "(was not set)".
  - [COR-LOG-009] A setting found already holding the value asked for shall state that value alone. The member shall be answered that nothing changed, nothing shall be saved, and no entry audited.
- [COR-LOG-010] The member shall be named by their display name on the server, in code, and their mention. One no longer on the server shall be named by their mention alone.
- [COR-LOG-011] A refusal shall be one line naming the member, what was refused and why.
- [COR-LOG-012] A cancel shall name the member who cancelled, and a lapse the member who started what lapsed, each with what became of it and what to do next beneath it.
- [COR-LOG-013] A command that changes nothing because nothing was asked of it, such as a form submitted unchanged, shall record that nothing was changed.
- [COR-LOG-014] A mention written into the log channel shall notify nobody, save the league admin role named in the notice of a stop [COR-QUE-073].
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
- [COR-PAN-002] Once it is answered, cancelled, refused for the state of what it acts on, replaced by a newer one on the same thing, closed by a change to what it was drawn from, or left to lapse, it shall be closed in place: its text replaced by what became of it, with no buttons left, and no message beside it.
- [COR-PAN-003] Only the member who ran the command may press it, save on a review's two clearing panels, which any league manager may. Another's press shall be refused, reading "⛔ Not your action.", and shall leave the panel as it stands.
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
- [COR-PAN-018] Core's other panels are the amendment of a round, "✏️ Amend round 3"; a restore, "♻️ Restore", which closes reading "♻️ Staging the restore…"; and the clearing of the bot's old posts, "🗑️ Delete the old messages". The modules' specifications name their own.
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
- [COR-QUE-002] A **change** is what was asked for; a **job** is one step of it. Each job has a number of its own, never reused, and a restored state and a factory reset carry the numbering on.
- [COR-QUE-003] The jobs stand on **lanes**, each carried out in order, one change at a time.
- [COR-QUE-004] A change cut off by the bot stopping shall be finished when it starts again, as [COR-RST-003] has it.
- [COR-QUE-005] "bot pack", "bot factory-reset" and the "test-mode backup" commands are carried out off the queue. Each has rules of its own on what the queue holds meanwhile [COR-PAK-003] [COR-FAC-003] [COR-SAV-014].

### What the member is told
- [COR-QUE-006] A member's change shall be acknowledged at once as under way, with the number of its first job, and the acknowledgement updated with the outcome once the change is done.
  - [COR-QUE-007] So shall every button press, a conversation's included, privately.
- [COR-QUE-008] An acknowledgement can be updated for fourteen minutes, and not once the bot has restarted.
- [COR-QUE-009] An outcome that comes later shall be recorded in the log channel alone,
  - [COR-QUE-010] save that of a confirmation of placements, which shall then be told in the channel the review was read in [COR-CNF-053].
- [COR-QUE-011] A change that deletes the channel its acknowledgement stood in shall not try to update it. Its outcome, as well as being recorded, shall be told in the interaction channel as one line naming what was done to what and who pressed, nobody being pinged.
- [COR-QUE-012] A request the bot cannot carry out shall be refused at once, saying why.
  - [COR-QUE-013] A check-in answer the lock bars is the exception, acknowledged and then refused [ATT-ANS-014, ATT-ANS-028].
- [COR-QUE-014] Its rules shall be judged again as it comes up to run. One refused then shall be refused as ever, and the lane goes on.
- [COR-QUE-015] A request repeating a change that has not started, with nothing else asked for since on its lane, shall be refused, saying so. So shall one asking for what can be done only once and already has been.
  - [COR-QUE-016] A change meant to be repeated shall not be refused, a calendar or a division's results posted again on demand among them.
  - [COR-QUE-017] Where a specification says a change can be done only once at a time, a press asking for it while it is queued, running or stopped shall be refused, whatever stage it has reached.

### The league's lane and the conversations'
- [COR-QUE-018] There shall be a lane for the league and one for each conversation the bot keeps with members in a channel of its own: a driver's signup channel, a round's submission channel and an amendment. In every specification "the change queue" is the league's lane unless a conversation's is named.
- [COR-QUE-019] Every job a command or a timer starts, and every change of a driver's status, of a season or of anything else the league holds, runs on the league's lane. So does every job of a button that is not an answer in a conversation, the creation of a conversation's channel, and its deletion where a league change ends it.
- [COR-QUE-020] A conversation's lane carries the answers typed or pressed in its channel, what is posted there for them, and its own timers [SGN-WIZ-063, RES-CON-028].
  - [COR-QUE-021] What it hands the league, such as a signup sent for review or an approval, is asked of the league's lane, the member seeing only the mark on their message until that work arrives.
  - [COR-QUE-022] One that ends itself deletes its channel on its own lane.
- [COR-QUE-023] A lane stops alone. A stop of the league's leaves every conversation to carry on, and a conversation's holds only that conversation.
- [COR-QUE-024] A change that ends a conversation, such as a season's end returning a driver mid-signup, shall mark it ended. Its waiting turns are then dropped as no longer due, and one already stopped stays stopped until Retry or Discard finds it so.
  - [COR-QUE-025] A round's cancellation closes its submission: a paste whose turn comes before the channel is deleted is refused there [RES-SUB-044], and one whose turn comes after is dropped.
  - [COR-QUE-026] A conversation's waiting or stopped turns do not hold off a league change that ends it.
- [COR-QUE-027] A message typed into a conversation's channel shall be marked ⏳ at once, and answered when its turn comes.
  - [COR-QUE-028] One typed while an earlier one waits shall be deleted, with a note naming its author, that the earlier one is still waiting and this one was not taken. The note stays.
  - [COR-QUE-029] A timed window runs from when the bot showed the question, so an answer typed in time counts though its turn waits.

### What stops a lane
- [COR-QUE-030] A job that fails, whether because Discord failed or for any other reason, shall stop its lane until it is cleared, and nothing behind it on that lane shall run.
  - [COR-QUE-031] A change asked for meanwhile shall be acknowledged, added to the back of the lane, and told at which job the lane is stopped.
  - [COR-QUE-032] The member whose change stopped shall be told so while their acknowledgement can be updated.
  - [COR-QUE-033] A change the bot asked for whose check refuses it or cannot be made shall stop its lane as a failed job does.
  - [COR-QUE-034] So shall a member's change whose check cannot be made, one of a league's settings apart.
- [COR-QUE-035] Every message the bot posts, edits or deletes is a job of a change, and one that fails shall stop its lane, save:
  - [COR-QUE-036] a line of the log channel [COR-LOG-021];
  - [COR-QUE-037] a reply to a member's command, button or form;
  - [COR-QUE-038] the notice of a stop [COR-QUE-074];
  - [COR-QUE-039] a factory reset's clean-up and its messages; and
  - [COR-QUE-040] the note of [COR-QUE-028] with its deletion, and the mark on a typed message.

#### What does not stop it
- [COR-QUE-041] A change to one of a league's settings shall not stop its lane when it fails. It shall be recorded as a failure naming the kind of fault, and the lane goes on:
  - [COR-QUE-042] a fault in its save, in its check as it comes up to run, or in work the save waits on saves nothing, the member being told so and to ask again;
  - [COR-QUE-043] what such work had changed on Discord is taken back, and what cannot be taken back is told in the reply and the record; and
  - [COR-QUE-044] a fault in work that follows the save leaves the setting saved, and says what was not done.
  - [COR-QUE-045] Posts made again after a setting are a change of the bot's own, and stop the lane as any other, an attendance penalty's recalculation among them [ATT-SET-032].
  - [COR-QUE-046] Switching the results or the signup module off, and switching test mode, are not settings for this purpose.
- [COR-QUE-047] The roles that follow a driver or team command's change shall not stop it where Discord refuses to give or take them. The change stands, and its reply and its line in the log channel name each role not given or taken, to be put right by hand.
  - [COR-QUE-048] So it is with the driver role an approved signup gives [SGN-REV-018].
  - [COR-QUE-049] The roles given as placements are confirmed, and those taken as a season ends, do stop it.
  - [COR-QUE-050] The roles an attendance sanction moves are the attendance specification's.
- [COR-QUE-051] The swap of the "driver" and "signup" commands [COR-TST-017] shall not. The reply and the line shall say that they could not be changed and will be put right when the bot next restarts, never that the change is to be run again.
- [COR-QUE-052] Taking down the buttons of a signup shall not [SGN-END-045]. The answer, the fresh panel or the closing stands, and one line names the driver's channel and says that the buttons could not all be removed and that a press of one is refused.
- [COR-QUE-053] Taking the buttons off a private panel shall not. One line names the member and the command, and says the same.

#### Repairs overtake a stop
- [COR-QUE-054] A setting that repairs the bot shall run past a stopped job at the head of the league's lane: the four settings of the bot, the hub channel, the signup channel, and each of a division's channels.
  - [COR-QUE-055] The stopped job stays stopped, and every other change still waits behind it. The lane still carries out one change at a time.
  - [COR-QUE-056] Asked while the lane is not stopped, such a setting waits its turn like any other.
  - [COR-QUE-057] What follows it as a change of its own, such as the hub's panel posted again, waits behind the stop.

### Clearing a stop
- [COR-QUE-058] The bot shall try a stopped job again 1, 5, 10, 15, 30 and 60 minutes after it first failed. After the last it shall not try on its own, and a line shall say so.
- [COR-QUE-059] A league manager or a league admin may press **Retry** on its notice at any time, the hour having passed or not.
- [COR-QUE-060] A league admin may press **Discard** on its notice, which drops that one job. The request's later jobs shall run on, each judging whether it is still due, and the request's outcome shall say what was not done.
  - [COR-QUE-061] Where a change's check failed before it started, Discard shall drop the whole change, unless its first job is one that may not be discarded.
  - [COR-QUE-062] Where that change is a confirmation of placements whose member can no longer be told, the channel the review was read in shall be told that nothing was confirmed.
  - [COR-QUE-063] A discarded job that a results review stands on has the review asked for again at once [RES-REV-019, RES-REV-093, RES-REV-123, RES-REV-130].
- [COR-QUE-064] A stop shall clear by itself where its job is found no longer due, or its request is refused at its check.
- [COR-QUE-065] A press by a member who may not make it, on a notice whose job no longer stops the lane, or while the job is being tried, shall be refused and recorded, the last saying to press again once the try has ended.

#### What may not be discarded
- [COR-QUE-066] A job whose loss could stop a season from being started or completed, or would leave the league no way to put it right, shall not be discarded.
  - [COR-QUE-067] Discard on one shall be refused and recorded, saying what would follow without it, and to put right what stopped it and press Retry. The job stays stopped.
- [COR-QUE-068] Core's own are these. Each module's specification names its own.

| Job | Without it |
|---|---|
| Arming a season's timed work, once its placements are first confirmed | no round of the season would ever run |
| Arming an amended round's timed work | the round would never run |
| Saving the cancellation of a round, a division or a season, its timed work being already removed | the round would neither be cancelled nor ever run |
| Forgetting a review that was taken down | the next restart would tell its reviewer that it had expired |

- [COR-QUE-069] The modules' are named at [RES-SUB-010], [RES-SUB-055] and [RES-REV-022], [ATT-CAL-051], [ATT-RSV-004] and [ATT-RSV-009], and [SGN-WIZ-064] and [SGN-END-034].
- [COR-QUE-070] Arming a round's timed work again [COR-REA-011] may be discarded, since the command puts right what that leaves.

#### The notice of a stop
- [COR-QUE-071] A stop shall be recorded in one message in the log channel, with the Retry and Discard buttons, naming the job by its number, what it was, the request, who asked, the kind of fault, and the channel where the lane is a conversation's.
  - [COR-QUE-072] The kind of fault is in plain words, never the exception's type or message: that the bot could not read or write its database, that Discord refused or failed a request, that the bot hit an internal fault, or the reason the job gave.
- [COR-QUE-073] The notice of a stop of the league's lane shall mention the league admin role. So shall a conversation's, where no other conversation's stands. The lines that follow it mention nobody.
- [COR-QUE-074] A notice the log channel cannot take shall be kept and posted again, mentioning the role once, and the member warned as for any line.
- [COR-QUE-075] A later try of the bot's own that fails shall write no line, save the last. A Retry that fails shall be recorded, naming who pressed it.
- [COR-QUE-076] A stopped job that goes through shall say so in the log channel, as shall a stop that clears of itself, and the buttons shall come off.
- [COR-QUE-077] A Discard shall be recorded, naming the admin, the job and what was not done, and shall be audited.

### Posts that stand
- [COR-QUE-078] A post that takes the place of an earlier one, such as a calendar, a lineup, a results table or a forecast, shall be posted first, and the message it replaces deleted after, as a job of its own.
  - [COR-QUE-079] The earlier message shall be deleted from the channel it was posted in, even after the division's channel for it has changed.
- [COR-QUE-080] One Discord refuses, or whose channel is set and no longer on the server, shall stop the lane. A picture refused gives way to its text as its owner's specification says.
- [COR-QUE-081] One asked for by a timer, a review, an approval, an amendment or a season's end, whose channel is not set, shall stop the lane, naming the command that sets it.
- [COR-QUE-082] Where a command makes a change of its own and then asks for such a post, its reply shall say what the command did, and the post shall follow on the queue.
- [COR-QUE-083] A post a league admin discards shall leave the message it would have replaced standing, and a deletion discarded shall leave both, each earlier message named for deletion by hand.
- [COR-QUE-084] A message the bot would delete that was already deleted by hand shall be left gone. One it would edit and finds gone is recorded in the log channel, or posted again where the bot keeps it up to date.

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
- [COR-MOD-009] The configuration review and the review made before placements are first confirmed shall each show which modules are on and, for each, until when it may be switched on and until when off, in the same words.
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
- [COR-RST-004] A job stopped on a failure shall stay stopped, on its own lane. The bot shall make no try of its own: only Retry or Discard shall move it, or Retry alone where it may not be discarded, and a line in the log channel shall say so.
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
- [COR-RST-016] Under test mode, what "test-mode advance" is there to run is left to it [COR-TST-040].

### While it catches up
- [COR-RST-017] Nothing a member does and nothing that happens on Discord shall change the league until everything that came due has been taken up.
  - [COR-RST-018] A member's request shall be shown by Discord as in progress, and answered, as under way or as refused, once the catch-up ends and after every change it made.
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
- [COR-PAK-003] It shall be refused while any lane of the change queue holds a job, queued, running or stopped, the note that its own panel is open apart.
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
  - [COR-FAC-005] Where the backup cannot be taken it shall go no further, and nothing is erased. That shall be recorded in the log channel as a failure, and the reply shall say that nothing was erased.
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
- [COR-SEA-018] The configuration being confirmed is what leaves Configuration; the window opening, Waiting; and its closing, by command or at its close time, Signups. What the close does to the drivers still signing up is the signup specification's [SGN-WIN-048].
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
| Add, import or delete a round | no | no | no | no | yes | no | no |
| Amend a round | no | no | no | no | yes | yes | no |
| Cancel a round or a division | no | no | no | no | no | yes | no |
| Set a division's channels | no | no | no | no | yes | yes | yes |
| Place, remove, turn down or re-key a driver | no | no | no | no | yes | in Ongoing, placements alone | no |
| Give a committed driver a further seat | no | no | no | no | yes | yes | no |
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
  - [COR-REV-020] the question.
- [COR-REV-021] A division's block shall state its role, its lineup and calendar channels, and the channels of each module that is on, and show its calendar and its lineup as the league will receive them.
  - [COR-REV-022] A module that is off shall show no channel.
  - [COR-REV-023] It shall list every team with the drivers seated in it,
  - [COR-REV-024] and name each racing team that has no role, as a warning that withholds nothing. A Reserve team with none is not named [COR-TEA-053].
- [COR-REV-025] A calendar shall carry the faults of its division's own dates, posted directly after it whether it is drawn or not.
  - [COR-REV-026] They shall be reduced to two at most: the last round whose moment has passed, and the last round holding a moment of a module that has passed, where that is a later round.
  - [COR-REV-027] A round whose moment has passed shall not also be named for the module's moments it missed, nor any earlier round for either.
- [COR-REV-028] The review shall name every fault for which its confirmation would be refused [COR-CNF-002].
  - [COR-REV-029] Each is told privately to the reviewer, the unsettled signups being shown in public as well.

### The placements review, mid-season
- [COR-REV-030] Run in Ongoing, placements, it shall begin with its title alone and show, in this order: every division's lineup as it will stand once placements are confirmed, the drivers whose placement confirming will commit, every signup still unsettled, and the question.
  - [COR-REV-031] Every division's lineup shall be shown the same way: all drawn, where lineups are posted as pictures, each under a heading naming its division, and all as text where they are not.
  - [COR-REV-032] One that will not draw shall be shown as text and its fault named, and the question asked all the same [COR-CNF-027].
  - [COR-REV-033] A cancelled division shall not be shown.
  - [COR-REV-034] Where no placement is there to confirm it shall say so, and still ask the question where nothing stands in its way, confirming then returning the season to Ongoing.
- [COR-REV-035] It shall show none of the season's configuration, no calendar and no module.
- [COR-REV-036] Its question shall be withheld where anything of [COR-CNF-014] fails, each fault being told privately to the reviewer.

### The question
- [COR-REV-037] The question shall be a message of its own, naming the member who ran the review and who may answer it.
  - [COR-REV-038] It is public, so that a reviewer who may not confirm can put it to a member who may.
- [COR-REV-039] It shall be withheld altogether where the review found anything that would prevent the confirmation.
  - [COR-REV-040] A review whose question is withheld does not expire, and its report stays in the channel.
- [COR-REV-041] Its button shall be pressed only by the member who ran the review or by a league admin. A press by any other shall be refused, saying who may confirm.
- [COR-REV-042] It shall carry no other action. The season is amended by the commands that amend it, and reviewed again.
- [COR-REV-043] It shall stand for five minutes from its posting, whatever is pressed meanwhile.
- [COR-REV-044] What this section says of the button holds for both reviews alike.

### A press
- [COR-REV-045] A press shall be answered at once, privately, Discord showing it as in progress. The refusal, the question of [COR-SAV-026] or the acknowledgement then takes its place.
- [COR-REV-046] It shall be judged in this order:
  - [COR-REV-047] who is pressing;
  - [COR-REV-048] whether the review still stands: one whose five minutes have passed, or that is being taken down, is refused, saying to run it again;
  - [COR-REV-049] whether another press is being worked;
  - [COR-REV-050] whether a confirmation of the same season is in hand, waiting, being carried out or stopped, from this review or another;
  - [COR-REV-051] whether the season has changed [COR-REV-069]; and
  - [COR-REV-052] what the confirmation requires.
- [COR-REV-053] A press refused shall confirm nothing and be recorded, even while the queue is stopped.
- [COR-REV-054] A press that is refused, that is abandoned at the question of [COR-SAV-026], or that fails shall leave the review standing, to be pressed again until its five minutes pass, save as [COR-REV-059] has it.
- [COR-REV-055] While a press is being worked the review shall not expire. Where its five minutes pass meanwhile, it expires once the press has ended, unless the press confirmed it.

### When it comes down
- [COR-REV-056] A review shall be deleted, its question and every message of its report alike:
  - [COR-REV-057] once the queue has accepted the request for the confirmation, whatever then becomes of it;
  - [COR-REV-058] once its five minutes have passed; or
  - [COR-REV-059] where the season has changed, by the end of a press.
    - [COR-REV-060] A press refused before the season is compared leaves it as it was.
- [COR-REV-061] One that expired or was closed shall have a notice posted in its place, naming the reviewer, saying which, and that it must be run again. One closed because the season has changed shall not be said to have expired.
- [COR-REV-062] One standing when the bot stops shall be taken down as expired when it next starts.
- [COR-REV-063] An expiry shall be recorded in the log channel. Where an earlier press failed, the line shall say that it may have been partly done.
- [COR-REV-064] Messages of a review whose deletion a league admin discarded shall be named in the log channel, for deletion by hand.
- [COR-REV-065] The job that forgets a review taken down may not be discarded [COR-QUE-068].

### The evidence it is confirmed upon
- [COR-REV-066] The review shall record the state of the season as its report is computed, when the command is given and not when the queue reaches it.
- [COR-REV-067] The state is the whole of what the report describes: the season and its stage, its divisions, rounds, teams, seats and seated drivers, its unsettled signups, its channels, the modules that are on, whether it runs in test mode, the league's base role and driver role, the team list and each team's role, its points configurations, the configuration of each module, and the template and artwork files its pictures are drawn from.
  - [COR-REV-068] A portrait the bot obtained itself is no change.
- [COR-REV-069] The button shall refuse where that state has changed since, and so shall the confirmation when it is carried out. Either shall name the parts that changed, and confirm nothing. The report read is the report confirmed.
  - [COR-REV-070] A state that cannot be read counts as changed.

## Confirming placements
- [COR-CNF-001] Placements shall be confirmed by the button of the placements review and by no other means. No command shall confirm them.

### What it requires
- [COR-CNF-002] The first confirmation of a season's placements shall require:
  - [COR-CNF-003] that no signup of the season be unsettled;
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
- [COR-CNF-014] A confirmation made mid-season shall require only that no signup be unsettled, the channels of [COR-CNF-015], and that a division be left to place drivers into [COR-CNF-045].
- [COR-CNF-015] Every division not cancelled shall have set its lineup channel, its calendar channel and every channel a module that is on requires of it. Each shall be on the server and one the bot can use as [COR-CHN-012] or its module's specification has it.
  - [COR-CNF-016] Each missing shall be named with its division and the command that sets it, and each the bot cannot use with the permissions it lacks there, in Discord's own words.
  - [COR-CNF-017] One Discord refuses to show the bot counts as lacking View Channel. One that cannot be looked up for any other reason shall not be counted missing.
- [COR-CNF-018] A moment falling exactly as the confirmation is made counts as passed.
- [COR-CNF-019] A cancelled round shall be exempt from both rules of dates.
- [COR-CNF-020] The refusal over dates shall name, for each division, the two rounds of [COR-REV-026], and answer for every module at once.
- [COR-CNF-021] A confirmation failing any requirement shall be refused with nothing committed. It may name the first kind of fault alone, the review being what names them all.
- [COR-CNF-022] What can change while it waits on the queue shall be judged again as it is carried out, and each time its save is tried again: the state of the season, its dates, its channels, whether pictures can be drawn, and every refusal of a module. One refused then confirms nothing, is told as any refusal is, and the queue goes on.

### Faults of pictures
- [COR-CNF-023] Until a season's placements have been first confirmed, these withhold both confirmations, each being judged at the review that can judge it: Inkscape absent; a template at fault that an output switched on draws; a folder of artwork that leads outside the bot's own; a missing tier colour; settings of driver portraits under which none would be fetched; a template too small for a division; and a calendar or a lineup of the season that will not draw.
  - [COR-CNF-024] Nothing of an output that is off, nor anything a cancelled division lacks, withholds one. It is shown as a warning.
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
  - [COR-CNF-037] every placed driver granted their division's role and their team's; and
  - [COR-CNF-038] for each division, by tier, its lineup, its calendar, and its opening standings and attendance sheet as those modules' specifications have them.
- [COR-CNF-039] A driver whose team has no role shall be granted their division's alone.
- [COR-CNF-040] With the signup module off, and a driver role set, a driver not created by test mode shall be granted the driver role besides.
- [COR-CNF-041] A driver no longer on the server shall be passed over.
- [COR-CNF-042] While the posts are made, a notice shall stand where the review was read, "🎨 Posting lineups, calendars and opening classifications — one moment.", whether or not anything is posted as a picture. It shall be deleted once they are up.
- [COR-CNF-043] A job that fails shall stop the queue and never undo the confirmation. One discarded shall be named in the reply and the log channel, with what puts it right. The arming may not be discarded [COR-QUE-068].
- [COR-CNF-044] The confirmation shall be audited and recorded by one line, naming what was not done.

### What a confirmation mid-season does
- [COR-CNF-045] It shall be refused, as it is pressed and as it is carried out, where every division of the season is finished or cancelled, there being nothing left to place drivers into. The member shall be told so, and that the season's completion winds it down.
- [COR-CNF-046] In one save it shall commit every placement not yet committed and return the season to Ongoing. One refused or discarded at that job commits nothing, the member being told to run the review again.
- [COR-CNF-047] Each driver whose placement it commits shall then be granted their roles, as at the first confirmation, one a job,
  - [COR-CNF-048] one who cannot be fetched for any reason but having left stopping the queue.
- [COR-CNF-049] The lineup of each division holding such a driver shall be posted once, and no other.
- [COR-CNF-050] A job that fails stops the queue and never undoes the confirmation. Any of them may be discarded, and is then named with what puts it right.
- [COR-CNF-051] The reply shall give the number of placements confirmed and, where every lineup owed was posted, say in which divisions. Neither it nor the notice of [COR-CNF-053] shall suggest that the season had stopped.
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
- [COR-ONG-006] It shall name each division's next round: the first by date that is not called off, whose moment is still ahead and whose results have not begun. A division with none shall say so, and a cancelled one shall be marked.
  - [COR-ONG-007] Under test mode it moves on as "test-mode advance" races the rounds.
- [COR-ONG-008] It shall list every round of each division by its moment, with its number, its track, or "Mystery", and its moment. One called off is listed as called off and carries nothing else.
- [COR-ONG-009] Under every other round, raced or not, it shall carry one line for each module that is on and has work for the round, giving where the round stands in it and each step in order: run, still to run and when, or passed over.
  - [COR-ONG-010] A step of a module that is off, or one the league has switched off, is not reported.
  - [COR-ONG-011] Which step was passed over is each module's to say [WTH-LOG-018, ATT-LOG-004].
  - [COR-ONG-012] The results line gives the round's stage (not yet open, results to enter, in reports, in appeals or final) and, once its submission has opened, each of its sessions as in, pending or not held.
  - [COR-ONG-013] With the results module off, the one line of a round is its start.
- [COR-ONG-014] A step still to run shall be given the time its timer is held for. One with no timer, that the change queue does not hold either, shall be marked as having none, since it will not happen by itself.
  - [COR-ONG-015] The report shall then end with what puts it right: "round rearm" for the round, or a league admin's "season rearm" for every round, and under test mode "test-mode advance".
  - [COR-ONG-016] In a cancelled division, a round raced before the cancellation keeps its lines, and none is marked so.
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
- [COR-END-015] While a season's completion, cancellation or abort is waiting, being carried out or stopped, every request to end the season, to cancel or amend one of its rounds or divisions, to amend a round's results, or to arm timed work again shall be refused at once, naming the job and saying to press Retry or Discard on its notice if it has stopped.
  - [COR-END-016] A module's specification says which of its own commands are refused with them [SGN-WIN-056].
  - [COR-END-017] A cancellation or an amendment of a round, or a review, already in hand does not refuse the season's end: the queue carries it out first, and the end is judged when its turn comes.

### Completing a season
- [COR-END-018] "season complete" shall be a league admin's, and ask nothing first.
- [COR-END-019] It shall be refused:
  - [COR-END-020] in any stage but Pending completion, save that one whose every division is finished or cancelled is first moved there;
  - [COR-END-021] while a round of the season has its results being amended, naming the round and its channel; and
  - [COR-END-022] while a round is neither final nor cancelled, naming each, up to twenty, by its division and track.
- [COR-END-023] It shall be carried out on the change queue, in this order:
  - [COR-END-024] each division's final standings and final attendance sheet posted, as the modules' specifications have them, a cancelled division having none;
  - [COR-END-025] each driver's division roles, team roles and driver role taken;
  - [COR-END-026] the signup window closed, where one is open;
  - [COR-END-027] under test mode, what the test season has standing taken down [COR-TST-012];
  - [COR-END-028] in one save, a history entry recorded for every division each driver took part in, the driver pass run, test mode switched off, and the season marked completed;
  - [COR-END-029] the "driver" and "signup" commands swapped back, where test mode was on [COR-TST-017];
  - [COR-END-030] the channel closed of each signup the pass ended; and
  - [COR-END-031] the saved state of test mode deleted [COR-SAV-007].
- [COR-END-032] A job that fails shall stop the queue, a final posting among them. Nothing completes a season past a job that has not been cleared.
  - [COR-END-033] One discarded shall be named in the outcome, with what puts it right, and the log line shall say that the completion was incomplete.
  - [COR-END-034] Where the save was discarded nothing of the season's record is written. The outcome shall say so and invite the command again, which posts the final standings and sheets again.
- [COR-END-035] The portrait of each driver the pass deletes is discarded with them [IMG-POR-033].

### The driver pass
- [COR-END-036] The driver pass shall move every driver who is not at Not Signed Up there, ending any signup under way.
- [COR-END-037] It shall then delete every driver at Not Signed Up whose former-driver flag is false, with their placements and history entries. Their signups stay with the season [SGN-DAT-001].
- [COR-END-038] A driver whose flag is true shall be kept, and so shall every driver created by test mode, whatever its flag.

### Cancelling a season
- [COR-END-039] "season cancel" shall be a league admin's, and ask first [COR-PAN-015]. It is for a season that should not go on once its signup window has opened.
- [COR-END-040] It shall be refused in Configuration and Waiting, which "season abort" ends, and in Pending completion, which "season complete" ends.
- [COR-END-041] It shall be refused while any round of the season, in any division, is awaiting results, awaiting report verdicts or awaiting appeal verdicts, naming each such round and what it waits on.
  - [COR-END-042] A round awaiting results with no session entered is cancelled by itself, or has every session entered as not held. One with some entered has the rest entered. One whose results are in is taken through its reports and appeals.
- [COR-END-043] It shall be refused once a division of the season has finished, naming each. The rest are then cancelled one by one with "division cancel", and the season is completed.
- [COR-END-044] It shall be refused while a round of the season has its results being amended, naming the round and its channel.
- [COR-END-045] These shall be judged when the command is given, and again as the cancellation is carried out.

#### Before it is raced
- [COR-END-046] One cancelled in Signups or Placements shall be deleted, exactly as an abort deletes one [COR-END-060]. The reply and the log channel shall say that it was cancelled, and each signup under way ends, its channel deleted 24 hours on.

#### Once it is raced
- [COR-END-047] It shall be carried out on the change queue, in this order:
  - [COR-END-048] all its timed work removed;
  - [COR-END-049] in one save, every placement not yet committed discarded, and every division not yet cancelled cancelled with each of its rounds that is not run;
  - [COR-END-050] the cancellation told to each of those divisions [COR-CAN-025];
  - [COR-END-051] the drivers' roles taken, the signup window closed, and what a test season has standing taken down, as a completion does; and
  - [COR-END-052] in one save, a history entry recorded for every division each driver took part in, marked cancelled, the driver pass run, test mode switched off, and the season marked cancelled, what follows a completion's save following this one, save the last.
- [COR-END-053] No result shall be lost by it: a final round keeps its place and its results.
- [COR-END-054] The first save may not be discarded once the timed work is removed [COR-QUE-068]. One refused there cancels nothing, and has the timed work armed again [COR-REA-012].
  - [COR-END-055] The removal shall fail before it removes any, so that a refusal leaves every round as it stood.
  - [COR-END-056] Where the removal or the last save is discarded, the outcome shall say what was and was not cancelled, and invite the command again.
- [COR-END-057] The saved state of test mode shall be kept.

### Aborting a season
- [COR-END-058] "season abort" shall be a league admin's, ask first [COR-PAN-015], and be refused in any stage but Configuration and Waiting. From the moment signups first open a season is cancelled instead.
  - [COR-END-059] With no season active it shall say that there is none to abort.
- [COR-END-060] It shall delete the season and every record belonging to it, its signups included. The season takes no number and leaves nothing in the archive, and nothing is posted to its divisions' channels.
- [COR-END-061] It shall be carried out on the change queue: the signup window closed and what a test season has standing taken down; then, in one save, the driver pass run with no history recorded, test mode switched off and the season deleted; and then the commands swapped back, and each signup's channel closed or driver role taken.
  - [COR-END-062] A driver created by test mode is kept, at Not Signed Up, with the history it earned in earlier seasons.
  - [COR-END-063] The saved state of test mode shall be kept.
  - [COR-END-064] Where the save is discarded nothing is aborted. The outcome shall say so and invite the command again.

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
- [COR-DIV-003] A change to one division shall never read, change or affect another of the season.
- [COR-DIV-004] Divisions shall be shown by ascending tier, tier 1 being the highest.
- [COR-DIV-005] A division shall be named by its name in what the bot shows. A command matches it whatever its capitals.
  - [COR-DIV-006] The "driver" commands and "team lineup" take its tier as well,
  - [COR-DIV-007] and match its name in its exact capitals.

### Building them
- [COR-DIV-008] A division may be created, copied, renamed, amended or deleted only while its season is in Placements. Each is a league manager's but the deletion, which is a league admin's. None asks first.
- [COR-DIV-009] "division add" shall create one, taking a name, a role and a tier.
- [COR-DIV-010] Its name shall be unique within its season, whatever its capitals, and shall hold no role mention, "@everyone" or "@here", no emoji, no Discord markup and no mention of a member. A name that breaks this shall be refused, saying which it holds.
- [COR-DIV-011] Its tier shall be 1 or more, and unique within its season. The tiers may stand with gaps while the season is built, and shall have none when its placements are first confirmed [COR-CNF-008].
- [COR-DIV-012] It shall start with every team of the league's list, the Reserve team included, each with its seats empty.
- [COR-DIV-013] "division duplicate" shall create one from another, taking a new name, role and tier, and an offset in days and hours, either of which may be negative. Every round of the source shall be copied with its moment shifted by the offset, and the copies numbered afresh.
  - [COR-DIV-014] A copy with a round in the past shall warn of it and not be refused.
  - [COR-DIV-015] It shall inherit none of the source's channels,
  - [COR-DIV-016] nor any of its drivers.
- [COR-DIV-017] "division rename" shall change its name, and "division amend" any of its name, tier and role, one at least.
  - [COR-DIV-018] Changing a tier moves no other division, so two that are to swap pass through a tier that is free.
- [COR-DIV-019] "division delete" shall remove one with its rounds, sessions, teams and seats. It shall be refused while a driver is placed in it, until every one has been unassigned.
- [COR-DIV-020] The reply to each of these shall list the season's divisions as they then stand, with their tiers and roles.

### Its role
- [COR-DIV-021] Every division shall carry a role, held by its drivers.
- [COR-DIV-022] The bot shall mention it and notify its holders in these posts and in no other:
  - [COR-DIV-023] a forecast of Phases 1 to 3, save as [WTH-AMD-012] has it;
  - [COR-DIV-024] the check-in call;
  - [COR-DIV-025] attendance's notice of a division or a season cancelled [ATT-CAN-004]; and
  - [COR-DIV-026] weather's notice that an amended round's forecasts no longer stand.

## Rounds
- [COR-RND-001] A round shall belong to one division, and state a moment, a format and a track.
- [COR-RND-002] Its moment shall be kept in UTC. One given with a time zone shall be converted, and one given without read as UTC. Every command that takes one shall read it alike: a date and a time as "2026-06-14T18:00" writes them, a date alone being midnight.
- [COR-RND-003] A round's number shall never be entered. The rounds of a division are numbered from 1 in the order of their moments, and adding, deleting or re-timing one shall renumber the division.
  - [COR-RND-004] Cancelling a round shall renumber nothing. It keeps its place.
- [COR-RND-005] Two rounds of one division shall not be at the same moment. Every command that would make them so shall refuse.
  - [COR-RND-006] A cancelled round holds no moment. Another may be set at the moment it was, and the cancelled one is then numbered first.

### Its states
- [COR-RND-007] A round shall stand in one of six states:
  - [COR-RND-008] **not run**, before its moment has arrived;
  - [COR-RND-009] **awaiting results**, once its moment has passed and its results have not been entered, or are entered and wait for an earlier round of its division;
  - [COR-RND-010] **awaiting report verdicts**, once its results are posted and the reports against them are being judged;
  - [COR-RND-011] **awaiting appeal verdicts**, once those verdicts are posted and the appeals against them are being judged;
  - [COR-RND-012] **final**, once the appeal verdicts are posted and the results stand; and
  - [COR-RND-013] **cancelled**, where it was called off, or every session of it was entered as not held.
- [COR-RND-014] A round is **finished** when it is final or cancelled, the two ends of its life.
- [COR-RND-015] In a league that does not run the results module a round shall become final when its moment passes.
- [COR-RND-016] A round awaiting results or verdicts shall become final where the results module is switched off while its season is being raced. What else that destroys is that module's to say [RES-MOD-028].
- [COR-RND-017] A round whose every session is entered as not held shall end cancelled once the last is in, whether on a first submission or a resubmission.
  - [COR-RND-018] Ending it is a job that shall not be discarded [RES-SUB-055]. It shall be audited as cancelled, its division finished and its season moved on where it was the last.
  - [COR-RND-019] It shall be announced as a round called off is, in the same words, by jobs of the change queue, its calendar struck through. Nobody is mentioned.
  - [COR-RND-020] Its call and its forecasts stay until 24 hours after its scheduled start, unless its division or season is cancelled first [ATT-CAN-017, WTH-CAN-014].
  - [COR-RND-021] There being no command to reply to, each job discarded shall be named in the log channel alone, with what puts it right.
- [COR-RND-022] Where the results module is on, a round shall keep the lineup it started with, by which its results are judged [RES-CON-008]: each driver who then held a confirmed seat of its division, the Reserve team's included, with the team they held.
  - [COR-RND-023] It is taken as the round starts, or as the seats stand when the queue reaches it. No later change of seat shall alter it, save as [COR-AMD-033] has it.

### Adding and deleting one
- [COR-RND-024] A round may be added, imported or deleted only while its season is in Placements. Adding is a league manager's and deleting a league admin's. Neither asks first.
- [COR-RND-025] "round add" shall add one, taking the division, the format, the moment and the track.
  - [COR-RND-026] The format is typed as its name, whatever its capitals.
  - [COR-RND-027] One in the past is taken. The placements review names it, and the placements cannot be confirmed with it [COR-CNF-011].
- [COR-RND-028] A round of any format but mystery shall name a track the bot knows, and one it does not know shall be refused, naming what was typed.
  - [COR-RND-029] A mystery round shall name none, and one given a track shall be refused.
- [COR-RND-030] One that would give its division more rounds than its calendar can draw shall be refused, while that output is on and its template can be used, naming the ways out: a larger template, or the output switched off.
  - [COR-RND-031] An import is measured as a whole and not round by round.
- [COR-RND-032] "round delete" shall remove one from its division and renumber the rest.
- [COR-RND-033] The reply to each shall list the division's rounds as they then stand: number, format, track and moment.

### Importing many
- [COR-RND-034] "round add-bulk" shall add many rounds to one division, from a list written one round to a line as "datetime, format, track", the moment read as [COR-RND-002] has it.
- [COR-RND-035] "round add-xml" shall add rounds to several divisions, from a calendar written as XML.
  - [COR-RND-036] It holds one or more divisions, each carrying its name as an attribute and holding one or more rounds, each stating a datetime, a timezone, a format and a track. The rounds need not be in order.
  - [COR-RND-037] The datetime shall be stated in the local time of the timezone beside it, named in the IANA form, and converted to UTC upon it.
- [COR-RND-038] Both shall add to the rounds a division holds and never replace them.
- [COR-RND-039] Both shall apply every rule that adding one round applies, and refuse the whole import where any round fails one, adding nothing.
  - [COR-RND-040] The faults of what was pasted are named first, all at once, and once there are none, those against the season, all at once. Each names its line.
  - [COR-RND-041] A division named twice, one with no name and one with no round shall be refused as well.

### Formats and sessions
- [COR-RND-042] The sessions of a round follow from its format and from nothing else:
  - [COR-RND-043] Normal: a short qualifying and a long race;
  - [COR-RND-044] Sprint: a sprint qualifying, a sprint race, a feature qualifying and a feature race;
  - [COR-RND-045] Endurance: a full qualifying and a full race; and
  - [COR-RND-046] Mystery: a qualifying and a race, for which results are given as for a normal round.
- [COR-RND-047] A mystery round has no sessions as far as the weather goes. What it receives in place of a forecast is the weather specification's [WTH-MYS-001].

## Amending a round
- [COR-AMD-001] "round amend" shall change a round's track, its moment, its format, or several of them at once. It is a league manager's.
- [COR-AMD-002] An amendment shall be judged and carried out as one change. Where any rule refuses any part of it none of it shall happen, the round stands exactly as it did, and the member shall be told so, with every rule it broke.
- [COR-AMD-003] Every rule shall read the round as it will stand once amended: its new moment where one is given, its present one otherwise.
- [COR-AMD-004] One asking only for the values the round already holds shall change nothing, offer no confirmation, and be recorded as changing nothing. A round that may not be amended is refused as such, whatever was asked.
- [COR-AMD-005] One moving a round onto a moment another round of its division holds shall be refused, naming that round.
- [COR-AMD-006] A mystery round's track shall not be amended unless its format is in the same change.
  - [COR-AMD-007] A round made a mystery round loses its track, and is refused one given with it.
  - [COR-AMD-008] One made anything else from a mystery round shall be given a track in the same change.

### While the season is in Placements
- [COR-AMD-009] It shall be carried out at once, asking nothing. A moment already past is taken, as when a round is added [COR-RND-027].

### Once placements have been confirmed
- [COR-AMD-010] It shall ask first, in a private panel [COR-PAN-018] naming each change and what it costs: which forecasts will be withdrawn or will stand [WTH-AMD-018], and what becomes of the check-in call [ATT-CHG-014].
- [COR-AMD-011] A round shall not be amended:
  - [COR-AMD-012] once its results have been entered, since the drivers have reports and appeals to lodge against them;
  - [COR-AMD-013] once it has been cancelled;
  - [COR-AMD-014] while a cancellation of its division or of any round of it is waiting, being carried out or stopped, naming the job; nor
  - [COR-AMD-015] while its season's end is in hand [COR-END-015].
- [COR-AMD-016] A round may be moved to any moment still to come, and never to one already passed, whatever the modules.
  - [COR-AMD-017] Moving a round further out is the league's remedy for a circuit or a format that must be corrected late.
- [COR-AMD-018] Its track and its format shall not be amended once its moment has passed.
- [COR-AMD-019] Nor while a forecast drawn upon them still stands [WTH-AMD-001].
- [COR-AMD-020] One shall be refused too where its check-in would be left with no time to answer it [ATT-CHG-006].
  - [COR-AMD-021] The check-in then stays as it is: settled, no answer changed, the reserves where they were placed.

| The round | Its moment | Its track and its format |
|---|---|---|
| not run | to any moment still to come | while no forecast drawn upon them stands |
| started, no results entered | to any moment still to come | only with its moment moved ahead in the same change |
| results entered, final or cancelled | no | no |

### How it is carried out
- [COR-AMD-022] Its rules shall be judged again as it is confirmed and as it comes up to run. Where the answer has changed it shall be abandoned, the member invited to start again.
- [COR-AMD-023] It shall be carried out on the change queue: the round's timed work removed; the round, its record and the renumbering of its division saved together; its timed work armed again against the round as it then stands; and then each post, a job of its own.
  - [COR-AMD-024] It shall be audited, whatever the modules.
  - [COR-AMD-025] Where the removal or the save is discarded nothing is amended, and the outcome shall say so. Where it was the save, the timed work is armed again as it stood.
  - [COR-AMD-026] The arming may not be discarded [COR-QUE-068]. A round cancelled meanwhile, or whose results were entered, has nothing armed.
- [COR-AMD-027] What a module's share of the timed work becomes is for its specification to say, and a module that is off has none. The round's start shall be armed whatever the modules, save as [COR-TST-039] has it.
- [COR-AMD-028] One that goes through late shall catch up what fell due meanwhile, as a restart does: each module says what of its own is then given, posted late or given up [WTH-AMD-021, ATT-CHG-027]. A round still to be run whose moment has passed has its results submission opened at once, save under test mode.
  - [COR-AMD-029] So it is where its save was discarded or refused and the round is armed again as it stood. A job of that catching up a league admin discards shall be named in the outcome.
  - [COR-AMD-030] Each such job judges again, when it runs, whether it is still due.
  - [COR-AMD-031] Unlike a restart, it posts a late check-in call under test mode too.
- [COR-AMD-032] The division's calendar shall be posted again as the last of its posts [COR-CAL-006].

### A round moved ahead after it started
- [COR-AMD-033] Where a round is moved ahead after it started and before its results are in, its lineup shall be taken again as its new start comes, replacing the first. A driver seated in between may then be entered in its results, and one who lost their seat may not.
  - [COR-AMD-034] Until then the first stands.
  - [COR-AMD-035] A driver entered in a session already accepted keeps their place, under the team they held then, whatever has become of them since, and so does one of a session a restart has cleared.
  - [COR-AMD-036] A session accepted before the new start and saved after it, its points configuration chosen late, keeps its drivers with the teams it was accepted with.
  - [COR-AMD-037] A round whose results are in before its new start keeps the lineup it had.
  - [COR-AMD-038] Taking it again posts nothing and leaves the submission channel as it is.
  - [COR-AMD-039] Where the round's start is left to "test-mode advance" [COR-TST-039], it is taken only when the bot next restarts.

## Cancelling a round or a division
- [COR-CAN-001] "round cancel" shall call off one round, and "division cancel" a division with every round of it still to be run. Each is a league admin's, and asks first [COR-PAN-015].
- [COR-CAN-002] Each shall be allowed only in the three ongoing states.

### When a round may be cancelled
- [COR-CAN-003] A round may be cancelled before its moment and after it, until a session of it has been entered, with results or as not held.
  - [COR-CAN-004] From the moment results are entered the drivers have reports and appeals to lodge against them.
  - [COR-CAN-005] One with some sessions entered as not held has the rest entered, which ends it cancelled [COR-RND-017].
  - [COR-CAN-006] The refusal shall name the round and its submission channel.
- [COR-CAN-007] Where its submission stands open with nothing entered, the cancellation shall close it and delete its channel [RES-SUB-046], a job of its own, naming the channel for deletion by hand where it is discarded.
- [COR-CAN-008] It shall be refused at once, naming the job, while a cancellation of the round or of its division, or an amendment of a round of its division, is waiting, being carried out or stopped.

### When a division may be cancelled
- [COR-CAN-009] A division shall not be cancelled while any round of it is awaiting results, awaiting report verdicts or awaiting appeal verdicts. The refusal shall name each such round and what it waits on, and the ways out are those of [COR-END-042].
- [COR-CAN-010] Nor while a round of that division has its results being amended, naming the round and its channel. An amendment in another division does not hold it up.
- [COR-CAN-011] Nor once it has finished, holding no round left to call off, nor once it is cancelled.
- [COR-CAN-012] It shall be refused at once, naming the job, while a cancellation of the same division, or an amendment of a round of it, is waiting, being carried out or stopped.
- [COR-CAN-013] Its final rounds keep their place and their results.
- [COR-CAN-014] It shall thereafter count for nothing in the season's tiers, standings and end.

### How it is carried out
- [COR-CAN-015] All of this shall be judged when the command is given, and again as the cancellation is carried out and as its save is made.
- [COR-CAN-016] It shall be carried out on the change queue: the timed work removed; then, in one save, what is cancelled recorded so, its division finished and its season moved on where it was the last; and then the announcement.
  - [COR-CAN-017] The removal shall fail before it removes any, so that a refusal leaves every round as it stood. Where it is discarded nothing is cancelled, and the outcome shall say so and invite the command again.
  - [COR-CAN-018] The save may not be discarded once the timed work is removed [COR-QUE-068].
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
  - [COR-CAN-028] The check-in and forecast notices are taken down 24 hours after the round's scheduled start [ATT-CAN-007, WTH-CAN-012].
  - [COR-CAN-029] One whose moment comes with its module off, its season completed or its division cancelled is not posted. One whose moment passed while the bot was stopped is posted late, on the terms each module sets.
  - [COR-CAN-030] One given later that finds no channel set, or that a league admin discards, is named in the log channel alone.

#### A division or a season cancelled
- [COR-CAN-031] The forecasts and the check-in calls standing in each division told shall be taken down with it, those of a round already raced included, without waiting for the day after [WTH-CAN-015, ATT-CAN-022].
  - [COR-CAN-032] A call left standing because a league admin discarded its take-down when its own round was cancelled is not taken down again.
- [COR-CAN-033] A season is announced before its roles are taken and before it is recorded cancelled, the division's role being mentioned.

#### What is posted again
- [COR-CAN-034] In each division told, after its notices, the standings [RES-STA-068], the attendance sheet [ATT-CAN-029] and then the calendar [COR-CAL-006] shall be posted again, each a job of its own.

#### What is not reached
- [COR-CAN-035] No announcement shall fail the cancellation. A notice, a deletion or a post Discord refuses, or whose channel is no longer on the server, stops the queue until it is retried or discarded.
- [COR-CAN-036] What was not done shall be named in the reply and in the log channel, with what puts it right: a channel never set, with the command that sets it; each job discarded; and a deletion discarded, by what the post was, for deletion by hand.

## Arming a round's timed work again
- [COR-REA-001] A round's timed work, lost to a restore, a fault or a discarded job, may be armed again: by "round rearm", a league manager's, naming a division and a round, or a division alone for every round of it; and by "season rearm", a league admin's, for every round of the season.
- [COR-REA-002] Both shall be allowed while the season is being raced or in Pending completion, under test mode too.
- [COR-REA-003] They shall be refused while the season's end is in hand [COR-END-015], for a season in any other stage, and for a division or a round not found. They shall be judged again as they come to run.
- [COR-REA-004] What each round owes shall be judged as it runs:
  - [COR-REA-005] one still to be run or awaiting its results owes all its timed work;
  - [COR-REA-006] one raced, or that ended cancelled because every session was entered as not held, owes its clean-ups of the day after alone; and
  - [COR-REA-007] one called off owes nothing.
- [COR-REA-008] It shall be carried out on the change queue, each round by a job of its own, its standing timers taken down first, so that none is left and none runs twice. It catches up what fell due meanwhile as an amended round's arming does [COR-AMD-028], and repeats nothing already done.
- [COR-REA-009] It shall be answered once, naming the rounds being armed and those with nothing left. The log channel is told the same, and then once as each round is armed, naming the member, the round and what was armed. Nothing is audited, no configuration being changed.
- [COR-REA-010] A round that owes nothing by the time it runs, or whose season has ended, shall be dropped, the log channel being told.
- [COR-REA-011] An arming a league admin discards leaves the timed work as it stands, perhaps with none. The notice of the stop shall say so and name the command to run once the fault is cleared, and the outcome shall say that the round was not armed again.

### After a cancellation refused at its save
- [COR-REA-012] The timed work removed for a cancellation that is then refused shall be armed again as it stood, by the bot itself, each round by a job of its own.
  - [COR-REA-013] It judges what each round owes, and catches up, as [COR-REA-004] and [COR-REA-008] have it.
  - [COR-REA-014] The reply and the log channel shall say that the cancellation was refused and that the timed work is being armed again, naming each round for a division or a season.

## The calendar
- [COR-CAL-001] A division's calendar is the list of its rounds, posted in its calendar channel as text or, where that output is on, as a picture [IMG-CAL-001].
- [COR-CAL-002] As text it shall be one message: a heading naming the division, and a line for each round in the order of their moments, giving its number, its circuit, or "Mystery", and its moment in each reader's own time zone.
  - [COR-CAL-003] A cancelled round keeps its line, struck through and marked "Cancelled".
  - [COR-CAL-004] It notifies nobody.
- [COR-CAL-005] A calendar channel shall hold one calendar of the division, each replacing the one before [COR-QUE-078].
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
- [COR-CAL-023] One that a league admin discards leaves the calendar before it standing. It shall be named in the reply, or in the log channel where there is no command to reply to, with "division calendar-sync" as what puts it right.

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
  - [COR-TEA-012] It names the team's artwork too [IMG-ART-004].
- [COR-TEA-013] The role is what the team's drivers are granted and what the team is mentioned by. It never names a team where one is typed.
- [COR-TEA-014] Where a team is typed, anything that is not a shorthand shall be refused, saying what it is: a role mention, "@everyone", "@here", a mention of a member, or a Discord ID typed out.

### The rules of the names
- [COR-TEA-015] Both names shall hold only letters, accented ones included, digits, spaces, `_` and `-`, and at least one letter or digit. One refusal covers all of it, quoting the name as typed.
  - [COR-TEA-016] A modifier letter, such as `ʼ`, `ˆ` or `ー`, is no letter here.
  - [COR-TEA-017] A name wrapped in underscores, such as `__GP__` or `_Echo_`, shall be refused as Discord markup.
- [COR-TEA-018] A full name shall be at most 32 characters, and unique across the list whatever its capitals. A letter typed with a combining accent is the same as the accented letter.
  - [COR-TEA-019] It shall not be "Unseated", in any capitals, which is what the standings and the attendance sheet show for a driver with no seat. One that merely holds the word is allowed.
- [COR-TEA-020] A shorthand shall be at most 16 characters.
  - [COR-TEA-021] It shall reduce to a usable filename [IMG-ART-005], whether or not the image module is on: not to nothing, not to `reserve`, and not to the same as another team's.
- [COR-TEA-022] A shorthand shall not be another team's full name, nor a full name another team's shorthand. A team's own two may be the same word. The refusal shall quote the name and say whose it already is.
- [COR-TEA-023] These rules hold across the server for the list, and within a division for the teams of a season.
- [COR-TEA-024] Only the new names shall be judged when a team is changed, so that one named before a rule was made may still be put right.

### Its role
- [COR-TEA-025] A role shall belong to one team only, the Reserve team included. One another team holds shall be refused, naming that team.
- [COR-TEA-026] It shall be one the bot can grant. The refusals are those of [COR-ROL-009], made as the role is chosen.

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
- [COR-TEA-042] "team list", a league manager's and private, shall show each team by its full name, its shorthand and its role, or that it has none.

### The Reserve team
- [COR-TEA-043] The Reserve team shall always exist, in the list and in every division. It shall not be added, renamed or removed, and has no limit of seats.
- [COR-TEA-044] Its role decides whether the league runs with reserves. It is set and cleared with "team modify", whose form for it holds the role alone, an empty field clearing it.
  - [COR-TEA-045] Once placements have been first confirmed a role it holds may only be replaced. A league whose Reserve team has none may still set one.
  - [COR-TEA-046] Clearing it shall be refused while any driver sits in a Reserve team of the season, a placement not yet committed and a driver created by test mode included, naming each.
  - [COR-TEA-047] Clearing it shall be refused while the attendance module's auto-reserve is on, saying to set it to 0 first [ATT-SET-050].
  - [COR-TEA-048] These shall be judged again as the change comes up to run.
  - [COR-TEA-049] The reply and the log line give the role it held, an arrow, and the role it holds or `cleared`.
- [COR-TEA-050] A Reserve team with no role means that the league runs **without reserves**. A role since deleted from the server still counts as held, being something to repair.
  - [COR-TEA-051] No driver shall then be placed in Reserve, whether one by one, by a list or by a move. Each shall be refused, naming the command that sets the role, and the commands that place a driver shall not suggest it.
  - [COR-TEA-052] No lineup shall show the Reserve team.
  - [COR-TEA-053] Neither season review shall warn that it has no role, the list still showing so.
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
- [COR-LIN-014] A lineup channel shall hold one lineup of the division, each replacing the one before [COR-QUE-078].
  - [COR-LIN-015] The last of a season stays where it stands, once its division is finished or cancelled and once the season has ended.
- [COR-LIN-016] A picture that cannot be drawn, or that Discord refuses, gives way to the text in the same try, the log channel recording it, naming the division, the problem and what puts it right: to correct the lineup template, the picture then being posted with the next change to the division's drivers; where Discord refused it, that next change alone; or, where the fault is the bot's or Inkscape is absent, what [IMG-PST-014] says.
- [COR-LIN-017] One that a league admin discards shall be named with what puts it right: that it is posted with the next change to the division's drivers.

### "team lineup"
- [COR-LIN-018] "team lineup" shall show the lineup of one division, or of every division by tier where none is named. It is a league manager's, changes nothing and records nothing, and replaces nothing in a lineup channel.
- [COR-LIN-019] It shall be refused while no season is being raced, Pending completion apart.
- [COR-LIN-020] It shows them to the member alone, or to the channel where its "public" option says so. A refusal, and what a picture was drawn without, are told to the member alone whatever it says.
- [COR-LIN-021] Where lineups are posted as pictures it shall draw one for each division. Where one cannot be drawn none shall be shown, and that division named.
- [COR-LIN-022] As text it gives each division's teams, and under each its seats by number with the driver's display name, or "(empty)". Of the Reserve team it gives the seats taken alone.

## Drivers
- [COR-DRV-001] A driver profile shall be held for the server, not for a season, and belong to one person. A person shall hold at most one.
- [COR-DRV-002] It shall hold the driver's state, a former-driver flag, their accounts [COR-ACC-001] and their nationality.
- [COR-DRV-003] A member with no profile shall be treated as Not Signed Up.
- [COR-DRV-004] It shall be kept where the member leaves the server.
- [COR-DRV-005] Every change of a driver's state shall be kept.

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
  - [COR-DRV-031] They are not deleted at once but by the driver pass [COR-END-037], and may sign up again until then.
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
- [COR-PLC-006] The "driver" commands shall take a member of the server by Discord's own field.
- [COR-PLC-007] One whose current account is no longer on the server shall be refused, "driver reassign" apart [COR-ACC-003].

### Placing one
- [COR-PLC-008] "driver assign", a league manager's, shall place a driver, taking the driver, the division and a team of it.
  - [COR-PLC-009] The driver shall be Unassigned or Assigned or, with the signup module off, Not Signed Up or Assigned. They become Assigned.
  - [COR-PLC-010] The season shall be in Placements, or in Ongoing, placements for a driver who is not committed.
  - [COR-PLC-011] A driver shall hold at most one seat in a division, and may hold seats in several.
  - [COR-PLC-012] The team shall have a seat free. The Reserve team always has one, save as [COR-TEA-051] has it.
- [COR-PLC-013] A committed driver may be given a further seat, in a division where they hold none, in any of the three ongoing states. It is committed at once: the roles of the division and the team are granted and the division's lineup posted, nothing being taken.
- [COR-PLC-014] One that would carry a division past what its lineup, its attendance sheet or its standings can draw shall be refused, while that output is on and its template can be used. Once placements have been first confirmed it goes through with a warning [COR-CNF-027].

### Placing many
- [COR-PLC-015] "driver assign-bulk", a league manager's, shall place drivers from a pasted list, one to a line, as the driver's mention, the division and the team. Every line is judged as a single placement is, and where any is refused none is placed.
  - [COR-PLC-016] A past account stands for its driver's current one, and only the current one need be on the server.
  - [COR-PLC-017] A line is judged against the lines before it as well: a driver twice in one division, more drivers than a team has seats, and more than a template can draw have the later lines refused.
  - [COR-PLC-018] The list is judged in three passes, each naming every line it refuses with its number and the reason: the lines that cannot be read; the drivers, divisions and teams not found; and then the seats, the states and the rest.
  - [COR-PLC-019] Once the lines are read, the whole list is refused once, naming no line, where the season is in no stage drivers are placed in.
  - [COR-PLC-020] The reply gives how many were placed and how many of them were committed at once.
  - [COR-PLC-021] The roles of those are granted one job to a driver, and the lineup of each division they touch posted once.

### Taking one out
- [COR-PLC-022] "driver unassign", a league manager's, shall remove a driver from a division, in Placements or, for a placement not yet committed, in Ongoing, placements.
  - [COR-PLC-023] One with no other placement returns to Unassigned or, with the signup module off, to Not Signed Up.
- [COR-PLC-024] "driver reject", a league manager's, shall turn down a driver who is Unassigned, in Placements or in Ongoing, placements. They return to Not Signed Up and lose the driver role.
  - [COR-PLC-025] With the signup module off it turns down one who holds only uncommitted placements, removing them. No role is taken, none having been granted.
- [COR-PLC-026] "driver move", a league manager's, shall move a committed driver from their seat in one division to a team of the same division or another, while the season is being raced.
  - [COR-PLC-027] It shall be refused where they already hold a seat in the division moved into, and for the team they already sit in.
  - [COR-PLC-028] The team shall have a seat free, as [COR-PLC-012] has it.
  - [COR-PLC-029] It is one change. The roles of the seat left are taken where no other seat of theirs maps to them, those of the seat taken granted, and the lineup of each division it touches posted once.
  - [COR-PLC-030] Points scored in a division stay there when a driver leaves it.
- [COR-PLC-031] "driver release", a league manager's, shall release a committed driver from one division, while they keep every other seat, while the season is being raced.
  - [COR-PLC-032] It shall be refused for their only committed seat. Sacking or moving applies there.
  - [COR-PLC-033] The division's role is taken, and the team's where no other seat of theirs maps to it. The division's lineup is posted again.
- [COR-PLC-034] "driver sack", a league admin's, shall sack a committed driver while the season is being raced: every seat freed, every division role, team role and the driver role taken, and the driver returned to Not Signed Up.
  - [COR-PLC-035] One who is not committed shall not be sacked: they are unassigned or turned down.
- [COR-PLC-036] None of these commands tells the driver anything.
- [COR-PLC-037] A driver no longer on the server is passed over as roles are given or taken.

## A driver's accounts
- [COR-ACC-001] A driver shall own every Discord account they have raced under. One is their **current** account and the others are past ones. Any of them identifies the driver.
- [COR-ACC-002] An account shall belong to one driver.
- [COR-ACC-003] Any account of theirs shall name them wherever a driver is named: a result, a penalty, a pardon, an appeal, an amendment, a command, a check-in. It is read at the moment of use, so that a submission or a review already open when the account changes accepts both.
- [COR-ACC-004] A driver shall be named to every command and form by a mention, and never by a bare identifier.
  - [COR-ACC-005] One created by test mode, and an account no longer on the server, are named by a mention typed as `<@id>`.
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
- [COR-TST-004] The toggle, "test-mode set-former-driver" and the roster commands that change something shall each be a change on the change queue, recorded in the log channel and audited.
  - [COR-TST-005] A fault in the save of one stops the queue until it is retried or discarded. Discarded, nothing is changed, the reply saying so and to run the command again.

### Entering and leaving it
- [COR-TST-006] "test-mode toggle" shall switch it, and only while a season is in Configuration. Confirming the configuration fixes it for the season.
  - [COR-TST-007] It sets the state the member saw to its opposite. A second press while the first waits is refused as a repeat, rather than switch it back.
- [COR-TST-008] A server is either running a real league or under test. It shall not be switched on while the server holds a real driver in any state but Not Signed Up, the refusal giving how many.
- [COR-TST-009] Switching it on shall create two ordinary points configurations, "Standard" and "Half Points", and attach them to the season, but only where the server holds none of any name. Both are made or neither, each recorded as one a league made.
  - [COR-TST-010] It shall attach them at no other moment.
- [COR-TST-011] It shall be switched off by the toggle, and as its season is completed, cancelled or aborted.
- [COR-TST-012] As it is switched off, by either way, what the test left standing shall be taken down at once, each deletion a job of the change queue: every forecast and notice of weather [WTH-TST-008, WTH-CAN-013], and every check-in call and notice of attendance [ATT-TST-029].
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
  - [COR-TST-022] One Discord refuses is reported as [COR-QUE-051] has it.
- [COR-TST-023] The reply to whatever swaps them shall tell the member to reload Discord before using them, and that a reload clears the replies only they can see. One Discord refused changes nothing and carries no such notice.
  - [COR-TST-024] A restore, a factory reset under test mode, and "bot init" where test mode was kept swap nothing. Their replies say that a restart is required, and to reload Discord after it.
- [COR-TST-025] A restart, or `!sync`, while no server is claimed shall take both off every server the bot is on.

### Advancing
- [COR-TST-026] "test-mode advance" shall run the next event due, at once, in the order the events would have come, without altering the moment any of them is set for.
  - [COR-TST-027] The events are weather's phases and notices, the check-in's call, last notice and deadline, a round's start, and the clean-ups of the day after a round.
  - [COR-TST-028] Only a season being raced has any.
- [COR-TST-029] The step is asked of the change queue, and the reply says that it is on the queue, or that it was not due where the queue drops it.
  - [COR-TST-030] With the results module off the reply names a round's start and not its submission.
  - [COR-TST-031] It is recorded in the log channel, naming the member, the step, the division and the round.
- [COR-TST-032] A step already run shall be passed over though its timer remains, and the next one due run in its place. It shall never answer that a step already run was not due.
  - [COR-TST-033] A weather step of a round whose race has been run is passed over, and named in the reply every time [WTH-TST-006].
- [COR-TST-034] A round called off is offered the three events it keeps [COR-CAN-026], each while its notice is still owed, and then the taking down of its notices. The reply names the notice and the channel it goes to.
  - [COR-TST-035] Its own time is not offered where neither a results channel nor a standings channel is set, nor anything of it once its division is cancelled.
- [COR-TST-036] It shall be refused while a round's submission is open and waiting for its results [RES-TST-005].
- [COR-TST-037] With nothing left it shall say so.
- [COR-TST-038] Test mode does not stop the clock. Every timer still runs at its own moment, save as the next two rules have it.
- [COR-TST-039] With the results module on and the weather module off, no round's start is armed under test mode: "test-mode advance" opens each submission in its turn.
- [COR-TST-040] A restart under test mode posts no late call, no late last notice and no late notice of a cancelled round, and opens no submission. "test-mode advance" does [ATT-TST-028, RES-TST-004, RES-OUT-048].

### The former-driver flag
- [COR-TST-041] "test-mode set-former-driver" shall set any driver's former-driver flag, to true or to false. It can be set by hand in no other way.

### Drivers created by test mode
- [COR-TST-042] Test mode shall provide drivers with no Discord account, so that a division may be filled and raced.
- [COR-TST-043] One is created from a name alone, at Not Signed Up, with no seat, no signup and no nationality. It then signs up, by the wizard answered for it by a league admin or with others by [COR-TST-062], and is placed as any driver is. With the signup module off it is placed straight from Not Signed Up.
- [COR-TST-044] Its identifier shall be drawn from a range above any a real account can hold. One added singly takes the next above the highest held that no signup was ever made under.
- [COR-TST-045] Its name shall be held to the rules of a division's name [COR-DIV-010].
- [COR-TST-046] It shall never be granted or lose a Discord role.
- [COR-TST-047] Every "driver" command shall act on it as on a real driver, in any stage they allow. A command that names it shall refuse text naming no driver, quoting it.
  - [COR-TST-048] "driver reassign" shall refuse it on either side, and a list of placements names it by mention alone.
  - [COR-TST-049] It is held to what a template can draw as any driver is [COR-PLC-014].
- [COR-TST-050] It shall be named by its test name, never by its identifier: in the reviews, in the list of unassigned signups and its export, and wherever a season's end names it.
  - [COR-TST-051] In the penalty and appeals reviews its test name stands beside its mention, wherever a driver is named.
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

<!-- Below: the former text, until every section above is in place. -->

This document specifies what the bot is before any module is switched on: the league it runs
for, the seasons it holds, and the divisions, rounds, tracks, teams and drivers a season is
built from. These concepts cannot be disabled and every module is built upon them.

Each module's own document specifies that module. Where this document names a module it names
it only to place it; the rules governing it belong to its own specification.

## Concepts
- League: one Discord server. One bot serves one league, and every record it keeps is that league's.
- Season: one championship a league runs, numbered, raced on a stated edition of the game.
- Division: one championship within a season, holding its own drivers, its own calendar, its own role and its own channels.
- Tier: the standing of a division within its season. Tier 1 is the highest.
- Round: one race weekend in a division's calendar.
- Round format: the shape of a round's weekend, being one of normal, sprint, endurance or mystery. A message a league reads shall name a format as Normal, Sprint, Endurance or Mystery, save where it lists the values a manager is to type.
- Session: one part of a round that is qualified or raced. The sessions of a round follow from its format and are configured by nothing else.
- Track: one circuit the bot ships knowledge of.
- Team: a constructor a driver races for. A team holds seats.
- Seat: one place in a team, held by at most one driver.
- Driver: a person who holds a driver profile upon the server.
- Principal division: the highest tier division in which a driver holds a full-time seat, being the one division a rule names where the driver holds seats in several.
- Module: an optional part of the bot, switched on by a league admin.
- League manager: a member holding the manager role, who commands the bot in the interaction channel.
- League admin: a member holding the league admin role, who governs the bot upon the server and may undo a league entire.

## The league on a server

### Setting the bot up
- A single initialisation command shall establish the bot upon a server, taking four settings at once: the manager role, the league admin role, the interaction channel and the log channel.
    - The manager role is the role a member shall hold to command the bot at all.
    - The league admin role is the role a member shall hold to govern the bot and to do what may undo a league entire.
    - The interaction channel is the only channel in which the bot accepts commands.
    - The log channel is where the bot records what it did, what it could not find, why something fell back, and what failed.
- The bot needs of the interaction channel View Channel and Send Messages, and Attach Files where a lineup or calendar picture is on, a season's reviews posting their report and pictures there; and of the log channel View Channel and Send Messages. Both the initialisation command and the command setting each channel shall refuse a channel lacking any of them, as Channels sets out. Initialisation judges both channels when it is asked and again as it claims the server, and its refusal shall name each permission missing, claim nothing, and be written to the host's log alone, as The record of what changed provides. A server already claimed is answered that the command runs once, and neither channel is judged. Decided 2026-11-18 (#570).
- The initialisation command shall run once. A second run shall be refused rather than overwrite what stands, and shall name the commands that change a single setting.
- One bot shall serve one league. Initialisation claims its server while the bot serves none, and initialisation upon any other server shall be refused, saying that the bot already serves a league elsewhere.
    - Initialisation upon a server after a pack shall claim that server and set the four settings afresh. It shall keep what the pack kept, test mode and the modules' settings among it.
- Upon any server but its league's, the bot shall refuse every command and act on nothing that happens there. It shall stay in that server rather than leave it.
- While the bot serves no server, after a pack or before its first initialisation, it shall refuse every button and form it has posted, wherever it is pressed, and shall take no command but initialisation and the four single-setting commands.
- Each of the four settings shall have a command changing that setting alone.
    - The manager role or the league admin role set to the role it already holds shall be answered that nothing changed, recorded in the log channel as nothing changed, with no audit entry. A channel set to the channel it already holds is refused, as Channels sets out. Decided 2026-11-06 (#283).
- The initialisation command and the four single-setting commands are a league admin's, and shall run from any channel, holding either role being no part of it. They are what repairs the four settings, and a deleted channel or a withdrawn role would otherwise be unrepairable.
    - These five commands alone shall additionally accept the server's administrator permission in place of the league admin role. They are the only way back for a server that has no league admin role — one that was configured before the role existed, or one whose role has been deleted — and without them such a server could never gain one.
- A server holding no league admin role shall refuse every league admin command, and the refusal shall name the command that sets the role. It shall not fall back to the administrator permission: a league that has not chosen the role has not decided who may undo it.

### Who may do what
- A driver shall need no role, save the league's base role to sign up, and no channel. A driver reaches the bot through the buttons it posts and through their own channels.
- Two tiers of authority shall govern every command, and every command shall sit in one of them and no other.
    - **A league admin** shall hold the league admin role. A league admin governs what the bot is upon the server, and everything that may undo a league entire: initialising the bot and repairing its four settings, packing the bot for another server, enabling and disabling a module, and every command of test mode, save the test-mode forms of `/driver` and `/signup`, which keep the member forms' tiers, `start` excepted.
        - A command destroying what a league is built from shall be a league admin's, where nothing puts it back: deleting or cancelling a division, a round or a season, completing or aborting a season, removing a team, sacking a driver, deleting the bot's own messages, amending the results of a round already final, approving an amendment of a season's points, and deleting a points configuration. A command whose undoing is another command — closing a signup window that may be opened again, unassigning a driver who may be assigned again, rejecting a driver who may sign up again, discarding an amendment not yet approved — is a league manager's.
        - Moving a driver and releasing a driver from a division shall be a league manager's, though a release is not put back by any command. Both are the running of a championship already under way.
        - Arming the timed work of every round of the season again at once, `/season rearm`, shall be a league admin's, though it destroys nothing: it is a sweep of the whole season, where the same for one round or one division, `/round rearm`, is a league manager's. Decided 2026-12-04.
    - **A league manager** shall hold the manager role and shall command the bot in the interaction channel. A league manager runs the league: its seasons, divisions, rounds, tracks, teams, drivers and seats; the configuration of every module and the templates and artwork it draws from; the channels each division posts to; and the results, standings, verdicts, check-ins and signups that follow.
- Where this specification does not state a tier, the command is a league manager's.
- The factory reset alone shall stand outside both tiers. It shall be the Discord server owner's, and nobody else's, whatever roles or permissions they hold, and shall run from any channel. It is the one exception to every tier being a role the league configures.
- **Both tiers shall be roles the league configures, and a permission of the server shall be a route to neither.** A permission is a property of the Discord server and is given for reasons that have nothing to do with a league; a tier is a property of the league. A member may run a championship without being trusted to restructure the server, and may administer the server without being anywhere near the championship.
    - The sole exception is the initialisation command and the four single-setting commands, which the section above sets out.
- The league admin role shall carry the league manager's tier within it. A member holding it shall command the bot without also holding the manager role, a league admin being able to do everything a league manager may.
- A league admin's command shall be given in the interaction channel, save the initialisation command and the four single-setting commands. Those alone repair the settings the channel itself depends upon, and shall run from any channel.
- A channel the bot opens to the manager role shall be opened to the league admin role on the same terms, so that a league admin may read what they are entitled to act upon.
- A tier shall govern the action and not the command alone. Where the bot offers an action through a button of its own, that button shall ask the tier its action belongs to, which may be higher than the tier of the command that posted it.
- A button the bot offers a driver in their own channel shall ask nothing, a driver needing no role.
- A button of the hub's panel shall ask nothing: whoever can see the hub may press it.
- A command given in a channel other than the interaction channel shall be refused, and the refusal shall be seen by the member alone.

### The league's roles
- Two roles shall describe a member's standing in the league, whichever modules are enabled: the **base role**, held by the league's members, and the **driver role**, held by its drivers.
    - The base role shall be granted by the league and never by the bot, save where it is replaced as set out below. A module that reads it states what it governs.
    - The driver role shall be granted when a driver's signup is approved, and revoked whenever the driver returns to Not Signed Up. With the signup module off no signup is approved, and the driver role shall be granted instead when the driver's placement is confirmed, where the league has set one. Decided 2026-11-24 (#624).
- Each shall be set by a command of its own, a league manager's. The command shall acknowledge at once that the change is under way, then update that reply once it has run.
    - The driver role shall be one the bot can grant. The command setting it shall refuse `@everyone`, a role managed by Discord or a bot, a role at or above the bot's own highest, and any role while the bot lacks the permission to manage roles, saying why.
- Neither shall be required unless a module requires it. The signup module requires both, as its own specification sets out.
- Either set to the role it already holds shall change nothing: it shall be answered that nothing changed, recorded in the log channel as nothing changed, with no audit entry, and neither the hub's permissions nor, for the base role, the signup channel's shall be set again. Decided 2026-11-06 (#283).
- Confirming a season's configuration shall fix both until the season ends. A driver role changed mid-season would leave every driver holding the old one, the season's end revoking only the new.
    - A role no longer on the server may nonetheless be replaced while it is fixed. The replacement shall be granted to every driver — every driver who is not a test driver and is Unassigned or Assigned — the base role included, and every driver it could not be given to shall be named. With the signup module off, a replaced driver role shall be granted only to the drivers holding a committed placement in the live season, a driver not yet confirmed being given it as their placement is confirmed. Decided 2026-11-24 (#624). A replaced base role shall remind the league that its other members need it too. Decided 2026-09-22.
        - Where the grant itself cannot be carried out, the role shall still be saved, its failure alone recorded in the log channel, and the reply shall say that the role is saved but could not be given to the drivers, to give it to them by hand; a replaced base role's reply shall still remind the league that its other members need it too. Decided 2026-11-06 (#283).
    - A role never set shall stay unset until the season ends.
- Disabling a module shall clear neither. A pack shall clear both, a role belonging to its server.

### Channels
- Four channels shall be configured for the server — the interaction channel, the log channel, the hub channel and the signup channel — and eight for each division: its weather forecasts, its lineup, its calendar, its results, its standings, its verdicts, its check-in calls and its attendance.
- A channel shall serve one purpose upon a server. Every command setting a channel shall refuse a channel already set as any of the others, and shall name what holds it.
    - The rule holds across the whole server and not within a division alone. Two divisions shall not share a channel for the same purpose.
    - A command setting a channel to the value that setting already holds shall be refused in its own terms, nothing being changed by the refusal.
    - The check shall be made before anything is written, so that a refusal leaves the configuration exactly as it stood.
    - A channel recorded against a completed or cancelled season shall not be held to this rule.
    - A channel kept by a module that is switched off shall not be held to this rule. Another setting may take it, and the module shall give it up: switching it back on shall clear it from the module and name it as a channel to set again. Of two switched-off modules holding one channel, the first switched back on keeps it. Until then, the module's lines in the placements review may still show a channel another setting has taken. Decided 2026-11-17 (#449), 2026-11-18.
- Setting one of a division's channels shall say whether it was set for the first time or moved from another channel, so that a manager who meant a fresh assignment notices having moved an existing one. Decided 2026-09-24 (#212).
- A command setting a channel shall refuse one where the bot lacks a permission that channel's use needs, naming each permission missing in Discord's own words and saying that nothing was changed. Decided 2026-11-18 (#570).
    - The needs are those the owning specification states: Setting the bot up for the interaction and log channels, The hub for the hub channel, What confirming placements requires for a lineup and a calendar channel, and each module's own specification for its channels. Attach Files is needed only where the league's picture choices, as they stand when the channel is set, could post a picture to it.
    - The check shall come after the refusals of a channel another setting holds and of the value the setting already holds, so that those are answered in their own terms, and before anything is written, so that a refusal leaves the configuration exactly as it stood. It is recorded as any refusal is.
    - The check shall be made when the command is asked and again as the change starts. A channel deleted while the change waited shall be refused as no longer on the server.
    - Where the bot cannot tell, because the server is not to be had or Discord answers with an error, the channel shall not be refused and shall be set. The signup channel alone is excepted where the server is not to be had: its permissions cannot be set without the server, so the command shall fail with nothing changed and the member told to run it again.
    - Switching an output to a picture, and enabling the image module with outputs already switched on, shall judge the channels those outputs post to on every permission their use needs, Attach Files included, and refuse the change where any lacks one or is gone from the server, as the image specification sets out. This is an exception to the rule just above: here, where the bot cannot tell, nothing shall change and the member shall be told to run the command again. The channels of a module that is switched off, of a cancelled division and of a completed season are passed over. Decided 2026-11-18 (#570).
- A list whose items carry a bullet, in any message the bot sends, shall be written as a Discord Markdown list, each item opening with a dash, which Discord shows as a bullet point; no bullet character shall be typed. Decided 2026-12-22 (#642).
- A member's name, whether their display name or their username, shall be written in code wherever the league's members at large cannot read the text, so that it shows as it is written and not as Discord would format it: `_liam_` keeps its underscores. That is the log channel, a reply seen by one member alone, a channel the bot opens for a review, and a driver's signup channel. Decided 2026-12-22 (#901).
    - A post or an answer members at large can read shall give the name as plain text, among them `/team lineup` made public and the unsettled signups a placements review names. A picture, a file, and the choices of a menu or of a command's option show no formatting, and shall give it as plain text too.
    - A driver created by test mode has a name that can hold no formatting (Fake drivers and rosters), so a text naming only such drivers may leave the name as plain text.

### The hub
- The hub is the one channel every member of the league may use. A league need not set one.
- The hub channel shall be set by a command of its own, a league manager's. The command shall acknowledge at once that the change is under way, then update that reply once it has run. Setting it shall set who may see it and post the hub's panel there.
- The bot shall need of the hub channel View Channel, Send Messages, Embed Links, Manage Channel and Manage Permissions, the last two to set who may see it, and the command setting it shall refuse a channel lacking any, as Channels sets out. Decided 2026-11-18 (#570).
- The hub channel shall be visible to holders of the base role, or to every member where the league has set no base role, and to holders of the manager role and the league admin role. Nobody but the bot shall post in it.
    - Where the base role is set but no longer in the server, the hub shall stay closed to members, and the command setting it shall say so.
    - Changing the base role, the manager role or the league admin role shall set the hub's permissions again.
    - The base role, the manager role or the league admin role set to the role it already holds shall change nothing: it shall be answered that nothing changed, recorded in the log channel as nothing changed, with no audit entry, and the hub's permissions shall not be set again. Decided 2026-11-06 (#283).
- The bot shall keep one panel in the hub channel. It shall be brought up to date whenever a module is enabled or disabled, and posted again where it has been deleted, at the latest when the bot next starts. The panel shall be brought up to date and posted as a job of the change queue, and the bot's start shall ask the queue for it. Its buttons shall work across a restart.
- The panel's options shall be the modules', save About below. Core shall add no other; each module's specification states what it adds, offered while that module is enabled. A panel offering nothing shall say so.
- Core shall add one option, About, offered always and placed after every module's option. Decided 2026-09-22 (#258).
    - A press shall answer the presser alone with the bot's name, the version it is running, the date and time that version was made, and a link to the project's repository. It changes nothing and shall record nothing.
    - The version shall be the one the bot read when it started, never looked up at the press: a release, as `v0.5.0`, or the latest release followed by the number of changes merged since it, as `v0.4.0-230`. Where it could not be told, the answer shall say the version is unknown.
    - The date and time shall be those of the last change the version holds, read when the bot started, and shown in each member's own time zone. Where they could not be told, the answer shall leave them out.
- A press on an option no longer offered shall be refused, seen by the presser alone, and the panel brought up to date.
- Moving the hub to another channel shall post the panel in the new channel and then delete it from the old channel, each a job of the change queue, and remove the permissions the bot set in the old one.
- A permission Discord refuses once the channel is set shall be reported, and shall not undo the setting. A panel Discord refuses, or cannot post, stops the change queue as any post does, and the setting stands.

### The record of what changed
- Every change to a league's configuration shall be recorded twice: as an entry stating who made it, when, in which division where one applies, what changed and from what to what; and as a line a person can read in the log channel.
- A line in the log channel shall name the member, the command and its outcome, and shall state beneath it the values that were set, each in words a league reads, never by a column's name, a stored code or a database id. Decided 2026-12-08 (#803).
    - A setting that changed shall state beside each value it set the value it replaced, as "(was …)", or "(was not set)" where it held none; a setting found already holding the value asked for shall state that value alone. Decided 2026-12-08 (#803).
- A decision a person makes on a driver's signup — Approve, Reject, Request Changes, a manager's choice of the field to correct, the driver's own withdrawal and a manager's cancellation — shall also be recorded as an entry, naming who made it, the driver, and the state the driver left and the state they reached, as the reject command and the sack command are. An ending the bot makes itself writes none. Decided 2026-11-18 (#502).
- Every command, button and form that changes something, or tries to, whoever uses it, shall record every outcome in the log channel: its success, its refusal and its failure, and, where it asks for a confirmation, that confirmation cancelled, left to lapse, replaced by a newer one or closed by a change to what it was drawn from. A view, a list, a preview and the hub's About change nothing and shall record nothing; a preview records no outcome of its own, save a failure, which is recorded as any command's is (a fault in the bot met while drawing any one of its pictures ends the whole preview, with none of them sent), and a problem found in drawing it is still reported in the log channel, as the image specification provides. Decided 2026-09-28; a preview's failure decided 2026-11-19 (#454).
    - A refusal shall be recorded as one line naming the member, what was refused and why. A cancel shall name the member who cancelled, and a lapse the member who started what lapsed, each with what became of it and what to do next beneath it. Where a factory reset is cancelled or left to lapse and the bot holds no server configuration (it was packed, or never set up), there is no log channel of the league's to write to, and the host's log alone shall record it. Decided 2026-12-14 (#830).
    - The member shall be named by their display name on the server, in code, and their mention. A member no longer on the server shall be named by their mention alone.
    - A refusal to someone on another server, to a command used in a direct message, or made before the bot is set up, when there is no log channel, shall be written to the host's log alone, the member being answered as ever. Decided 2026-09-29.
    - A command that changes nothing because nothing was asked of it, such as a form submitted unchanged, shall record that nothing was changed.
    - A results paste into a submission channel is a message, not a command, and this rule does not reach it. Decided 2026-09-29.
    - An answer typed into the signup wizard is a message, not a command, button or form, and this rule does not reach it beyond a refusal: an accepted typed answer records nothing, and one the wizard turns away records that refusal, and so does a message turned away because an earlier one of the member's is still waiting its turn (How a change is carried out). An answer given by pressing a wizard button is a button press, and records the answer. Decided 2026-09-30.
- Every private panel that offers a manager one decision, a confirmation or a choice — `/round amend`'s, a round's, a division's or a season's cancellation's, a season's abort's, a pack's, a factory reset's, disabling the results module's or the attendance module's, a restore's and the backup question put before a season's placements are confirmed being examples, and each module's own the same — shall be closed in place once it is answered, cancelled, refused for the state of what it acts on, replaced by a newer one on the same thing, closed by a change to what it was drawn from, or left to lapse: its text shall be replaced by what became of it, with no buttons left, and a cancel shall say there what became of it, a refusal its words, and a lapse what became of it and what to do next, and none in a message beside it. A press refused as not the member's own leaves the panel as it stands. A second press arriving before the first has closed it shall be refused, saying the confirmation has already been answered, and recorded. Decided 2026-12-01 (#750).
    - A lapse and a "Keep it" shall say that nothing was done from that confirmation, or from that choice, and shall claim nothing of how things stand, since the same change may have been made another way meanwhile, as signups are closed by disabling the module while a `/signup close` confirmation stands open. A panel offering "Keep it" and left to lapse shall read "⏱️ This confirmation lapsed. Nothing was done from it. Run `/signup close` again if it is still needed.", and beneath its cancel or its lapse in the log channel shall stand "Nothing was done from this confirmation. Run `/signup close` again if it is still needed.", each naming its own command, or the button to press again. What to do again shall also name what the confirmation was about in these cases: the round and its division for a round's cancellation, the division for a division's, the points configuration being removed and the module being disabled. Decided 2026-12-25 (#979).
    - One such panel shall be open on one thing. A new one shall replace an older one open on the same thing, whoever opened it: the older shall close in place with no buttons, reading "ℹ️ A newer confirmation has replaced this one. Nothing was done from this one.", and shall record no cancel and no lapse, then or at the next start. One line shall record it, naming both members, "↪️ `/round cancel` started by … was replaced by a newer one from …", with "Nothing was done from the older one." beneath. A panel already answered keeps the text of its answer. The same thing is the same act on the same target: panels on different things, such as cancelling round 2 and cancelling round 3, or cancelling round 3 and amending round 3, stay open side by side. A setting holding one value is one thing whatever value is asked, the no-show penalty and the daily portraits among them. Two `/round amend`s of one round asking for different changes both stay open, and two asking for the same change are cut to the newer. Where a factory reset's panel is replaced and the bot holds no server configuration, the host's log alone shall record it. Decided 2026-12-25 (#922).
    - A command that destroys what cannot be had back — cancelling a round, a division or a season, aborting a season, a pack and a factory reset — shall ask for no word to be typed. Where it would be refused, it shall be refused at once, with no panel to press. Otherwise it shall offer such a private panel, naming what will be destroyed and ending "**This cannot be undone.**", with a button naming the act ("🗑️ Cancel round 3", "🗑️ Cancel the division", "🗑️ Cancel the season", "⛔ Abort the season", "📦 Pack", "💥 Erase everything") beside "Keep it", standing for two minutes. Only the member who ran the command may press either; a press by another is refused as above. Nothing shall be done until the act's button is pressed. It shall close the panel reading "✅ Confirmed. The outcome follows.", and the change shall be judged again as it comes up to run, as every request is. "Keep it" shall close the panel reading "↩️ Kept. Nothing was done from this confirmation.", change nothing, and be recorded as a cancel. A lapse shall change nothing and be recorded, and be recorded as lapsed at the next start where the bot stops with the panel open (When the bot stops). Decided 2026-12-14 (#830); the closing words decided 2026-12-25 (#979).
    - Every other private panel that asks a manager for the one decision, to go on or to keep things as they are, takes the same look, its question staying specific to what it is about: `/round amend`'s, a restore's, the clearing of the bot's old posts, disabling the results module's or the attendance module's, removing a points configuration, approving the amendment of a season's points, changing the no-show penalty, clearing a review's staged penalties or corrections, closing signups, and switching the daily driver portraits on. Each shall offer a button naming its act, led by an emoji of its own ("✏️ Amend round 3", "♻️ Restore", "🗑️ Delete the old messages", "🔌 Disable both", "🔌 Disable and delete the results", "🗑️ Remove it anyway", "📝 Approve the changes", "⚖️ Change the penalty", "🗑️ Clear and proceed with no penalties", "🗑️ Clear and proceed with no corrections", "🔒 Close signups", "⏰ Enable daily updates"), beside "Keep it". The act's button is red, save "⏰ Enable daily updates", which destroys nothing and is green. It shall close the panel reading "✅ Confirmed. The outcome follows.", or, for a restore, which does its work itself, "♻️ Staging the restore…". "Keep it" shall close the panel reading "↩️ Kept. Nothing was done from this confirmation.", change nothing, and be recorded as a cancel; a lapse is recorded as it is for every panel. Only the member who ran the command may press either, save on a review's two clearing panels, which any league manager may; a press refused as not the member's own reads "⛔ Not your action." and is recorded under the command's name. A panel offering three answers, the backup question, or a choice of sessions, `/results rounds amend`'s, keeps its own. Decided 2026-12-15 (#830); the closing words decided 2026-12-25 (#979).
- A press on a button or menu that nothing answers any longer, because its panel has closed or the bot has restarted since, shall be answered and recorded, naming the member and the control, and never left to Discord's "This interaction failed". On a private message its text shall become "⛔ This is no longer in use. Nothing was changed.", with no buttons; where Discord will not make that edit, and on a public message, the member shall be refused privately and the message left as it stands, since others may hold live buttons on it. A press from another server, or made while no server is claimed, shall get that refusal as any button's does. A press made while the bot is still starting, which the start-up has not yet ended within the couple of seconds Discord keeps it open, may be of a button that is live once the start-up is over, so it shall not be called no longer in use: the member shall be told privately "⏳ The bot is starting. Try again in a moment. Nothing was changed.", the press recorded, and the message and its buttons left as they are; a press the start-up ends in time for goes to the button's own view. Decided 2026-12-01 (#750).
- A mention written into the log channel shall not notify anybody, save the league admin role named in the notice of a stop (How a change is carried out).
- A record too long for one message shall be divided across as many as it requires.
- A line the log channel cannot take shall be kept and delivered later (below); no other post shall be. Every other message the bot posts, edits or deletes is a job of a change: a calendar, a lineup, an attendance sheet, a results table, the standings, a forecast, a check-in call and what follows it, a notice, the hub's panel, a season's review, each question put to a member in a channel the bot keeps for one conversation, and the creation and deletion of those channels. One that fails shall stop its lane of the change queue and be tried again on its schedule (How a change is carried out). Decided 2026-10-10; 2026-10-13, "Everything but log lines and replies".
    - Five things are not jobs, so a refusal of any stops no lane: a log line; a reply to a member's command, button or form; the notice of a stop; a factory reset's clean-up and its progress and closing messages; and the note given to a member who types into a conversation's channel while an earlier message of theirs waits its turn, with the deletion of that message. A log line is kept and delivered later, as above, and the notice of a stop, which the queue posts itself, is kept and posted again (below); a refusal of the other three is lost and not tried again. Decided 2026-10-13.
- A line the log channel cannot take shall still be kept and delivered later, and the member whose command, button or form the line records shall be told so, seen by them alone, once however many of their lines fail, and after their reply where they have not yet been answered. Where no member's interaction can still be answered, the host's log alone shall record it, and the bot shall post nothing in the interaction channel. Decided 2026-10-01.

### When a command fails
- A command, button or form that fails before it finishes shall tell the member who used it, seen by them alone, naming what failed, that the fault lies in the bot and not in anything the member entered, that it did not finish, and that it may have been partly done. The reply shall not name the exception.
    - A command that undoes itself on failure shall say, in place of "may have been partly done", what became of the change and what to do next — that the module is still off, that nothing from the paste or the import was saved, that nothing was saved and what to run again, that the test driver was not added. Decided 2026-09-28; 2026-10-22.
    - A results amendment's fault is not a reply of its own but a stopped job: the stop notice names the kind of fault in plain words, as every stop notice does (see How a change is carried out), with Retry and Discard, and nothing is undone by it. Decided 2026-10-20.
- The failure shall be recorded in the log channel, naming the member, the command, button or form, and the kind of fault. The full detail shall go to the host's log alone.
- Either shall be made though the other cannot be.
- Where the bot's handling of something that happens on Discord fails — a message typed, a member leaving, the bot connecting — there being no member to answer, one line shall be recorded in the log channel naming the event and the kind of fault and saying that the detail is in the host's log, and the full detail shall go to the host's log alone. The line shall be kept and delivered later, as any line the log channel cannot take. Decided 2026-11-10 (#283).
- Where a timed job or the bot's own background work fails — a round's timed job, the daily portrait refresh, the wait for a manager's reason, the retrying of the lines the log channel refused — there being no member to answer, one line shall be recorded in the log channel naming the job and the kind of fault and saying that the detail is in the host's log, and the full detail shall go to the host's log alone. The line shall be kept and delivered later, as any line the log channel cannot take, save the line for the retrying of the lines the log channel refused, which is not kept (When the bot stops). A job that repeats shall run again at its next time, one failing run stopping nothing. A fault in one portrait that cannot be fetched or written is not a fault of the refresh as a whole: it is handled as the image module's specification sets out. Decided 2026-11-17 (#453).
- Where such a step of the bot connecting, a catch-up after a restart (When the bot stops), fails for some rounds and not as a whole, the line shall name each of those rounds as a league reads it, "round 2 in **Pro**", joined with commas and "and", and a round whose rows are gone as "a round no longer there"; the faults themselves still go to the host's log alone. A step that fails as a whole, an unreadable database for one, shall be reported by the line above, naming no round. Decided 2026-11-14 (#287).

### How a change is carried out
- A change a member asks for shall be acknowledged at once as under way, and the acknowledgement updated with its outcome once the change is done; an outcome that arrives after the acknowledgement can no longer be updated shall be recorded in the log channel alone, save for the confirmation of a season's placements, whose outcome, whether it was carried out, refused as it came up to run, or discarded by a league admin before it began, shall then also be told in the channel the review was read in (see Confirming placements). A change that deletes the channel its acknowledgement stood in, the acknowledgement going with it, shall not try to update it, nor record that as a fault: its outcome, as well as being recorded in the log channel, shall be told in the interaction channel as one line naming what the change was done to and who pressed, nobody pinged. Decided 2026-10-06, "Keep the public notice" and "Tell the review's channel too"; 2026-10-07, "Tell the review's channel"; 2026-11-30 (#705). Changes shall be carried out in order, one at a time on each lane (below), and a change cut off by a stop shall be finished when the bot starts again. A request the bot cannot carry out shall be refused at once, saying why, save a check-in answer the lock bars: it is acknowledged like any other and refused when its save runs, so that the press is kept, as the attendance specification sets out [ATT-ANS-014, ATT-ANS-028]. A request repeating a change that has not started, with nothing else asked for since on its lane, shall be refused, saying so, as shall a change that can only be done once and already has been. A change meant to be repeated shall not be refused. Among them are a division's calendar and a division's results posted again on demand, and each lineup and attendance sheet the bot posts again after a change to the drivers or an attendance sync. A message the bot would edit or delete that was already deleted by hand shall be left gone, and an edit that finds it gone shall be recorded in the log channel. Decided 2026-09-25.
- During the catch-up after a restart (When the bot stops) the "at once" of this section, here and wherever a module's specification restates it, is not kept for what is asked of the queue: a member's request shall be shown by Discord as in progress, where the bot has not already acknowledged it, and answered, as under way or as refused by the queue, once the catch-up ends, after every change the catch-up made on its lane; a change a Discord event asks for shall be queued after them. A command's own refusal, made before it asks anything of the queue, and a reply that changes nothing shall still come at once. A command that sets something and is answered off the queue (`/bot pack`, `/bot factory-reset` and the `/test-mode backup` commands that change something) shall wait for the catch-up to end before it does anything but check who asked, Discord showing it as in progress meanwhile, and then act and answer as at any other time. Decided 2026-11-11 (#440).
- The queue shall be one list of jobs, each change on a lane and each lane carried out in order. Each step of a change shall be a job with a number of its own, never reused (a restored state and a factory reset carry the numbering on, so the next job is numbered above every job the bot has numbered), and a member's request, acknowledged once, shall be acknowledged with the number of its first job. If any one job fails, whether because Discord failed or for any other reason, its lane shall stop until that job is cleared, and nothing behind it on that lane shall run, save for a league's settings below. A change asked for while its lane is stopped shall be acknowledged, added to the back of the lane, and shall say that the lane is stopped at which job. A member's change refused when it comes up to run shall be refused as ever, and the lane shall go on; a change the bot asked for, whose check then refuses it or cannot be made, shall stop its lane as a failed job does. Decided 2026-10-02.
    - A change to one of a league's settings, and work that follows it which the setting does not need (checking it against the templates, arming or removing a timed job), shall not stop its lane when it fails. A setting that fails saves nothing, and its member is told so and to ask again, whether the fault is in its save or in its check as it comes up to run; work before its save that the save waits on, such as a module's kept channels checked before it is switched on, is part of the setting, and a fault in it saves nothing in the same way, while it may also end the setting refused; work before the save that changed something on Discord, such as the permissions a module puts back, is taken back where a later step or the save does not go through, and what cannot be taken back is told in the reply and the record of the failure; work after it leaves the setting saved and says what was not done. Each is recorded in the log channel as a failure naming the kind of fault, and the lane goes on. A change the bot asked for keeps the rule above. Decided 2026-10-22, "Every settings command" and "As a failure".
    - A setting whose change recalculates and posts as the attendance module's "attendance sync" command does — an attendance penalty changed while a season is ongoing — shall follow the sync's rule for its posts instead: a sanction announcement, lineup or sheet Discord refuses shall stop the lane as any failed job does, an announcement lost being worse than a lane held. Its check, its save and the work before its posts keep the rule above. Decided 2026-11-13.
    - Initialisation keeps the same rule, though it is not one of a league's settings: one that fails saves nothing, its member is told so and to run it again, and the lane goes on, there being no league admin role yet to clear a stop. With no log channel yet, the failure is recorded in the host's log alone, and the reply shall say so. Decided 2026-11-06 (#283).
    - The roles that follow a driver or team command's change to a driver's seats, state or account, or to a team's role, shall not stop the lane where Discord refuses to give or take them: the change stands, and its reply and its line in the log channel name, in plain words, each role not given or taken, to be put right by hand. The roles an attendance sanction moves are the attendance module's, and are not held to this. Decided 2026-11-01 (#283).
    - The swap of the `/driver` and `/signup` commands that follows a change of test mode, as set out under Test mode, shall not stop the lane where Discord refuses it: the change stands, and its reply and its line in the log channel say that the `/driver` and `/signup` commands could not be changed and will be put right when the bot next restarts, never that the change is to be run again. It follows a change switching test mode on or off, and a test season's completion, abort or cancellation. Decided 2026-11-23 (#600).
    - Taking a signup's buttons down shall not stop the lane where Discord refuses it: a question the driver has answered keeps only its Cancel Signup button, a review panel a fresh one replaces loses its buttons, a correction's field choices lose theirs once one is chosen or the five minutes lapse, and when the signup ends every button the bot left in the driver's channel goes. The answer, the fresh panel and the closing stand, and one line in the log channel names the driver's channel and says the buttons could not all be removed and that a press of one is refused; a message found gone is recorded in a line of its own, as above. A review panel a fresh one has replaced never acts, though Discord left it its buttons: a press on it is refused and recorded. Any other fault still stops the lane. Decided 2026-11-30 (#747).
    - Taking the buttons off a private confirmation shall not stop the lane where Discord refuses it: the outcome stands, and one line in the log channel names the member and the command, or the panel as it is named where no command opened it, and says the confirmation's buttons could not be removed and that a press of one is refused. Decided 2026-12-01 (#750).
    - Noting a panel as open, and as ended, is the bot's own bookkeeping on the league's lane: it shall give no acknowledgement and write no line of its own. Where its job fails the lane stops with the usual notice, naming it in plain words as "recording that a confirmation opened" or "recording that a confirmation ended", for the command's confirmation, or for the panel as it is named where no command opened it, and the member who opened it, and it may be discarded, losing at most one line of the log. Discarding the note that a confirmation ended may make the next start record that confirmation as lapsed, though it was answered, replaced or closed by a change, and the notice shall say so: "Discarding it may make the next start record this confirmation as lapsed." Decided 2026-12-01 (#750).
    - A setting that repairs the bot overtakes a stopped job at the head of the league's lane, so that a repair may land before a change asked earlier. These are the log channel, the interaction channel, the manager role and the league admin role, without which a league may be locked out of commanding the bot or lose its log channel; and every setting that points the bot at a channel — the hub channel, the signup channel and each of a division's channels — since the notice of a job stopped for want of a channel names that setting as its remedy. The stopped job stays stopped, every other change still waits its turn behind it, and the lane still carries out one change at a time; a repair asked while the lane is not stopped waits its turn like any other change. Decided 2026-11-06 and 2026-11-09 (#283).
- There shall be a lane for the league and one for each conversation the bot keeps with members in a channel of its own: a driver's signup channel, a round's submission channel and an amendment. In this specification "the queue" is the league's lane unless a conversation's is named. Decided 2026-10-13.
    - Every job a command or a timer starts runs on the league's lane, a post or deletion in a conversation's channel among them save those a conversation's lane takes below, and so does every job a button starts that is not an answer in a conversation; so does every change of a driver's status, of a season or of anything else the league holds — the settings that repair the bot above included, save that they may overtake a stopped job at their lane's head. A conversation's lane carries its own turns alone, the answers typed or pressed in its channel and what is posted there for them. What a conversation hands the league, such as a signup sent for review, a review opening or an approval, is asked of the league's lane, and the member sees only the mark on their message until the league's work arrives. A conversation's own timers, deleting a held signup channel 24 hours after the signup ended and clearing the warning given in a locked submission channel, run on its lane. What a driver's signup hands back to that driver alone runs on their lane as well: the closing notice a withdrawal, an approval, a rejection or a manager's cancellation asks, a correction's choices and its prompt to re-submit, and the review panel, whether it is posted as the signup is submitted or as a correction's five minutes lapse, so that a refusal by Discord stops that driver's lane and no league change waits on it. A conversation that ends itself, as a submission whose every session was entered as cancelled or an amendment whose paste was refused does, deletes its channel on its own lane, so that a deletion Discord refuses stops that conversation alone; a channel's creation, and the deletion of one a league change ends, are the league's. Decided 2026-10-13.
    - A lane stops alone. A stop of the league's lane leaves every conversation to carry on, and a conversation's stop holds only that conversation, neither the league nor another conversation, until Retry or Discard clears it.
    - A change that ends a conversation, such as a season's end returning a driver mid-signup, shall mark the conversation ended: its waiting turns are found no longer due and dropped. A turn of it already stopped stays stopped until Retry or Discard, which finds it no longer due. A round's cancellation is the exception for a submission: it closes the submission; a paste already waiting there whose turn comes before the round's submission channel is deleted is refused in the channel, as the results module provides, and one whose turn comes after is dropped as no longer due, the channel and its conversation being gone.
    - A message typed into a channel the bot keeps for one conversation shall be marked at once as seen, and answered, saved and followed by the next question when its turn on that lane comes. A message typed there while an earlier one waits shall be turned away at once, with a note that the earlier answer is still waiting and this one was not taken, and deleted, the note staying. A timed window runs from when the bot showed the question, so an answer typed in time counts though its turn waits.
    - Every button press, a conversation's included, shall be acknowledged privately as under way and the acknowledgement updated with its outcome.
- A stopped job shall be cleared in one of three ways. Decided 2026-10-02.
    - The bot shall try it again 1, 5, 10, 15, 30 and 60 minutes after it first failed. After the last, the bot shall not try on its own, and a log line shall say so.
    - A league manager or a league admin shall be able to press Retry on its notice at any time but while the job is being tried, and after the hour it is the only way to continue.
    - A league admin shall be able to press Discard on its notice. That drops that one job; the request's later jobs shall run on, each checking whether it is still due, and the request's outcome shall say what was not done. Where a change's check failed before it started, Discard shall drop the whole change, unless the first job of that change is one that shall not be discarded, below, in which case Discard shall be refused as on that job; where that change is a confirmation of a season's placements and its member can no longer be told, the channel the review was read in shall be told the season was not approved or, mid-season, that its placements were not confirmed. A job whose loss could stop a season from being started or completed, or would leave the league no way to put it right, shall not be discarded. Those are: arming a season's scheduled work once its placements are confirmed, and an amended round's; opening a round's results submission, at the round's start or when a restart reopens it, and clearing a cut-short one at a restart; saving the new lineup of a round moved ahead after it started, and keeping in it the drivers of a session saved afterwards, without which its results would be judged by the wrong seats; the save of a round's, a division's or a season's cancellation; forgetting a review that was taken down; the closing jobs of a penalty review and of an appeals review, of both approvals, and the marking of a resubmission; opening an appeals review; ending a round whose every session was entered as not held; marking a round's check-in over and placing its reserves; and, for a signup, posting a driver's review panel, the lapse of a correction, the driver's choice of a correction and the timers of a signup, saving a submitted signup, and ending a signup, save the two the signup specification excepts: setting the first 24 hours of a new signup, and ending the signup of a driver who has left the server. Discard on such a job shall be refused, saying that without it the round, the season or the driver would be left as the refusal names, and to put right what stopped it and press Retry, and the refusal recorded in the log channel as any refused press is; the job shall stay stopped, and only Retry, or the bot's own tries, shall move the queue on. A change stopped at its check whose later jobs, but not its first, are such jobs is dropped whole as before. Arming a round's timed work again, the bot's after a refused cancellation or a league manager's `/round rearm`, shall be discardable, since the command puts right what a Discard leaves: the stop notice shall say that a Discard leaves the round's timed work as it stands, perhaps with none, and to run `/round rearm` once the fault is cleared, and the reply or the log channel shall say, of a round whose arming was discarded, that it was not armed again and that `/round rearm` puts it right. Decided 2026-12-04 (#718). Decided 2026-12-25 (#947), "Only Retry", for the new lineup. Decided 2026-10-08, "It shouldn't be possible to discard such a showstopper" and "Both undiscardable", and 2026-10-23, "Anything that could stop a season from being started or completed should not be discardable".
- A lane's stopping shall be recorded in one message in the log channel, with the Retry and Discard buttons, naming the job by its number, the lane's channel where it is a conversation's, what it was, the request, who asked and the kind of fault in plain words — that the bot could not read or write its database, that Discord refused or failed a request, that the bot hit an internal fault, or the reason the job gave — never the exception's type or message. Decided 2026-10-21. A later try of the bot's own that fails shall write no line; a Retry whose try fails shall be recorded, naming who pressed it. A stopped job that goes through shall say so in the log channel, and so shall a stop that clears because its job is found no longer due or its request is refused at its check; in each case the buttons shall come off. A Discard shall be recorded, naming the admin, the job and what was not done, and shall be audited. A press on a notice that its presser may not use, or whose job no longer stops the queue, shall be refused and recorded, and so shall a Retry or a Discard pressed while its job, or the check of its change, is being tried, saying to press again once the try has ended. A notice the log channel cannot take shall be kept and posted again, and the member warned as for any line it cannot take. The notice of a stop of the league's lane shall mention the league admin role, and so shall a conversation's where no other conversation's notice of a stop stands; a notice posted again after the log channel refused it shall mention it once, and the lines that follow it shall mention nobody.
- Every change to what the league holds goes through the queue, whoever or whatever asks for it, a command, a button, a timer or the bot's start. Decided 2026-10-05; 2026-10-13.
    - A press that asks for a change already in hand, whether queued, running or stopped on a failure, shall be refused where the module's specification says the change can be done only once at a time, whatever the stage the first has reached; the queue's own repeat rule, which turns a repeat away only until the first starts, is not enough for these.
    - Where a job a review stands on is discarded, the review shall be asked for again at once as a change of the bot's own, rather than left until the bot next starts; the results specification says which jobs [RES-REV-022], and none of them may be discarded. A change cut off by a stop is finished when the bot starts again, and a round or amendment whose league change is in hand, stopped included, shall be left alone by anything else that would put it back or undo it. A conversation's own waiting or stopped turns do not hold off a league change that ends the conversation.
- A standing post — a calendar, a lineup, an attendance sheet, a results table, a forecast — shall be posted first and the message it replaces deleted after, as a job of its own. A post Discord refuses, or whose channel is set and no longer on the server, shall stop the queue and be tried again as text; a deletion Discord refuses shall stop it too. A post a league admin discards shall leave the message it would have replaced standing, and a deletion discarded shall leave both, the earlier messages each named for deletion by hand, a channel's several being deleted by one job. A replaced calendar, lineup, attendance sheet, forecast, results table or standings message, picture or text, shall be deleted from the channel it was posted in, even after the division's channel for it has been changed; standings kept as text whose channel has been changed shall be posted afresh in the new channel, not edited where they stand. A lineup or attendance sheet asked for after a command, a review, an approval or a season's end, a forecast, or a check-in call, a timer's or an amendment's, whose channel is not set shall stop the queue, naming the command that sets it. Where a command makes its own change and then asks for such a post, its reply shall say what the command did, and the post shall follow on the queue. Decided 2026-10-10, 2026-11-24 (#607), 2026-11-24 (#645).

### Modules
- Five modules shall be available, each specified in its own document: signup, results and standings, attendance, weather, and image generation.
- Every module shall be disabled upon a server until a league admin enables it. A bot with no module enabled holds a calendar and nothing more.
- The rules governing a module — what enabling it requires, what disabling it stops, and what it depends upon — belong to that module's specification.
- Disabling a module shall keep every setting of it, the channels and roles it names included, and enabling it again shall find them as they stood, save what the check below names and clears. Only a module that has never been enabled starts from its packaged values. Decided 2026-09-25 (#282).
- On enabling a module, each channel it kept shall be checked against what the module needs of it. One no longer on the server, or held by another setting, shall be named in the reply with the command that sets it again, and one held by another setting shall be cleared from the module. Where a kept channel is missing permissions the bot needs there, the module shall stay disabled, and the reply shall name each such channel and what it lacks, and say to give the bot them, delete it, or give it to another setting, then enable the module again. Where the check cannot be made for any other reason, the module shall stay disabled and the league admin be told to enable it again. Decided 2026-11-17 (#449).
- Putting back what a module set on the server, and took off when it was disabled, is a step of its enable, made after the check above and before the module is saved as enabled. Where it fails part-way, or the module cannot then be saved, the module shall stay disabled and what was put back shall be taken back. Where Discord refuses a take-back, the reply and the log channel shall say what was left, where, and how to put it right. Decided 2026-11-17, 2026-11-18 (#449).
- A disabled module shall produce nothing. While a module is disabled the bot shall neither compute, record nor post any of that module's output, whatever the path arrives at it — a scheduled job, a restart, or a command that amends work arranged while the module was still enabled. The one exception is the note a module's own switch-off posts in place of what it leaves standing, silently and once for a division, where that module's specification says so (weather's forecasts, attendance's check-in calls). Decided 2026-12-08 (#801).
    - Nothing done while a module was disabled shall be recorded as that module's work, so that enabling the module later does not find its work already done.
- Disabling a module shall stop that module's work and no other's. Scheduled work belonging to a module that remains enabled shall continue for every round still to come, and shall be cancelled only by its own module being disabled, by the round or season it belongs to ending, or by a pack or a factory reset. Where a module's specification states that another module depends upon it, disabling it shall disable the dependent module too, and that cascade shall be reported.
- Which modules are enabled shall be displayed in the configuration review and the placements review.
    - Each review shall also say, for each module, until when it may be switched on and until when off, in the same words in both reviews.
    - The placements review run while the season is in Ongoing, placements confirms no module choice, and shall not list the modules.
- Seasons, divisions, rounds, tracks, teams and drivers are foundational and shall not be disabled.
- Stewarding, statistics and help are recorded as intended modules and are not built.

### Starting over
- The bot shall offer two ways to start over: a pack, which readies it to serve the same league from another server, and a factory reset, which returns it to a fresh install. Each shall ask first, in a private panel, as set out under the rule for private panels above: a pack by "📦 Pack", a factory reset by "💥 Erase everything", each beside "Keep it". Decided 2026-12-14 (#830).

#### Packing the bot for another server
- A pack shall be a league admin's command, given in the interaction channel.
- A pack shall be refused while the league has a current season: one in any stage but completed or cancelled. The refusal shall name the season and its stage, as the stages are named under Seasons, and then the one command that ends the season at that stage, and no other: abort in Configuration and Waiting, cancel in Signups and Placements, complete in Pending completion, and in the three ongoing states both, complete once every round is finished or cancel. A season with no stage, which only a damaged database gives, is told to end it, with no command named. Decided 2026-12-15.
- A pack shall be refused while any lane of the change queue holds a job: queued, running, or stopped on a failure. The note that its own panel is open, while it is still queued, is not such a job; the pack drops it with the rest, and a stopped job is never passed over. The refusal shall name the job, and its lane, the pack would wait on, and shall say to let the queue finish, or, for a stopped job, to press Retry or Discard on its notice, and pack again. Where a lane holds a job the refusal names the job, whether or not a season is current, and the season's refusal is not met until the queue is clear. It shall be recorded in the log channel as a refusal. Decided 2026-10-02; the order decided 2026-12-15.
- A pack shall be allowed while test mode is on.
- A pack shall keep what belongs to the league rather than the server: every driver profile with its accounts, history and portrait, test drivers among them; every completed and cancelled season; the team list; the points configurations; test mode; and every module setting that is not a channel or a role.
- A pack shall clear everything tied to the server:
    - the four settings, which frees the bot's claim on the server;
    - the league's base role and driver role, the role of every team, the hub channel, and the signup channel;
    - every signup wizard, every undelivered log line awaiting a retry, every confirmation noted as open, and the season review prompt;
    - the record of which messages the bot posted, by which it edits them;
    - every piece of scheduled work, but the daily refresh of driver portraits and the results module's sweep of lapsed amendments.
- A pack shall change nothing in Discord. The bot's messages shall stay on the server it leaves, and their buttons shall be refused from then on; the pack's reply shall say so.
- A pack shall be written to the log channel as it begins, before the settings are cleared, and the line shall say that the pack is under way. Once the pack is done no log channel remains, so a fault after that point is written to the host's log alone.

#### Factory reset
- A factory reset shall be the server owner's command alone. It shall be given from any channel of a server the bot is not refusing.
- A factory reset shall first take a backup of both the bot's databases on the host, and shall not go ahead, erasing nothing, if the backup cannot be taken; that shall be recorded in the log channel as a failure, and the reply shall say that nothing was erased. The backup shall not replace an earlier one. Restoring a backup shall be the host's task and not a command's.
- A factory reset shall then erase the league: the bot shall hold only the packaged circuit list and the Reserve team, no scheduled work, nothing in memory, and no claim upon any server.
- A factory reset shall then clean the server it was given upon:
    - it shall delete the channels the bot created — signup wizard channels, results submission channels and results amendment channels;
    - it shall delete the bot's own messages in every channel it posts to or reads from, in any season, save the one line of the next rule. A message of anybody else shall never be deleted.
- Once its clean-up ends, however it ends, a factory reset shall post one line in the log channel, naming the server owner who ran it, what was erased and how the clean-up ended. It shall be the one message of the bot's that the clean-up leaves. A line that cannot be posted shall be written to the host's log. Decided 2026-09-29.
- The clean-up shall report its progress to the server owner in a direct message, edited as it goes and naming the channel being worked before it is worked, so that a clean-up interrupted part-way says where it stopped. Once the clean-up ends, however it ends, its closing report shall be sent to the owner as a new direct message, so that the owner is notified, and the progress message shall be deleted. Where the owner cannot be sent a message, the progress and the closing report shall go to the host's log alone. Where Discord refuses the closing report as a new message, it shall be edited into the progress message, which shall be kept; where the progress message cannot be deleted, it shall be left. Decided 2026-12-15 (#872).
- A channel that cannot be cleaned shall be reported and passed over, and the clean-up shall carry on.
- A second factory reset shall be refused while a clean-up is still under way, and so shall initialising the bot, which shall tell the member to run it again once the clean-up has finished.

## Seasons

### The life of a season
- A season shall stand in one of ten states:
    - **Configuration**, while the league settles what the season is to be;
    - **Waiting**, while the season waits for its signup window to open;
    - **Signups**, while that window is open;
    - **Placements**, while the season is built and its drivers are placed;
    - **Ongoing**, while it is being raced;
    - **Ongoing, signups open**, while it is being raced and a signup window is open;
    - **Ongoing, placements**, while it is being raced and the drivers of that window are placed;
    - **Pending completion**, once every one of its divisions is finished or cancelled;
    - **Completed**, once it has been completed;
    - **Cancelled**, where it was abandoned once it was being raced.
- The permitted transitions shall be:
    - Configuration to Waiting, upon the configuration being confirmed. Where the signup module is disabled, to Placements instead. A season configured in test mode goes to Waiting as any other does, and its signup window opens as any other's. Decided 2026-11-23 (#600).
    - Waiting to Signups, upon the signup window being opened.
    - Signups to Placements, upon the signup window being closed.
    - Placements to Ongoing, upon placements being confirmed.
    - Ongoing to Ongoing, signups open, upon a signup window being opened.
    - Ongoing, signups open to Ongoing, placements, upon the window being closed while any signup remains unsettled; to Ongoing where none does.
    - Ongoing, placements to Ongoing, upon placements being confirmed.
    - Ongoing, Ongoing, signups open and Ongoing, placements to Pending completion, as set out below.
    - Pending completion to Completed, upon the season being completed.
    - Ongoing, Ongoing, signups open and Ongoing, placements to Cancelled, upon the season being cancelled.
    - Configuration and Waiting to nothing at all, upon the season being aborted.
    - Signups and Placements to nothing at all, upon the season being cancelled. A season cancelled before it is raced is deleted and never reaches Cancelled. Decided 2026-12-04 (#740).
- A signup is **unsettled** while its driver is Unassigned, Pending Admin Approval, Awaiting Correction Parameter or Pending Driver Correction.
- Ongoing, Ongoing, signups open and Ongoing, placements are **the three ongoing states**.
- A season is **active** from the moment it is set up until its completion or cancellation has finished, or until it is aborted or cancelled before it is raced. A server shall hold at most one active season. A new season cannot be set up until the standing one is completed, cancelled or aborted; completed and cancelled seasons never stand in the way, a season cancelled before it is raced having been deleted.
- A season shall carry a number, assigned by the bot as one higher than the highest number held by any season whose placements have been confirmed. The number is provisional until the season's placements are first confirmed, and a season aborted or cancelled before it is raced takes none. That number shall be the one displayed in all bot output.
- A season shall carry the edition of the game it is raced on, named when the season is set up.
- A completed or cancelled season shall be immutable. Every command that would change one shall be refused.
- No season shall be completed of its own accord. A league admin shall complete it, completing a season being among the acts nothing puts back.
- A round shall stand in one of six states, each of the middle four naming what the round is waiting on:
    - **not run**, before its moment has arrived;
    - **awaiting results**, once its moment has passed and its results have not been entered, or are entered and wait for a previous round of its division;
    - **awaiting report verdicts**, once its results are posted and the reports lodged against them are being judged;
    - **awaiting appeal verdicts**, once those verdicts are posted and the appeals against them are being judged;
    - **final**, once the appeal verdicts are posted and the results stand;
    - **cancelled**, where the round was called off, or where every session of it was entered as not held.
- Final and cancelled are the ends of a round's life. A round is finished when it reaches either.
- A round whose results submission has every session entered as not held, on the first submission or on a resubmission, has no results to review and no points to award, and shall end cancelled once its sessions are in (decided 2026-10-23, "Fold in: round cancelled"). Ending it is a job of the change queue that shall not be discarded, since a round that never ended would hold its division open and leave its season unable to be completed. The round shall be audited as cancelled, its division finished and its season moved on where it was the last, and it shall be announced as a round called off is: the check-in notice, the forecast and results notes, the calendar struck through where one was posted, and, while attendance is enabled, the round's check-in record written to the log channel. Its check-in call and its forecasts shall come down as any round's do, 24 hours after its scheduled start, unless its division or season is cancelled first, and attendance shall count nothing for it.
- A division is finished when every one of its rounds is finished.
- A round of a league that does not run the results module shall become final when its moment passes, there being no results to await.
- A round waiting on results, on report verdicts or on appeal verdicts shall become final if the results module is disabled while its season is in one of the three ongoing states. Those three states wait upon that module alone, and a round left in one of them once the module is gone would never be finished, would hold its division open, and would leave its season unable to be completed. What else that disabling destroys is the results module's own to state.

### Configuring a season
- A season shall be begun by a setup command naming the edition of the game, and shall begin in Configuration.
    - The season's start date shall be the date in UTC on which its setup is carried out. Decided 2026-11-01 (#283).
- In Configuration the league shall settle the team list and the team roles, which modules are enabled and their settings, and whether the season runs in test mode. No division, round or placement shall exist in Configuration.
- The signup module shall be enabled, disabled and configured only while its season is in Configuration, or while the server holds no active season. Its time slots alone may be added and removed until the season's signups first open, and a signup channel no longer on the server may be replaced at any time, as its own specification sets out. Decided 2026-12-26.
- Every other module may be enabled until the season's placements are first confirmed, or while the server holds no active season. Its settings may be changed at any time before then; once placements are confirmed, on the terms its own specification sets for a season being raced.
- The configuration shall be confirmed through a configuration review, run by the configuration review command.
    - The review shall report the season, whether it runs in test mode, the modules enabled upon it, the league's base role and driver role, the team list and each team's role, the configuration of each enabled module, the image module's nationality switch among them whether or not that module is enabled, and every fault that would prevent the configuration being confirmed.
    - It shall post its report as the placements review posts the subsections preceding its divisions — the season and its modules, the signup configuration, the attendance configuration, the points configurations, the weather configuration and the image outputs, one message each, in the same words — a subsection holding nothing not being posted, the image outputs holding the nationality switch alone where the image module is not enabled. The first subsection shall report the league's base role and driver role besides, which the placements review does not.
    - The review shall end with a button confirming the configuration, which shall be withheld while any fault stands. The button shall be governed as the button confirming placements is: who may press it, how long it stands, the evidence it is confirmed upon, what becomes of a press that is refused or fails, and what becomes of a review that expires.
- The configuration review shall check everything that can be checked before the season has divisions: every check the placements review makes shall be made here too, save those concerning divisions, lineups, calendars and division channels. Confirming the configuration shall require, among them:
    - where the signup module is enabled, its signup channel and the league's base role and driver role each to be set, the signup channel to be on the server and to hold what the bot needs there, both roles to be on the server, and the driver role to be one the bot can grant, every fault being named with the command that puts it right. Decided 2026-11-18 (#449);
    - every team's shorthand and full name to meet the rules a team's names are held to, the shorthand included as the filename of that team's artwork, whether or not the image module is enabled. Decided 2026-12-04 (#741);
    - every requirement an enabled module states of its configuration alone — its points configurations and its templates among them — as that module's own specification sets out.
- Every check the configuration review makes shall be made again when placements are confirmed, the configuration of a module other than signup, and signup's time slots, being able to change in between — save those on the league's base role and driver role, which confirming the configuration fixes.
    - Where placements are confirmed mid-season, none of them shall refuse the confirmation. What the image module's checks find shall be shown as a warning, its pictures being another way of posting what is otherwise posted as text [IMG-REP-032]. The league's roles, the signup configuration and the team list are fixed, and the season's points were recorded upon it when its placements were first confirmed and are changed only by an amendment of its points, which judges them itself. Decided 2026-09-22, and the image module's part 2026-12-26 (#1084).
- Confirming the configuration shall fix, for the rest of the season, the team list, the game edition, test mode, the league's base role and driver role, and whether the signup module is enabled and how it is configured, save its time slots, which are fixed once the season's signups first open, and a signup channel no longer on the server, which may be replaced.

### Waiting and signups
- A season in Waiting shall wait for the signup window to be opened, and shall move to Signups when it is.
- A season in Signups shall move to Placements when the window closes, by command or at its close time. What the close does to the drivers still signing up is the signup module's own to state.

### Building a season
- Divisions shall be created and deleted, and rounds added and deleted, only while the season is in Placements. What may be amended once placements are confirmed is set out under Divisions and Rounds below.
- The channels of each division may be set while the season is in Placements, and at any time after until the season ends, Pending completion included, so that a channel lost may be repaired. A results or standings channel that still stands is the exception: it shall not be moved while an amendment of one of its division's rounds is open, nor while the season is Pending completion, the posts to carry across being unapproved in the first and the syncs refused in the second; a channel that is gone or that the bot cannot use may always be replaced. The results module's own specification states the carry that follows a move. Completing the season posts the final classification and the final attendance sheet to those channels, which is why the repair stays open to the last. A division's channels belong to its season: once the season is completed, cancelled or aborted they are no longer set, repaired or read as holding a channel, and a command setting a channel with no season active shall be refused.
- Drivers shall be placed and removed while the season is in Placements, as set out under Drivers below. No role shall be granted for a placement until placements are confirmed.
- Once placements are first confirmed, nothing shall be added to a season and nothing deleted from it. Rounds and divisions may only be amended and cancelled.

### Reviewing placements
- The placements review shall be run by any holder of the manager role. Reading what a season is configured to be is not an administrative act.
- Run while the season is in Placements, the review shall post its report publicly, as one message per subsection and not as one message carrying them all. The subsections are, in this order: the season and the modules enabled upon it; the signup configuration; the attendance configuration; the points configurations; the weather configuration; and the image outputs, which where the image module is not enabled hold the nationality switch alone. The blocks describing each division follow them.
- Run while the season is in Ongoing, placements, the review shall report the lineups and the drivers to confirm: every division's lineup as it will stand once placements are confirmed, the drivers whose placement confirming will commit, and, publicly, every signup still unsettled.
    - Every division's lineup shall be shown the same way, as the league will receive it, with the drivers confirming will commit seated in it: all drawn, where lineups are posted as graphics, and all as text where they are not. A lineup that will not draw, in any division, shall be shown as text, and its fault named. A lineup drawn shall stand in its division's place in the report, under a heading naming the division, and not before the report. Decided 2026-12-15 (#865), replacing the rule of 2026-11-25 (#638), which drew only the lineup of a division holding a driver to confirm.
    - The review shall begin with its title alone, and the drivers to confirm shall follow the last division's lineup and precede the unsettled signups.
    - Confirming placements shall still post only the lineups of the divisions holding a driver whose placement it commits.
    - The review shall withhold its question where anything would prevent the placements being confirmed, naming each fault privately to the reviewer, as the review in Placements does. Decided 2026-09-22.
- A subsection holding nothing shall not be posted.
- Each subsection shall further be divided across as many messages as its own length requires.
- The validations that belong to the season rather than to a module shall be posted with the first subsection, whatever modules are enabled.
- Each division's block shall state its role and every channel configured for it, and shall show its calendar and its lineup as the league will actually receive them.
- A division's calendar shall carry the faults of its own dates, whichever form the calendar takes. A calendar drawn as a graphic is drawn from the very rounds that are wrong and cannot show which of them have gone by, so the finding shall be posted directly after it.
- Those faults shall be reduced to the latest round of each kind: the last round whose moment has passed, and the last round holding an elapsed window where that is a later round than the first. A round whose moment has passed shall not also be named for the windows it missed, every one of which has elapsed too. Every earlier round is implied by the round named, a calendar moved past it having been moved past them all.
- The report shall name every signup still unsettled, publicly, among its own messages; the reason the question is withheld shall refer to them.
- The report shall end with the question confirming placements.
- The review shall be posted on the change queue, in order: a notice that the graphics are being drawn, the season's report, then for each division its banner, its configuration and its pictures, then the unsettled signups, and, last, the question. Run while the season is in Ongoing, placements, the title comes alone, then each division's lineup, then the drivers to confirm, then the unsettled signups, and, last, the question. Each picture stands in its division's block, after the lines that introduce it and before the finding that concerns it; the notice goes once the last picture is up. The reviewer's reply says it is under way; once the review is posted, it says so, naming the review (configuration or placements), and where a picture was drawn with non-fatal errors lists them beneath, as the image specification sets out (decided 2026-11-17, #550; decided 2026-12-04, #588). A stopped queue holds the whole review. A picture that will not draw shall be shown as text, its fault kept. Before placements are first confirmed the question shall then be withheld, with no five minutes and no notice of expiry; mid-season it shall be asked all the same [IMG-REP-032]. The reviewer shall be told privately which picture failed, or, once their reply can no longer be updated, the log channel shall. Decided 2026-10-13; 2026-10-21.
- The placements review command shall be refused in any state but Placements and Ongoing, placements. The configuration review command shall be refused in any state but Configuration.

### Confirming placements
- No command shall confirm placements. Placements shall be confirmed by the button the placements review posts, and by no other means.
- The button shall be carried by a message of its own, asking whether the placements are accepted and naming both the member who ran the review and who may answer it.
- That message shall be posted publicly, and not to the reviewer alone. A reviewer who may not confirm is thereby able to put the question to a member who may.
- The button shall be pressed only by the member who ran the review, or by a league admin. A press by any other member shall be refused, shall say who may confirm, and shall confirm nothing; the refusal is seen by the presser alone.
- Who is pressing shall be the first thing the button settles, before the state of the season is read.
- A press shall be answered at once, privately, Discord showing it as in progress, before anything is checked, who is pressing included. A refusal, the question whether to save the databases or the acknowledgement shall then take its place. This holds for every review's button alike. Decided 2026-11-24 (#627).
- The button shall carry no other action. The season is amended by the commands that amend it and reviewed again.
- The button shall stand for five minutes from the posting of the question that carries it, which the queue reaches after the report, whatever is pressed meanwhile. Upon their passing its message shall be deleted, and a notice posted in its place naming the reviewer, saying that the review has expired and that it must be run again. A press made after them shall be refused, and recorded, and shall confirm nothing, even while the queue is stopped.
    - A press that is refused, that is abandoned at the question whether to save the databases, or that fails shall leave the review standing, to be pressed again until its five minutes pass. Only a press that confirms shall take the review down, save that a review whose season has changed is closed, as set out below. This holds for every review's button alike. Decided 2026-09-29; for a refused or abandoned press, 2026-10-07.
    - While a press is being worked the review shall not expire. Where its five minutes pass meanwhile, it shall expire once the press has ended, unless the press confirmed it. Decided 2026-09-30.
    - A second press made while one is being worked shall be refused and shall confirm nothing. Decided 2026-09-30.
    - A press made while the review is being taken down shall be refused, saying so, shall confirm nothing, and shall tell the presser to run the review again where it was not confirmed. Decided 2026-11-25 (#622).
    - A press while a confirmation of the same season's placements is waiting, being carried out or stopped on a failure, from this review or another, shall be refused at once, without naming the job, and shall not be asked whether to save the databases. Decided 2026-10-06.
- A review standing when the bot stops shall be treated as expired when the bot next starts, the queue taking it down as a job.
- Placements confirmed shall have the review they were confirmed from deleted, the question and every message of the report alike. A review expired shall have its report deleted on the same terms.
    - Where the season is in Placements or in Ongoing, placements, the review shall be deleted once the queue has accepted the press's request for the confirmation, whatever then becomes of it. A request the queue refuses at once is a refused press, and leaves the review standing unless the season has changed meanwhile. A confirmation refused as it comes up to run, or discarded by a league admin, leaves the season where it was, to be reviewed again. The review comes down ahead of the confirmation's own work, in the same breath as the queue accepts it, and it never comes down for a press the queue refuses, unless the season has changed meanwhile.
- The button shall be withheld altogether where the review found something that would prevent the placements being confirmed.

#### The evidence placements are confirmed upon
- The review shall record the state of the season at the moment its report is computed, at the command and not when the queue reaches it, over the whole of what that report describes: the season, its divisions, its rounds, its teams and seats, its seated drivers, its unsettled signups, its channels, the modules enabled upon it, whether it runs in test mode, the server's team list and each team's role, its points configurations, the configuration of each module, and the template and artwork files its graphics are drawn from.
- The button shall refuse where that state has changed since the report was computed, a season changed while the review waited on the queue included, and so shall the confirmation when it is carried out, where it has changed since; either shall name the parts of it that changed, and shall confirm nothing. The report read is the report confirmed.
- The state shall be compared before the season is validated and before anything is drawn, and after the member pressing has been found entitled to confirm.
- A review refused upon a changed state shall be deleted as an expired one is, and a notice posted in its place naming the reviewer, saying that the review was closed because the season has changed and that it must be run again. It shall not be said to have expired. So shall a review whose press was abandoned at the question whether to save the databases, or refused for another reason, where the season has changed by the time the press ends and its five minutes have not passed, save a press refused before the season is compared (by a member who may not confirm, while another press is being worked, or while a confirmation is already in hand), which leaves the review as it was. This holds for every review's button alike. Decided 2026-12-25 (#940).
- The confirmation shall draw no graphic before it is pressed: the review draws the lineups and calendars, and, before placements are first confirmed, withholds its own question where one will not draw. The graphics the confirmation posts — each lineup and calendar, and the opening classification and sheet — are drawn afresh as they are posted, from the season as it then stands. Decided 2026-10-06, "Fold them in".

#### What confirming placements requires
- No signup of the season shall be unsettled: every driver who signed up shall be placed or rejected.
- Every division not cancelled shall have set every channel the season will post to — its lineup channel, its calendar channel, and every channel an enabled module requires of it — and each shall still be on the server. Each one missing shall be named with its division and the command that sets it. Decided 2026-09-22.
- Every such channel shall also be one the bot can use as its posting needs, each named with its division, the command that sets it and the permissions the bot lacks there, in Discord's own words. A channel the bot can see but cannot post in is unusable, the same as one it cannot see, and a channel Discord refuses to show the bot is counted so, lacking View Channel. A lineup channel needs View Channel, Send Messages and Embed Links, a calendar channel View Channel and Send Messages, and either needs Attach Files where its graphic could be posted as a picture. Each module's own specification states its channels' needs, and every check the bot makes before posting to a channel judges it by the same. A channel that cannot be looked up for any other reason, a server error answering the lookup included, shall not be counted missing. Decided 2026-11-17.
- Every check the configuration review makes shall pass, save those the section above exempts.
- Where the season is in Ongoing, placements, a lineup that cannot be drawn, or any other fault of the image module, shall hold up nothing: it is a warning, and what cannot be drawn is posted as text [IMG-REP-032]. The confirmation draws each lineup afresh as it posts it, from the season as it then stands. Decided 2026-12-26 (#1084).
- Where the season is in Placements, additionally:
    - The season shall hold at least one division that is not cancelled.
    - The tiers of a season's divisions shall form a sequence from 1 with no gaps.
    - Every division shall hold at least one round.
    - No two rounds of one division shall be scheduled at the same moment.
    - No round shall have a moment that has already passed, and this shall hold whatever the modules enabled. A round's result submission is armed against its own moment and is the round's one passage from awaiting its moment to awaiting its results; armed in the past it would be opened late, at once, and not at the round's moment. The rule is the one that governs moving a round, stated at the other door so that the two cannot disagree.
    - No round shall be inside a window that one of the enabled modules configures before the round. A module disabled contributes no window; the round's own moment above is judged regardless.
    - A cancelled round shall be exempt from both, having no scheduled work left to lose. Refusing a season on account of one would leave a league unable to confirm until they deleted a record they may want to keep.
    - Each enabled module shall impose its own requirements, stated in its own specification.
- A confirmation failing any requirement shall be refused with nothing committed, and every fault shall be named, save the two date requirements above, whose faults are reduced to the latest round of each kind a division holds.
- Those requirements that can change while the confirmation waits on the queue — that state, the dates against the clock, the channels on the server, before placements are first confirmed the program that draws the graphics, and every refusal an enabled module gives the approval, the signup channel's among them — shall be judged again when it is carried out, and again each time its save is tried after a failure. A refusal found then approves nothing, is told as any refusal of the approval is, and the queue goes on. Decided 2026-11-18 (#449).

#### What confirming placements does
- Every placement not yet committed shall be committed.
- Where the season is in Placements:
    - The sessions of every round, the commitment of the placements, the points configurations attached to the season, recorded upon it as they stand, and the season's state shall be saved together, or none of them.
    - The season shall move to Ongoing and take its number, before any role is granted or anything posted. Every command shall treat it as ongoing from then on, while the grants and postings below are still under way: a round may be amended, and nothing added. Decided 2026-09-22.
    - The season's scheduled work shall be armed as a job of its own once the season is saved as Ongoing. Arming that fails stops the queue and leaves the season Ongoing until it is retried, and shall not be discarded (see How a change is carried out). Decided 2026-10-06, "After the season is saved"; 2026-10-08, "Both undiscardable". Each round's result submission shall be armed whatever the modules, as for an amended round, save where the results module is on and the weather module off under test mode, whose advance then opens it by hand. Decided 2026-10-06, "Fold them in".
    - Every placed driver shall be granted their division's role and their team's role; a driver whose team has no role set is granted their division's role alone. With the signup module off, and a driver role set, a driver who is not a test driver shall be granted the driver role besides. Each driver's grant shall be a job of its own. A driver Discord reports absent from the server is passed over.
    - Each division's lineup, calendar and opening classification shall be posted.
    - Each grant and each posting shall be a job on the queue: one that fails stops the queue until it is retried or discarded, never undoing the confirmation, and one discarded is named in the reply and the log channel with what puts it right.
    - The member's reply cannot be updated once fourteen minutes have passed since it was acknowledged, nor after the bot has restarted while the confirmation was carried out; the notice in the channel below shall then say how the confirmation ended, approved or not, and shall be a job on the queue, which stops it where Discord refuses the notice. A confirmation refused as it comes up to run or as its save is tried again, its state, its dates, its channels or the program that draws its graphics having changed while it waited, shall be told there too, with the reason it was refused; so shall one a league admin discards before it began, which is told as not approved. Decided 2026-10-06, "Keep the public notice" and "Tell the review's channel too"; 2026-10-07, "Tell the review's channel".
- Where the season is in Ongoing, placements, the confirmation shall be carried out on the change queue as a season's approval is, and the press shall be acknowledged at once, naming the confirmation's first job, the acknowledgement updated with the outcome:
    - Every placement not yet committed and the season's return to Ongoing shall be saved together, or none of them, as a job of its own, and the confirmation audited. A confirmation refused or discarded at that job commits nothing: the season is still placing drivers, and the member is told to run the review again.
    - A press, and the confirmation when it is carried out, shall be refused where every division of the season is already done, there being nothing left to place drivers into: the member shall be told so, that nothing has been confirmed and that the season's completion winds the season down, as set out under Pending completion. Decided 2026-10-23.
    - Every driver whose placement is committed by it shall be granted their division's role and their team's role, or their division's alone where their team has no role set, each driver's grant a job of its own. With the signup module off, and a driver role set, a driver who is not a test driver shall be granted the driver role besides. A driver Discord reports absent from the server is passed over; one it cannot fetch for any other reason stops the queue.
    - The lineup of each division holding such a driver shall be posted once, each a job of its own.
    - A job that fails stops the queue until it is retried or discarded, never undoing the confirmation, and one discarded is named in the reply and the log channel with what puts it right. None of these jobs is one that shall not be discarded: a discarded save leaves the season to be reviewed again, and the roles are given by hand and a lineup is posted with the next change to its division's drivers, none of them being able to stop a season from being started or completed.
    - The reply shall give the number of placements confirmed and, where every lineup the confirmation owed was posted, say that the updated lineups were posted in the lineup channel of each division that gained a driver. Where any was not, or none was owed, it shall not say so. Neither the reply nor the notice in the channel below shall suggest that the season had stopped: its rounds carry on throughout. Decided 2026-12-25 (#936).
    - One line in the log channel shall record the confirmation, naming the season, the placements confirmed and each job discarded.
    - Where the member's reply can no longer be updated, the channel the review was read in shall be told how the confirmation ended, as set out for a season in Placements.
    - Decided 2026-10-23, "Move it onto the queue".

### The ongoing states
- In Ongoing, a signup window may be opened, moving the season to Ongoing, signups open. A signup window shall be opened from no other ongoing state.
- In Ongoing, signups open, the championship shall carry on unchanged: rounds, results, penalties, check-ins, attendance sanctions, sacking, the amending and cancelling of rounds, and the disabling of modules.
- In Ongoing, placements, the championship shall carry on as in Ongoing, signups open. A driver whose placement is not yet committed shall stand outside it until it is: they shall hold no role, shall not appear in any lineup, shall receive no check-in call and accrue no attendance points, and shall not appear in any results or standings. A round run meanwhile shall be run without them.
- Sacking a driver, and cancelling the season, a division or a round, shall be possible only in the three ongoing states.
- No module shall be enabled in any of the three ongoing states. A module may be disabled on the terms its own specification states.
- Nothing shall be added to a season in any of the three ongoing states and nothing deleted from it. A round may be amended or cancelled and a division may be cancelled, as set out under Rounds and Divisions below.
- A cancellation is irreversible.
- A league manager shall be able to ask for a report of the season being raced, `/season status`, from the moment its placements are confirmed until it ends, and shall be told that no season is being raced where there is none. It shall change nothing and record nothing. Decided 2026-12-15 (#717), which moved to it the report of every round's run and remaining work that test mode held.
    - It shall be headed by the season's number and its stage, the stage named as everywhere else a league reads it ("Season 1 — Pending completion"), and its start date.
    - It shall name, for each division in the order they were made, the division's next round: the first of its rounds by date that is not called off, whose moment is still ahead and whose results have not begun, a mystery round included. Under test mode the next round moves on as `/test-mode advance` races the rounds. A division with no such round shall say none remains, and a cancelled division shall be marked.
    - It shall list every round of each division by its moment, with its number, its track, or "Mystery" where it has none, and its moment. A round the league called off shall be listed as called off and carry nothing else; a round ended because every session of it was entered as not held was raced, and shall be listed as any other round.
    - Under every other round, raced or not, it shall carry one line for each module that is on that has work for the round: the forecasts, the check-in and the results. A module's line shall give the module's own word for where the round stands in it and each step in order: run, still to run and when, or passed over. A step of a module that is switched off, or one the league has switched off in its configuration, shall not be reported. A forecast or a mystery round's notice never posted for a round whose race has been run, and a check-in's last notice never posted before its deadline ran, shall be reported as passed over. Decided 2026-09-24 (#426), 2026-10-12.
    - The results line shall give the round's stage, whether it is not yet open, has results to enter, is in reports, is in appeals or is final, and from the opening of the round's submission on each of its sessions, named as the results review names them, as in, pending or not held. With the results module off, the one line for each round shall be the round's start alone, run, still to run and when, the round's start being armed whatever the modules.
    - A step still to run shall be given the time its timer is held for. A step whose timer is lost, that the change queue does not hold either, shall be marked as having no timer, since it will not happen by itself, and the report shall end by saying what puts it right: under test mode, `/test-mode advance`, and otherwise `/round rearm` for the round or a league admin's `/season rearm` for every round. A round of a cancelled division that was raced before the cancellation shall keep its lines, the clean-ups the cancellation carried out read as run and those it removed without carrying out as passed over, and none shall be marked as having no timer. A result submission that is not armed because the results module is on and the weather module off under test mode shall be marked as run by `/test-mode advance`, and its absence shall not be reported as a lost timer.
    - A long report shall be sent in parts, each private to the manager and none parting a round from its steps.

### Pending completion
- A season in any of the three ongoing states shall move to Pending completion as soon as every one of its divisions is finished or cancelled. There being no round left to place a driver into, a season leaving Ongoing, signups open or Ongoing, placements shall first:
    - close its signup window, where one is open;
    - discard every placement not yet committed;
    - return to Not Signed Up every driver whose signup is unsettled and every driver whose placements were all uncommitted, as the reject command would: an approved driver loses the driver role, and a signup in review has its channel closed.
    - The wind-down shall be carried out on the change queue: the signup window closed first, then the placements turned down and the season moved on in one save, then each driver turned down has their signup channel closed or their driver role taken back, each a job of its own. A signup channel shall be told why before it is closed, as set out in the signup specification. Decided 2026-10-02 and 2026-10-09.
- Pending completion is the last moment a season's record may change, and nothing is being raced: every division is finished or cancelled, so a grid, a lineup and a calendar no longer describe anything anyone will drive under. Four things may be done with the season and no others:
    - the results of a round already final may be amended, with everything that follows from it — the round's results and standings reposted, the attendance recalculated, and the attendance sanctions re-checked. The sanctions shall fire, as the round was effectively corrected, just out of time: an amendment is judged at the round it corrects, so that one to an earlier round sanctions as it would have, and one to the last round sanctions nobody, as an on-time approval there would not [ATT-SAN-017]. The amendment shall be refused while the season's completion is waiting, being carried out or stopped on a failure, naming the job. Decided 2026-10-09 and, for the last round, 2026-12-04 (#722);
    - the channels of a division may be set and repointed, so that a channel lost before the season ends may be repaired; a results or standings channel that still stands may not be moved away from, since its posts could not be carried;
    - the timed work a finished round still owes may be armed again, `/round rearm` or `/season rearm`, so that a next-day clean-up lost before the season ends may be put back; nothing else is owed there, as set out under Amending and cancelling a round. Decided 2026-12-04 (#718);
    - the season may be completed.
- Every other command that would act upon the season shall be refused, and shall say why. Among them: the calendar shall not be resynchronised, a team's role shall not be set, the results and standings of a division shall not be reposted by command (the league's own setting to keep only the latest standings is no command upon the season, and may be changed, putting every division's standings channel right at once), the display of reserves in a division's standings shall not be changed, and an amendment of the season's points shall neither be begun, changed, reverted nor approved. No module shall be disabled in Pending completion.
- The final classification and the final attendance sheet shall be posted by completing the season and at no earlier moment, so that every correction made in Pending completion reaches them.

### Ending a season

#### Completing a season
- While a season's completion, cancellation or abort is waiting, being carried out or stopped on a failure, every request about that season shall be refused at once, naming the job and saying to press Retry or Discard on its notice in the log channel if it has stopped. The requests are: completing the season, cancelling it, aborting it, cancelling one of its rounds or divisions, amending a round, amending a round's results, and arming the timed work of a round, a division or the season again. The check shall be the first made once the season, round or division is found, whatever stage the season is in. A round's or a division's cancellation, an amendment of a round or a review already in hand does not refuse the season's end: the queue carries it out first, and the end is judged when its turn comes. Decided 2026-10-09.
- Completing a season shall be a league admin's, and shall be refused in any state but Pending completion, save that a season in one of the ongoing states whose every division is finished or cancelled shall first be moved to Pending completion as set out above. Decided 2026-10-09.
- Completing a season shall be refused while any of its divisions has an amendment of a round's results open, and the refusal shall name the round being amended and its channel. The final classification would otherwise carry that amendment's corrections before they are approved. Decided 2026-09-21.
- Completing a season shall be carried out on the change queue, acknowledged at once with the number of its first job. A completion asked for while another is waiting, being carried out or stopped on a failure shall be refused at once, naming the job. Decided 2026-10-09.
- Completing a season shall, in this order:
    1. post each division's final classification and final attendance sheet, each a job of its own, a division cancelled excepted;
    2. revoke the division roles, the team roles and the driver role of the season's drivers, each driver a job of its own;
    3. close the signup window, where one is open, so that no signup begins after the driver pass has gone by;
    4. clear the forecasts posted under test mode, where it is on;
    5. in one save: record a history entry for every division each driver took part in, run the driver pass, switch test mode off, keeping every driver created by test mode, and mark the season completed, the season being the last thing written;
    6. where test mode was on, swap the `/driver` and `/signup` commands back to the member's, as set out under Test mode;
    7. close each signup the driver pass returned to Not Signed Up, or take back the driver role, each a job of its own;
    8. delete the saved test-mode state.
- A job that fails shall stop the queue until it is retried or discarded, and a final classification or sheet that will not post shall stop it too: nothing completes a season past a job that has not been cleared, save the swap of the `/driver` and `/signup` commands, which a refusal by Discord does not stop. A job a league admin discards shall be named in the outcome, with what puts it right, and the log line shall say the completion was incomplete. Where the save was discarded nothing of the season's record shall have been written, and the outcome shall say so and invite the command again. Decided 2026-10-02 and 2026-10-09.
- Once completed, the server shall hold no active season.

#### The driver pass
- The driver pass shall move every driver who is Unassigned, Assigned, Pending Signup Completion, Pending Admin Approval, Awaiting Correction Parameter or Pending Driver Correction to Not Signed Up, cancelling any signup still in progress.
- It shall then delete every real driver at Not Signed Up whose former-driver flag is false, with their placements and history entries. Their signups shall remain with the season.
- A driver created by test mode shall not be deleted by the driver pass, nor by any other way out of test mode. Like any driver the pass retains, it shall be left at Not Signed Up with its history entries linked to it, as set out under Test mode.
- A driver whose former-driver flag is true shall be retained.

#### Cancelling a season
- Cancelling a season shall be a league admin's, shall ask first, in a private panel, and shall be refused in any state but Signups, Placements and the three ongoing states. A season is cancelled where it should not go on once its signup window has opened; a season that was raced to its end is completed; a season still in Configuration or Waiting is abandoned with the abort command. Decided 2026-12-04 (#740).
- A season cancelled in Signups or Placements, before it is raced, shall be cancelled exactly as one is aborted, as set out under Aborting a season: the season and every record belonging to it are deleted, its signups included, it takes no number and it leaves nothing in the archive, and nothing is posted to its divisions' channels. The reply and the log shall say it was cancelled. Signups in progress shall be cancelled with their wizards, each channel deleted 24 hours on. Decided 2026-11-29 and 2026-12-04 (#740).
- Cancelling a season shall be refused while any of its divisions has an amendment of a round's results open, and the refusal shall name the round being amended and its channel. The drivers' history would otherwise be written from that amendment's corrections before they are approved, and is never rewritten. Decided 2026-09-21.
- Cancelling a season shall be refused while a results submission of any of its rounds stands open having accepted any session's results or a session entered as not held, naming the round and its channel. A round in its penalty or appeals review, its submission open, counts. Decided 2026-10-08.
- Cancelling a season shall be carried out on the change queue, acknowledged at once with the number of its first job, and shall be refused at once, naming the job, while any end of the season is in hand, as set out under Completing a season. Decided 2026-10-09.
- It shall first remove every piece of scheduled work; then, in one save, close each open submission that has accepted nothing, discard every placement not yet committed, make final each round awaiting its verdicts, and cancel every division not already cancelled with its rounds that may still be cancelled; then announce the cancellation to each division still running as set out under Announcing a cancellation below, revoke the same roles, close the signup window where one is open, and clear the forecasts posted under test mode where it is on; and then, in one save, record a history entry for every division each driver took part in, as completing one does, marked cancelled, run the driver pass, switch test mode off, keeping every driver created by test mode, and mark the season cancelled, the season being the last thing written; and then, where test mode was on, swap the `/driver` and `/signup` commands back to the member's, and close each signup the driver pass returned to Not Signed Up, or take back the driver role, each a job of its own. A season that was cancelled is league history: it happened, and its drivers raced in it. Decided 2026-10-09.
- A season is cancelled only once its divisions and rounds are recorded: a paste accepted after the request was checked shall refuse the cancellation when the first save is made, nothing being written, rather than be lost. The removal of the scheduled work shall fail before it removes any, so that a refusal leaves every round as it stood, and the first save shall not be discarded once the work is removed: if it fails, the queue stops until it is retried. Where a league admin discards the removal of the scheduled work or the last save, the outcome shall say what was and was not cancelled, and invite the command again. A cancellation refused at its save has its scheduled work armed again, as set out under Amending and cancelling a round. The saved test-mode state shall be kept: a season cancelled is a season abandoned. Decided 2026-09-17 and 2026-10-09.
- A cancellation shall never discard a result. Only a round not yet run, or run but with its results not yet entered, may be cancelled — by itself, or by the cancelling of the division or season above it. A round further along shall keep its place and its results. A round whose results submission stands open may be cancelled only as the rule under Amending and cancelling a round allows.
    - A round of the cancelled season whose results are entered but whose report or appeal verdicts are still open shall be made final, before the driver pass runs. Nothing else would move it — the verdict commands are refused once the season is cancelled — and a driver whose only round is one of these would otherwise have raced no final round, be deleted by the driver pass, and take the results the rule above keeps with them. Decided 2026-09-21.

#### Aborting a season
- An abort command shall be a league admin's, shall ask first, in a private panel, and shall be refused in any state but Configuration and Waiting, before the season's signup window first opens. From then on the season is cancelled, as set out under Cancelling a season. Decided 2026-12-04 (#740).
    - Asked with no season set up or being raced, it shall be refused, saying there is no season to abort. Decided 2026-12-07 (#740).
- Aborting a season, or cancelling it in Signups or Placements, shall delete the season and every record belonging to it, its signups included. The season shall take no number and shall leave nothing in the archive.
- Aborting, and cancelling a season before it is raced, shall be carried out on the change queue, acknowledged at once with the number of its first job, and shall be refused at once, naming the job, while any end of the season is in hand, as set out under Completing a season. Decided 2026-10-09.
- Aborting, and cancelling a season before it is raced, shall close the signup window where one is open and clear the forecasts posted under test mode where it is on; then, in one save, run the driver pass without recording any history, switch test mode off, keeping every driver created by test mode, at Not Signed Up with its seats and signups in the season gone and the history it earned in earlier seasons kept, and delete the season, the season being the last thing removed; then, where test mode was on, swap the `/driver` and `/signup` commands back to the member's, and close each driver's signup and take back the driver role, each a job of its own. The saved test-mode state shall be kept. Where a league admin discards the save, nothing shall be aborted or cancelled, and the outcome shall say so and invite the command again. Decided 2026-10-09.
- Once aborted, or cancelled before it is raced, the server shall hold no active season.

### The archive
- A completed season, and a season cancelled once it was raced, and everything belonging to it shall be retained permanently and shall never be changed or deleted: its divisions, its rounds and their amendments, its weather, its results, its standings, its placements, its points configurations, its signups and the signup configuration and windows they were made under, and its record of changes.
- A driver deleted by the driver pass shall leave no placement and no history entry in the archive. Their signups shall remain. A driver created by test mode is never so deleted, and keeps its placements in a completed or cancelled season as a real driver retained does.
- The archive shall be the source from which season history and statistics are drawn.
- A driver shall have taken part in a division once a placement of theirs in it has been committed, and shall remain part of it whatever becomes of that placement: a driver moved, released or sacked during the season was part of every division they held a committed placement in.
- Each driver retained by the driver pass shall keep, for every division of a season that has ended which they took part in, a history entry stating the season's number, the division's name and tier, and the driver's final position, final points and gap to the winner of that division. A driver who took part in two divisions of one season holds an entry for each, and both divisions stand in their history.
    - The entry shall record whether the driver's division was cancelled. Cancellation reaches a driver only through their division, so a season cancelled outright marks every one of its entries.
    - A driver created by test mode shall gain a history entry as any other driver does, and shall keep it, linked to the driver, after test mode is switched off.

## Divisions
- A division shall be created while its season is in Placements, taking a name, a role and a tier.
    - A division's name shall be unique within its season, without regard to case.
    - A division's name shall hold no role mention, "@everyone" or "@here", in any case, no emoji, no Discord markup and no mention of a member, being posted as text and drawn on graphics. Every command that sets one shall refuse such a name, saying which it holds. Decided 2026-09-21 (#362) and 2026-09-23 (#388).
    - A division's tier shall be unique within its season and shall be no lower than 1.
- The tiers of a season's divisions shall form a sequence from 1 with no gaps, or confirming placements shall be refused. Divisions shall be held and displayed in ascending order of tier, tier 1 being the highest.
- A division's tier may be used to identify it in a command, but its name shall be what the bot displays.
- A division may be created by duplicating another, taking a new name, role and tier and an offset in days and hours. Every round of the source division shall be copied with its moment shifted by that offset and the copies renumbered.
    - A duplication producing a round in the past shall warn and shall not be refused.
    - A division created by duplication shall inherit none of the source division's channels.
- A division may be renamed, and its name, tier and role amended, while its season is in Placements alone.
- A division deleted while its season is in Placements shall take with it its rounds, its sessions, and its teams and seats. A division in which a driver is placed shall not be deleted until every driver placed in it has been unassigned. Decided 2026-09-25 (#282), the deletion being destructive enough that a refusal is preferred to taking placements with it.
- A division shall stand in one of four states: setup until its season's placements are first confirmed, active once they are, finished once every one of its rounds is finished, and cancelled where it was called off.
- A division of a season in one of the three ongoing states may be cancelled, once the panel it offers is answered. Its rounds shall be unscheduled, every one of them whose results have not been entered shall be cancelled, the cancellation shall be announced as set out under Announcing a cancellation below, and it shall thereafter be excluded from the validation of tiers, from the standings and from the end of the season. A round whose results submission stands open is cancelled with the rest only as the rule under Amending and cancelling a round allows. The cancellation shall be carried out on the change queue: its rounds' scheduled work removed first, then the division and every round of it that may still be cancelled recorded cancelled in one save, with the season it was the last of moved on, and the announcement after. A cancellation of the same division asked while one is waiting, being carried out or stopped on a failure shall be refused at once, naming the job it waits on. Decided 2026-10-08. It shall be refused too while its season's completion, cancellation or abort is in hand, as set out under Completing a season. Decided 2026-10-09. The removal of its rounds' scheduled work shall fail before it removes any, so that a refusal leaves every round as it stood, and its save shall not be discarded (decided 2026-10-23, "Save can't be discarded"): once the work is removed, a save that fails stops the queue until it is retried. Where a league admin discards the removal, nothing shall be cancelled, and the outcome shall say so and invite the request again. A cancellation refused at its save has its scheduled work armed again, as set out under Amending and cancelling a round. A division that has finished shall not be cancelled, holding no round left to call off: the request shall be refused when it is asked and again when it comes to run, where the division finished while it waited. Decided 2026-10-08.
- Every division shall carry a role. The bot shall mention it, and notify it, in a forecast of phases 1 to 3 (save one posted again after an amendment withdrew a later one, which mentions it and notifies nobody, decided 2026-12-26), in the check-in call, in the attendance module's cancellation notice and in the weather module's notice that an amended round's forecasts no longer stand, and in no other post. Decided 2026-10-26; the weather notice added 2026-11-18 (#452).
- A division's calendar may be reposted on demand, as a change on the change queue, acknowledged at once and the reply updated with the outcome; a calendar Discord refuses stops the queue and is tried again as text. It shall be refused before the season's placements are confirmed: a calendar is first posted at that confirmation. The command's refusals shall be judged again when its turn comes. Decided 2026-10-10; the refusal before confirmation decided 2026-11-30 (#754). A calendar already posted shall not update itself, save upon a cancellation, as set out under Announcing a cancellation below, upon an amendment of a round, as set out under Amending and cancelling a round below (decided 2026-12-23, #916), and upon a change of the time zone, the clock format or the date format the pictures draw their dates in, or a switch of the calendar picture output, or the image module being switched off while that output is on, which posts again the calendar of every division still being raced whose calendar is posted, as the image specification sets out (decided 2026-12-14, #829); a cancelled or finished division's calendar keeps its style until it is reposted on demand. A cancelled division's calendar may be reposted on demand as any other's, showing its rounds as cancelled. Decided 2026-11-23.

## Rounds
- A round shall belong to one division and shall state a moment in UTC, a format and a track.
    - A moment given with a time zone shall be converted to UTC; one given without shall be read as UTC. Every command taking a round's moment shall read it alike. Decided 2026-09-21 (#362).
- Round numbers shall never be entered. The rounds of a division shall be ordered by their moment and numbered from 1, and adding, deleting or re-timing one shall renumber the division.
- Two rounds of one division shall not be scheduled at the same moment. This shall be refused by every command that would create one, and again when placements are first confirmed.
    - A cancelled round holds no moment: another round of its division may be scheduled at the moment it was, and is refused only where a round not cancelled holds it. Where a round and a cancelled round of one division share a moment, the cancelled round shall be numbered first. Decided 2026-11-24 (#605).
- A round shall be refused where the division would thereby hold more rounds than its calendar graphic can draw, while that output is on and its template can be used.
- Where the results module is on, a round shall keep the lineup it started with: each driver who then held a confirmed seat of its division, the Reserve team's included, with the team they held. It shall be taken as the round starts, or, where the start waited behind a stopped queue or came while the bot was stopped, as the seats stand when the queue reaches it; no later change of seat shall alter it, save as set out under Amending a round's moment. The round's results are judged by it, as [the results module](results_module_specification.md) sets out. Decided 2026-12-25 (#947).

### Building a calendar in bulk
- A command shall add many rounds to one division at once, taking a calendar written one round to a line in the form "datetime, format, track", the datetime being stated in UTC.
- A command shall add rounds to several divisions at once, taking a calendar written as XML.
    - A configuration holds one or more divisions; a division carries its name as an attribute and holds one or more rounds; a round states a datetime, a timezone, a format and a track. The rounds of a division need not be stated in chronological order.
    - The datetime of a round shall be stated in the local time of the timezone beside it and converted to UTC upon that timezone. The timezone shall be named in the IANA form and validated as one.
    - A track shall be identified by its number, by its name, or by the form the completion offers.
- Both commands shall add to the rounds a division already holds and shall never replace them.
- Both commands shall apply every validation that adding one round applies, and shall refuse the whole import where any round fails one of them, adding nothing and naming every fault at once.
- Where a division would hold more rounds than its calendar graphic can draw, the import shall be refused. The measurement shall be made of the whole import and not of each round in turn.

### Formats and sessions
- A round shall take one of four formats, and the sessions of a round shall follow from it and from nothing else:
    - Normal: a short qualifying and a long race.
    - Sprint: a sprint qualifying, a sprint race, a feature qualifying and a feature race.
    - Endurance: a full qualifying and a full race.
    - Mystery: a qualifying and a race, for which results are given as for a normal round. It has no sessions as far as the weather goes.
- The sessions of every round shall be created when the season's placements are first confirmed.

### Mystery rounds
- A mystery round shall name no track. A round of any other format shall name one the bot can resolve.
- A mystery round shall hold no sessions for the weather to be drawn for. It is raced all the same, and its results are given as those of a normal round.
- What a mystery round receives in place of a forecast is specified by [the weather module](weather_module_specification.md).

### Amending and cancelling a round
- A round of a season whose placements have been confirmed may have its track, its moment or its format amended, behind a confirmation.
- An amendment shall be judged and carried out as one change, however many of the three fields it alters. Where any rule refuses any part of it, none of it shall happen and the round shall stand exactly as it did, and the manager shall be told so.
- An amendment moving a round onto a moment another round of its division holds shall be refused, naming that round. Decided 2026-11-24 (#605).
- An amendment asking only for the values the round already holds shall change nothing, shall offer no confirmation and shall record that nothing was changed. A round that may not be amended shall be refused as such, whatever values were given. Decided 2026-09-30.
- Every rule shall read the round as it will stand once amended: its new moment where one is given, its present moment otherwise.
- The rules shall be judged again at the moment the amendment is confirmed and not only when it is offered, a window being able to pass while the confirmation stands. Where the answer has changed the amendment shall be abandoned and the manager invited to start again. Confirmed, the amendment shall be carried out on the change queue: the round's scheduled work removed first, then the round, its record and the renumbering of its division saved together, then its scheduled work armed again against the round as it then stands, and each post after it as a job of its own. It shall be judged again when it comes up to run. Where a league admin discards the removal of its scheduled work or its save, nothing shall be amended, and the outcome shall say so; where the save was discarded, the round's scheduled work shall be armed again as it stood. The arming of its scheduled work shall not be discarded, as How a change is carried out sets out; a round cancelled, or its results entered, while the amendment waited or stood stopped shall have nothing armed. Decided 2026-10-08. An amendment that goes through after waiting or standing stopped shall plan what follows it from the round as it reads when it is saved, and its arming shall catch up whatever fell due meanwhile, as a restart does where a restart catches it up: a forecast phase whose moment has passed given at once; a check-in call whose moment has passed posted where none stands and its deadline is still ahead, and where the deadline has passed too, not posted, the log channel told and the round's check-in closed, as a restart gives it up, any answers left for the round and the reserve placements made on them being cleared with it, so that the round counts nothing against anyone; a check-in deadline that passed with the call standing run at once; the forecasts and check-in messages due to be deleted a day after the round deleted; and a round still to be run whose moment has passed having its results submission opened at once, outside test mode. This holds too where its save is discarded or refused and the round is armed again as it stood, and a job of that catching-up a league admin discards shall be named in the outcome whatever became of the save. Each job of that catching-up shall judge again, when it runs, whether it is still due: a call shall not be posted where one has been posted since, nor given up while one stands, and a phase shall not be drawn once the race has passed. Unlike a restart, it shall post a call under test mode too; a test season's results submissions are left to `/test-mode advance`, which runs its rounds in their turn. Decided 2026-10-09. Under test mode, with the results module on and the weather module off, an amendment shall arm no results submission for its round, whatever the round's new moment, as the confirmation of a season's placements arms none; the round is left to `/test-mode advance`. Decided 2026-11-12.
- A saved amendment shall post its division's calendar again, showing the division's rounds as they then stand, as the last of the amendment's posts, so that a calendar Discord refuses does not keep the round's timed work from being armed. A division whose calendar was never posted is left alone. A graphic that cannot be drawn falls back to the textual calendar [IMG-PST-007]. A calendar post a league admin discards, or the deletion of the calendar it replaced, shall be named in the command's reply with what puts it right. An amendment refused, or whose save was discarded, posts no calendar. Decided 2026-12-23 (#916).
- A round shall not be amended once its results have been entered, nor once it has been cancelled. From the moment results are entered the drivers have reports and appeals to lodge against them, and an amendment would take that from them. Nor shall any round of a division be amended, whatever the amendment changes, while a cancellation of that division or of any round of it is waiting, being carried out or stopped on a failure, nor while its season's completion, cancellation or abort is in hand, as set out under Completing a season; the refusal shall name the job. The chief reason is that an amended time renumbers the division's rounds under the cancellation, but an amendment of the track or the format is held alike. Decided 2026-10-08.
- The amendment shall be recorded in the record of what changed, whatever the modules enabled.
- The confirmation shall name what the amendment will cost before it is made: which forecasts will be withdrawn, or that those already posted will stand, and any window the round will no longer have. Where no forecast was drawn for the round, the confirmation shall say nothing of forecasts (the weather specification says which count as drawn, [WTH-AMD-004]).
- The scheduled work of an amended round shall be cancelled and armed again against its new moment. Each module shall specify what its own share of that work becomes, and a module disabled shall have none armed. The round's result submission shall be armed whatever the modules, being the round's own passage from awaiting its moment to awaiting its results.
- Each of a round's scheduled jobs shall be identified in a way that stays unique to that round for its whole life, so that renumbering a division cannot make one round's work overwrite another's.
- A round of a season in one of the three ongoing states may be cancelled, once the panel it offers is answered. Its scheduled work shall be cancelled, save three events that are kept to carry the notices of its cancellation (the first forecast or a mystery round's notice, the check-in call, and the round's own time), and the cancellation announced as set out below. The cancellation shall be carried out on the change queue: its scheduled work removed first, those three events apart, then the round recorded cancelled in one save, with its division finished and the season moved on where it was the last, and the announcement after. A cancellation of the same round, or of its division, asked while one is waiting, being carried out or stopped on a failure shall be refused at once, naming the job it waits on. Decided 2026-10-08. It shall be refused too while its season's completion, cancellation or abort is in hand, as set out under Completing a season. Decided 2026-10-09. Its save shall not be discarded once the scheduled work is removed (decided 2026-10-23, "Save can't be discarded"): a save that fails stops the queue until it is retried. Where a league admin discards the removal, nothing shall be cancelled, and the outcome shall say so and invite the request again. A cancellation refused at its save has its scheduled work armed again, as set out under Amending and cancelling a round. A cancellation of a round, or of a division, shall be refused at once while an amendment of a round of that division is waiting, being carried out or stopped on the change queue, naming the job it waits on. Decided 2026-10-08.
- A round shall not be cancelled once its results have been entered. From that moment the drivers have reports and appeals to lodge against them, and calling the round off would take that from them.
- Where a session is accepted on a round's submission after a cancellation's check and before its save, the cancellation of the round, of its division or of its season shall be refused when the save is made, nothing cancelled, and the scheduled work removed for it shall be armed again as it stood (decided 2026-10-23, "The paste, as today"): each round still to be run or awaiting its results by a job of its own on the change queue, which a league admin may discard as How a change is carried out sets out, judged as the round stands when it runs and catching up what fell due meanwhile as an amended round's arming does, its results submission run at once where its moment has passed; and, for each round already raced, or ended cancelled because every session was entered as not held, whose next-day clean-ups were removed, those clean-ups alone, so that its check-in call and forecasts come down the day after as any round's do. The same holds for a refused `/round cancel`, whose round's clean-ups come back where its results were entered. The reply and the log channel shall say that the cancellation was refused and that the timed work is being armed again, naming each round for a division or a season, and the log channel shall say when each round's work is armed. A re-arming whose round has been called off meanwhile, or is gone, or whose work is no longer owed, is dropped. A session whose save comes after a cancellation's save shall save nothing, be answered that the round has been cancelled, and be logged.
- A round's timed work lost to a restore, a fault or a discarded job may be armed again by command. Decided 2026-12-04 (#718).
    - A league manager shall be able to ask `/round rearm`, naming a division and a round, for that round, or naming a division alone, for every round of it; a league admin shall be able to ask `/season rearm` for every round of the season. It shall be allowed while the season is ongoing or pending completion, and under test mode, where it arms as an amended round's arming does: a late call posted, and results submissions left to `/test-mode advance`.
    - It shall be carried out on the change queue, acknowledged at once, as a re-arming after a refused cancellation is, and judged when it comes up to run. What each round owes shall be judged then, by one rule that this re-arming and the one after a refused cancellation share: a round still to be run or awaiting its results owes all its timed work; a round raced, awaiting verdicts or final, or called off with every session entered as not held, owes its next-day clean-ups alone; any other round owes nothing.
    - It shall take the round's standing timers down before it arms them, so that none is left under a number the round no longer bears and none fires twice. It shall catch up what fell due meanwhile as an amended round's arming does, and shall repeat nothing already done, outside test mode opening at once the results submission of a round still to be run whose moment has passed, as a restart does.
    - It shall be refused, naming the job, while the season's completion, cancellation or abort is in hand, and refused for a season that is neither ongoing nor pending completion, or that is archived, and for a division or a round not found, each refusal recorded in the log channel. It shall be refused again when it comes to run, where the season moved on while it waited, nothing being armed.
    - A round owing nothing shall be told so, with nothing changed and the log channel told likewise. A request for a division or the season shall be answered once, naming the rounds being armed and those with nothing left, and the log channel told the same and then, as each round is armed, once for that round. A round of such a request that owes nothing by the time it runs shall be dropped, and one whose season has been completed, cancelled or archived meanwhile shall be dropped, the log channel told.
    - It shall be recorded in the log channel as `/round rearm` or `/season rearm`, naming the member, the round or rounds and what was armed, and in no audit entry, since no league configuration is changed.
- While a results submission for a round stands open, the round may be cancelled, on its own or with its division or its season, only while the submission has accepted nothing: neither any session's results nor a session entered as not held. Once it has, the cancellation of the round, of its division and of its season shall each be refused, when asked and again when it comes to run, naming the round and its channel. A cancellation that meets an open submission which has accepted nothing shall close it and delete its channel, as a job of its own on the change queue, named once discarded with the channel to delete by hand; this holds for a round, a division and a season alike. Decided 2026-10-08 and 2026-10-09. A round whose results submission ended it cancelled, every session being entered as not held, is refused as already cancelled once it has ended, and before then as having accepted a session entered as not held.

#### Amending a round's moment
- A round's moment may be amended to any moment still to come, subject to the rules above.
- A round shall not be moved to a moment that has already passed, and this shall hold whatever the modules enabled. A round's result submission is armed against its own moment and is the round's one passage from awaiting its moment to awaiting its results; armed in the past it would be opened late, at once, and not at the round's moment. Moving a round *forward*, far enough that its check-in is not refused (below), is untouched and remains the remedy for a circuit or a format that must be corrected late.
- An amendment, one to the circuit or the format alone included, shall be refused where the check-in deadline computed from the round's moment as amended has already passed [ATT-CHG-006]. A check-in that would open and close in the same instant asks a question nobody can answer, and the round would be recorded afterwards as perfect attendance for the whole division.
- A move shall be refused too where the round's check-in call would already be due under the new moment and its last notice's moment has passed or its last notice has been posted, as the attendance specification sets out [ATT-CHG-006]; a circuit or a format corrected without moving the round is not refused for the last notice. Decided 2026-11-24 (#606).
- An amendment so refused shall leave the check-in as it is: it is settled, no answer may be changed, and the reserves stay distributed against it.
- A round moved ahead after it started, and before its results are in, shall have its lineup taken again as its new start comes, replacing the first: a driver seated in between may then be entered in its results, and one who lost their seat in between may not. A driver entered in a session already accepted shall keep their place under the team they held then, whatever has become of them since, and so shall a driver of a session a restart has cleared since. Until the new start the first lineup stands. A session accepted before the new start and saved after it, its points configuration chosen late, shall keep its drivers in the lineup under the teams it was accepted with. A round whose results are in before its new start shall keep the lineup it had. Taking the lineup again posts nothing and leaves the round's submission channel as it is. Under test mode, with the results module on and the weather module off, it shall be taken only when the bot next restarts. Decided 2026-12-25 (#947), "The new start", "Move it, keep who's entered" and "They keep their place".

#### Amending a round's track or format
- A round's track shall not be amended while a forecast drawn for it still stands, and its format shall not be amended while a forecast drawn for its sessions still stands.
- Neither shall be amended once the round's moment has passed.
- Where the round's moment is amended in the same change, both rules shall read the new moment and the forecasts as they will stand once it is amended. Moving a round far enough out is therefore the league's remedy for a circuit or a format that must be corrected late.
- A mystery round names no circuit, so its track shall not be amended unless its format is amended in the same change.

### Announcing a cancellation
- Core shall post no notice of a cancellation of its own. Telling the drivers that a round, a division or a season is off is the league's to do; what the bot owes them is that no module goes on as though it were not, and that the calendar stops showing it as though it would be run. Decided 2026-09-19 (#175).
- Each enabled module shall say what the cancellation means for it, in its own channel and in its own terms, as its own specification sets out. A disabled module shall say nothing.
    - For a division or a season, the attendance module carries the one notification, in the division's check-in channel, mentioning the division's role.
    - The weather and results modules each carry a note, posted silently, in the forecast and results channels.
    - **A round called off is told at the moments its own posts would have come, and mentions nobody.** Informing the drivers is the league's to do, so no notice of a round, called off or not held, mentions the division's role; only a division's or a season's cancellation does. Three of the round's scheduled events are kept, and each, when it falls due, finds the round called off and posts its module's notice, in the same channel, in place of its usual post: the check-in call's moment, the check-in notice; the moment of the first forecast, or of a mystery round's notice, the forecast note; and the round's own time, the results note in the results channel and a note in the standings channel that the standings do not change for it, each posted silently. Every other scheduled event of the round is removed. Decided 2026-12-04 (#757).
    - **A post of the round already out is replaced at once.** Where a check-in call stands when the round is called off, it is taken down and the check-in notice posted at once; where the check-in call's moment has passed with no call standing, the check-in notice is posted at once, while the check-in deadline is ahead [ATT-CAN-011]; where a forecast, a mystery round's notice or an invalidation notice stands, each is deleted and the forecast note posted at once; where the round's own time has passed, the results and standings notes are posted at once; where the first forecast's moment has passed with nothing of it standing, the forecast note is posted at once, while the race is ahead (decided 2026-12-26). The kept event of a module that has told the round at once finds it told and does nothing. Decided 2026-12-04 (#757).
    - **A notice whose moment passes with the module off, the season completed or the division cancelled, posts nothing.** One whose moment passed while the bot was down is posted late as that event's own post would be: the check-in notice while the check-in deadline is ahead, the forecast note while the race is ahead, the results and standings notes at once; under test mode the check-in and results notices are left to `/test-mode advance`. A later notice, one posted by its event and not at the cancellation, that finds no channel set or that a league admin discarded is named in the log channel alone, there being no command to reply to; for a channel not set, with the command that sets it. A notice posted at the cancellation is named in the command's reply and the log channel.
- The results and attendance modules shall also post again the standings and the attendance sheet of each division told, as each module's own specification sets out, so that neither reads a round called off as one yet to be run. Each is a job of its own on the change queue, between the division's notices and its calendar, picture or text as the module's switch says. Decided 2026-12-08 (#814).
- **A division or a season cancelled takes down what its rounds have up.** Each forecast, mystery round's notice and invalidation notice standing in a division told is deleted, and each standing check-in call taken down, those of a round already raced or ended as not held included, without waiting for the day after, as the weather and attendance specifications set out [ATT-CAN-022]. A call left standing because a league admin discarded its take-down when its own round was cancelled is not taken down again, and stays to be deleted by hand. Decided 2026-12-24 (#918).
- The calendar of each division told shall be posted again, as it then stands, with every round called off shown as cancelled. A graphic that cannot be drawn falls back to the textual calendar, as it does at the confirmation of placements [IMG-PST-007]. A division whose calendar was never posted is left alone.
- A season is announced once its divisions and rounds are recorded cancelled, and before its roles are revoked and before the season itself is recorded cancelled: the check-in notice mentions the division role, and a season recorded cancelled no longer has its channels read. Its history is recorded with the season's own cancellation. Decided 2026-10-09. The rounds its cancellation is about to call off are shown as cancelled on the calendar all the same.
- A round that ended cancelled because every session of it was entered as not held shall be announced as a round called off is, in the same words, by jobs on the change queue that its ending asks for: the check-in notice in the check-in channel, the forecast note, the results note and the standings note, none of them mentioning the division's role, the calendar struck through where one was posted, and, while attendance is enabled and its check-in call was posted, the round's check-in record written to the log channel beneath the entry of the round's cancellation. Its check-in call is not taken down at its ending: it and its forecasts come down 24 hours after the round's scheduled start, as any round's do, unless its division or season is cancelled first. There being no command to reply to, each job a league admin discarded shall be named in the log channel alone, with what puts it right; the ending itself shall not be discarded. Decided 2026-10-23, "Post the notices" and "Write the record".
- A division already cancelled shall not be told again when its season is cancelled, and a division already finished shall not be told at all, holding no round to call off.
- No announcement shall fail the cancellation. For a round or a division, each notice, each forecast deleted, each check-in call taken down and the calendar's repost shall be a job on the change queue: one Discord refuses, or whose channel is set and no longer on the server, stops the queue until it is retried or discarded (decided 2026-10-02). A channel never set, and each job a league admin discarded, shall be named in the command's reply and in the log channel, with what puts it right: for a channel never set, the command that sets it. A standings or an attendance sheet posted again that a league admin discarded shall be named in the same way, with the module's own word for what puts it right, and the deletion of an earlier post of a module's that a league admin discarded shall be named by what the post was, for the league admin to delete by hand; where such a repost stopped after posting part of itself, the part left standing shall be named with its channel and messages, to be deleted by hand. The image notices of every graphic a cancellation drew, the calendar's, the standings' and the sheet's, shall be listed in its reply. A calendar posted as text because its graphic could not be drawn shall be recorded in the log channel alone, by its posting's own line naming the division, the problem and what puts it right: to fix the calendar template, then run `/division calendar-sync` while the season is still being raced, or, where the fault is in the bot or the converter is absent, what the image specification says for it. Where it is a season's cancellation that posts it, the line shall say instead that nothing puts it right, no command posting the picture again once the season is cancelled, and that the text calendar stands. Decided 2026-11-05 (#283). A season's cancellation is announced the same way: each notice, each forecast deleted, each check-in call taken down, each calendar and each submission channel closed is a job of its own on the change queue. Decided 2026-10-09.

## Tracks
- The bot shall ship a fixed list of circuits. A league shall neither add, edit nor remove one.
- Each circuit shall carry a number, the name of the circuit, the name of its grand prix, its location, its country, and two parameters governing the draw of rain probability at that circuit.
- A circuit shall be named by its number, by its name, or by the form the completion offers, without regard to case.
- A command shall list the circuits available with their numbers.
- A circuit shall additionally hold, per tier, a track record for every session type and a lap record for the sprint and feature races alike, each stating the game, the season, the round, the lap time and the driver who set it. These records shall be held per tier and shall come into being only as a tier requires one.
- A round shall record the canonical name of its circuit.

## Teams
- A server shall hold a list of teams. The teams of a division shall be created from that list when the division is created, carrying the names the team holds then, so that a season keeps the names it ran under.
- The list shall ship holding the Reserve team alone. A league shall build its own.
- The list shall hold at most 20 teams, the Reserve team not counted. Adding another shall be refused, saying so. A list already longer shall be left as it is. Decided 2026-12-26.
- The Reserve team shall always exist upon the server and in every division. It shall not be added, renamed or removed, and it shall have no limit of seats. Its role shall be set or cleared with the command that changes a team, and whether it holds one decides whether the league runs with reserves.

### Running without reserves
Decided 2026-12-22 (#746).

- A Reserve team that holds no role shall mean that the league runs without reserves. A role since deleted from the server still counts as held, being something to repair (Changing a team).
- Without reserves:
    - No driver shall be placed in Reserve. A single placement, a line of a bulk placement and a move to Reserve shall each be refused, naming the command that sets the role, and the commands that place a driver shall not suggest the Reserve team. The command that changes a team shall offer it still.
    - The lineup shall carry no Reserve heading.
    - Neither season review shall warn that the Reserve team has no role. The team list still shows that it holds none.
    - What the check-in, auto-reserve and the image previews do is set out in the attendance and image specifications.
- The signup wizard asks Full-Time or Reserve either way (signup specification).
- A lineup shown as text shall list every driver seated in Reserve.

### A team's three names
Decided 2026-09-22 (#381). Each name has one job, and no name does another's.

- A team shall carry a **full name**, a **shorthand** and a **role**.
- The **full name** shall be what is shown wherever a team is named to a league: every results and standings posting, every graphic, the lineup, the attendance sheet, a verdict, the check-in, the placements and season reviews, the team list, and the reply and log line of every command that acts on a team.
- The **shorthand** shall be the only way a team is typed: in a command and in the team column of a results submission. A command taking a team shall offer the shorthands as the manager types, each suggestion showing the full name beside the shorthand and matching either, and shall send the shorthand. The suggestions shall stand in the order teams are listed (Teams elsewhere). Decided 2026-12-25 (#909).
- The shorthand shall also name the team's artwork, being the datum every graphic seeks the team's badge under.
- The **role** shall be what the team's drivers are granted, and what the team is mentioned by. It shall never name a team where one is typed.
- Where a team is typed, anything that is not a shorthand shall be refused saying what it is: a role mention, "@everyone", "@here", a mention of a member, and a Discord ID typed out.

### The rules each name is held to
- Both names shall hold only letters (accented letters included), digits, spaces, `_` and `-`, and shall hold at least one letter or digit. This leaves no room for a comma, a role mention, "@everyone" or "@here", an emoji, Discord markup or a mention of a member. One refusal shall cover all of it, quoting the name as it was typed. A modifier letter (such as `ʼ`, `ˆ` or `ー`) shall not count as a letter and shall be refused with it. Decided 2026-11-29 (#741); the modifier letters 2026-12-06 and 2026-12-07.
    - A name wrapped in underscores, such as `__GP__` or `_Echo_`, holds only allowed characters but reads as Discord markup, and shall still be refused as such. Decided 2026-12-04 (#741).
- A **full name** shall not be empty, shall be at most 32 characters, and shall be unique across the server's list ignoring case, a name typed with a combining accent counting as the same name as typed with the accented letter, so that two teams cannot be shown alike. The templates carry a team column sized for exactly this much, a longer name being set down until it could not be read.
- A **full name** shall not be "Unseated", in any case, that being what the standings and the attendance sheet show for a driver holding no seat, which no team shall be shown as alike. A name that merely holds the word is allowed.
- A **shorthand** shall be at most 16 characters, and shall hold no comma, as follows from the characters it may hold, being typed into the comma-separated rows of a results submission.
- A shorthand shall reduce to a usable filename:
    - It shall not reduce to nothing.
    - It shall not reduce to `reserve`.
    - It shall not reduce to the same form as another team's shorthand in its scope — the server for the server's list, the division for the teams of a season.
    - This shall bind whether or not the image module is enabled, the reduced shorthand being the filename under which every graphic seeks that team's artwork.
- A **shorthand** shall not be another team's full name, nor a **full name** another team's shorthand, in the same scope as the shorthands above, so that a name read in a post cannot name two teams. The names shall be compared trimmed and ignoring case, a name typed with a combining accent counting as the same as typed with the accented letter; `Golf-GP` beside `Golf GP` is still allowed. A team's own two names may be the same word. The refusal shall quote the name held by the other team: `"<name>" is already the full name of another team, so it cannot be a shorthand.`, or `"<name>" is already the shorthand of another team, so it cannot be a full name.` The reviews that name a team shall show it by its full name. Decided 2026-12-14 (#744).
- Only the new names shall be validated when a team is changed, so that a team named before these rules may still be corrected.
- A season whose configuration has been confirmed shall not be validated against these rules again, save that the placements review shall check every team's shorthand and full name against them once more, and shall name every team that fails them. Decided 2026-12-04 (#741).

### Changing a team
- Adding or removing a team shall change the server's list. It shall be permitted while the server holds no active season, or while the active season is in Configuration, and shall be refused otherwise.
- One command shall change a team, taking the team by its shorthand and offering its shorthand, its full name and its role together, each filled with what the team holds now. Submitting it unchanged shall change nothing.
    - The shorthand and the full name may be changed only while the team list may be changed. The form shall offer them only then.
    - The role may be changed whatever the state of the season, so that a role deleted from the server may be repaired. Pending completion is the one exception: nothing is raced then, and completing the season revokes every team role a few steps later, so the mapping is repaired once the season has ended, for the season that follows.
    - The Reserve team's form shall offer its role alone, never its names, whatever the state of the season. The role field shall be filled with the role the team holds. Submitted as it opened, it shall change nothing.
    - An empty role field shall clear the Reserve team's role. Once placements have been confirmed, in any of the three ongoing states, the field shall be required where a role is held, so that the role may only be replaced; a league holding none may still set one, and so start using reserves. Decided 2026-12-22 (#746).
    - Clearing the Reserve team's role shall be refused in any of the three ongoing states, and while any driver holds a seat in a Reserve team of the season, a driver created by test mode and a placement not yet committed included. The refusal for seated drivers shall name each, and they are moved or removed first. Both shall be judged again when the change comes up to run. Decided 2026-12-22 (#746).
    - A submission naming a field that may not be changed at that moment shall be refused as a whole, saying which, and nothing at all shall be written.
    - A change of name shall be recorded in the log of what changed, as a change of role is.
    - The log line of a team's change, and the reply to it, shall state what the change replaced and what it set, "old → new". The line shall state the full name and the shorthand, each changed one as it was and as it became and an unchanged one as it stands, with no arrow, and the role as the team held it and as it holds it now only where the change set a role. The reply shall name only what changed: each changed name as it was and as it became, and the role likewise where it changed. "Before" is what the change replaced when it was saved, which a change asked earlier may have altered since this one was asked; a name the change did not write shall be taken as the team holds it when it is saved. A role shall be written as its name and its mention; as its mention alone where the server no longer has it; and, where the team held none, as `no role`.
    - The log line and the reply of setting or clearing the Reserve team's role shall state the role the same way: the role it held, an arrow, and the role it holds now or `cleared`.
    - For a team and the Reserve team alike, where the role set is the one the team already held, it shall be written alone, with no arrow.
    - Where the changed shorthand reduces to a different filename, the reply shall name the old and the new, so that the league may rename its artwork.
- Every driver holding a committed seat in a team whose role changes shall follow the change: the team's former role shall be revoked from them and its new role granted. A driver created by test mode holds no role and shall be left alone.
- The team's results and standings shall stay with the team: every round recorded before the change shall remain the team's. Decided 2026-09-22 (#375).
- A role shall belong to one team only, the Reserve team included. Adding a team, or setting a team's role, with a role another team holds shall be refused, naming that team, and nothing shall change. Decided 2026-09-22 (#375).
- A team's role shall be one the bot can grant, since it is granted to every driver placed in the team. Each of these shall be refused, saying why, at the moment the role is chosen: "@everyone"; a role managed by Discord or a bot; a role at or above the bot's own highest role, saying to move the bot's above it; and any role at all while the bot holds no permission to manage roles. Decided 2026-09-22 (#381).

### Teams elsewhere
- Every team other than Reserve shall hold two seats.
- Wherever a division's teams or the server's list are listed, they shall be ordered alphabetically by full name, ignoring case, the reserve team last. The standings and the attendance sheets keep their own order. Decided 2026-12-22 and 2026-12-23 (#909).
- The placements review shall display every team, the drivers seated in each, and every signup still unsettled.

## Drivers

### The driver profile
- A driver profile shall be held at server scope and shall belong to one Discord account. A person shall hold at most one profile upon a server.
- A profile shall carry the driver's state and a former-driver flag.
- A driver shall hold one nationality, or none, and every graphic of the live season shall draw that one, never a signup's. While the signup module is on it is the one the driver's approved signup gave; a signup giving none, or the approval of one that was not asked, shall leave the one the driver holds. A turned-down, withdrawn or deleted signup shall leave it. A merge of two drivers shall keep the kept driver's, else the other's. While the signup module is off, a league manager shall set or clear any driver's nationality, a driver created by test mode included, with `/driver nationality`, the value being one the signup wizard admits, a country or `other` read as the adjective, and omitting it clearing the nationality. The command shall be refused while the signup module is on, saying the nationality comes from the driver's signup; while the image module's nationality switch is off, naming the switch; for a value the bot does not know, naming it; and for a member holding no profile. It shall run in any state of the season, change nothing but the driver's nationality, and redraw nothing, and shall be recorded as any change is, its line stating the nationality with "(was …)", and as one entry old to new. Decided 2026-12-15, 2026-12-16 (#878).
- A profile shall carry, for each division the driver currently races in, that division's name and tier alongside the driver's standing in it: their position, their points, and their gap to the leader of that division.
- A profile shall carry, for each division the driver has raced in before, that division's name and tier alongside the season's number and the driver's final position, final points and gap to the winner of that division.
- A member holding no profile shall be treated as Not Signed Up.
- A profile shall be retained where the member leaves the Discord server.
- Every change of a driver's state shall be persisted.

### The states of a driver
- A driver shall stand in one of seven states:
    - Not Signed Up: inactive, and able to begin a signup.
    - Pending Signup Completion: working through their signup.
    - Pending Admin Approval: their signup awaits a league manager.
    - Awaiting Correction Parameter: a league manager has asked for changes and is choosing which answer is to be given again.
    - Pending Driver Correction: the driver has been asked to amend a named answer.
    - Unassigned: approved, and not yet placed in a division and team.
    - Assigned: placed in at least one team.
- No state shall bar a driver from signing up. A driver shall not be banned: sanctions belong to the stewarding module, which shall bring the bar together with the commands that impose and lift it.
- The permitted transitions shall be:
    - Not Signed Up to Pending Signup Completion, or, while the signup module is off, to Assigned.
    - Pending Signup Completion to Pending Admin Approval, or to Not Signed Up.
    - Pending Admin Approval to Awaiting Correction Parameter, to Unassigned, or to Not Signed Up.
    - Awaiting Correction Parameter to Pending Driver Correction, back to Pending Admin Approval where no answer is named in time or the bot restarts, or to Not Signed Up.
    - Pending Driver Correction to Pending Admin Approval, or to Not Signed Up.
    - Unassigned to Assigned, or to Not Signed Up.
    - Assigned to Unassigned, or to Not Signed Up.
- With the signup module off no signup is approved, so no driver is Unassigned, and a driver is placed straight from Not Signed Up. A member holding no profile is treated as Not Signed Up, and is given a profile by being placed. No other move out of Not Signed Up is widened, and Unassigned is still not reached. Decided 2026-11-24 (#624).
- A driver created by test mode shall come into being Not Signed Up, with no seat and no signup, and shall reach every other state as any driver does, through a signup of its own, or, with the signup module off, by being placed. Decided 2026-11-23 (#600), 2026-11-24 (#624).

### Leaving the league
- The former-driver flag shall be false by default and shall be set once a driver has raced a round. A driver so marked shall not be deleted, only amended.
    - A driver shall be held to have raced a round only once that round is final, and only by its final results. Results still awaiting report or appeal verdicts shall mark nobody.
    - An entry recording that the driver did not start shall not count as having raced. A driver whose only entries in a round are did-not-start entries has not raced that round.
    - An amendment of a final round's results that leaves a driver no longer having raced that round shall clear the flag, unless another final round marks them.
- A driver whose flag is false and who reaches Not Signed Up, by any route — a sack, a rejection of their signup, a withdrawal, a signup cancelled or timed out, the reject command, or, with the signup module off, the removal of a driver's last placement — shall be **pending deletion**.
    - A driver pending deletion shall not be deleted at once. They shall be deleted by the driver pass of the season's completion, cancellation or abort.
    - A driver so deleted shall have discarded with them every portrait obtained for an account of theirs, current or past. A portrait the league placed itself shall be left.
    - Until then the profile shall stand at Not Signed Up and may sign up again. Whether to accept them is the league's to decide.
- A driver whose flag is true and who reaches Not Signed Up shall be retained, with nothing of their profile or their signups cleared, so that the results they raced for remain attributed.
- A committed driver may be sacked, only while the season is in one of the three ongoing states. A driver who is not committed shall not be sacked: an uncommitted placement is removed by the command removing a driver from a division, and an Unassigned driver, or with the signup module off a driver holding only uncommitted placements, is turned down by the reject command. Sacking shall free every seat they hold, revoke every division and team role and the driver role, and return them to Not Signed Up.

### Placement into a division and team
- A placement shall be **committed** once placements have been confirmed with it standing, or at once where it is a committed driver's further seat given in the ongoing states (below), and uncommitted until then. A driver holding a committed placement is a **committed driver**; a driver placed or awaiting placement who holds none is an **uncommitted driver**.
- No placement command shall post a lineup, nor grant a role, for a placement that is uncommitted. The lineups are posted and the roles granted when placements are confirmed, except for a placement committed at once.
- A driver's **principal division** shall be the division of the highest tier — the lowest tier number — in which they hold a full-time seat, a **full-time seat** being a seat in any team other than Reserve. A driver full-time in a tier 2 division who is a reserve driver in tier 1 has tier 2 as their principal division.
    - A driver who holds reserve seats alone, and a driver who holds no seat at all, has no principal division.
    - It shall be derived from the seats the driver holds as they stand, and shall never be stored nor set by a command. A placement, a move, a release or a sacking changes it as a consequence.
    - It is a driver's principal division within one season, a seat being held within a season.
- A command shall place a driver, taking the driver, a division named by its tier or by its name, and a team of that division.
    - The driver shall be Unassigned or Assigned. With the signup module off the driver shall be Not Signed Up or Assigned, a member holding no profile being treated as Not Signed Up. Decided 2026-11-24 (#624).
    - The season shall stand in Placements, or in Ongoing, placements where the driver is uncommitted; or, for a committed driver, in any of the three ongoing states, the seat then being given in a division where they hold none and committed at once: the roles of the division and of the team shall be granted, and the division's lineup posted, as a move does, the placement being a further seat and nothing being revoked. Decided 2026-11-25 (#724).
    - The driver shall hold at most one seat in any one division, and may hold a seat in more than one division.
    - The team shall have a seat free. The Reserve team shall always have one, and shall take no driver while it holds no role (Running without reserves).
    - A driver who was Unassigned shall become Assigned, and so shall one who was Not Signed Up, with the signup module off.
- Drivers may be placed in bulk, from a pasted list giving each driver, division and team, in the order of the list. Every line shall be judged as a single placement is, a committed driver's line included, so that in the ongoing states a line may give a committed driver a further seat in a division where they hold none, committed at once; and where any is refused none shall be placed. Decided 2026-11-25 (#633), 2026-12-04 (#724).
    - Each line shall name its driver by mention, a past account of a driver standing for their current one, and only the current account need be in the server. A line shall be refused for a driver that is not a member of the server, or that no driver is found for, as a single placement is.
    - A line shall be judged against the lines before it as well as the seats as they stand: a driver listed twice for one division, and more drivers than a team has seats free, shall have the later lines refused, and a line shall be refused where, with the lines before it in its division that are not themselves refused, it would carry the division past what a template can draw, on the terms a single placement is refused on; once placements have been confirmed for the first time it shall go through with a warning [IMG-REP-032].
    - Every refused line shall be named with its line number and the reason, the list being judged in three passes, each naming every line it refuses: the lines that cannot be read, then the drivers, divisions and teams not found or a driver with no profile, then the seats, the drivers' states, test mode and, before placements are first confirmed, what a template can draw. Once the lines are read, and before any line is looked up, the whole list shall be refused once, naming no line, where the season is in no stage drivers are placed in, any of the three ongoing states counting as one for a committed driver, or is archived. A line for an uncommitted driver shall be refused by its number where the season is in Ongoing or Ongoing, signups open, among the drivers' states.
    - The drivers shall be placed in one change, and the reply shall give their count and, where any, how many were committed at once.
    - No role shall be granted nor lineup posted for a placement left uncommitted. The roles of every placement committed at once shall be granted, one job for each driver however many lines they stand on, a driver created by test mode being granted none, and the lineup of each division such a placement touches shall be posted once, after the list is saved.
- A command shall remove a driver from a division.
    - The driver shall be Assigned and shall hold a seat in the division named.
    - The season shall stand in Placements, or in Ongoing, placements where the placement is uncommitted.
    - A driver holding no other placement shall return to Unassigned, or, with the signup module off, to Not Signed Up.
- A command shall move a committed driver from their seat in one division to a team of the same division or of another: from a full-time seat to Reserve, from one team to another, or from one division to another.
    - The season shall stand in one of the three ongoing states.
    - A driver shall not be moved into a division other than the one they leave where they already hold a seat.
    - The team shall have a seat free. The Reserve team shall always have one, and shall take no driver while it holds no role (Running without reserves).
    - The move shall be made as one change. The roles of the seat left shall be revoked where no other seat of the driver maps to them, the roles of the seat taken shall be granted, and the lineup of each division it touches shall be posted once.
    - A driver moved to another division shall leave the points they scored in the division they left.
- A command shall release a committed driver from one division, while they keep every other seat they hold.
    - The season shall stand in one of the three ongoing states.
    - The command shall be refused for a driver's only committed seat, a placement not yet committed elsewhere not counting as one. Sacking or moving the driver applies there.
    - The division's role shall be revoked. The team's role shall be revoked only where the driver holds no other seat, across all divisions, mapping to that role. The division's lineup shall be posted again.
- A command shall reject a driver who is Unassigned. With the signup module off it shall reject a driver holding only uncommitted placements instead, a driver holding none, or any committed one, being refused.
    - The season shall stand in Placements or in Ongoing, placements.
    - The driver shall return to Not Signed Up and lose the driver role. With the signup module off every uncommitted placement of theirs shall be removed, their seats freed, and no role taken, none having been granted for them. Decided 2026-11-24 (#624).
- A placement or a move shall be refused where it would carry a division beyond what its lineup, its attendance sheet or its standings graphic can draw, while that output is on and its template can be used, and nothing shall be changed by the refusal. Once the season's placements have been confirmed for the first time it shall go through with a warning instead [IMG-REP-032]. Decided 2026-12-26 (#1084).
- Every successful move, release and sacking, and every placement committed at once, shall cause the lineup of each division it touches to be posted again in its lineup channel, once, and the lineup it replaces deleted after it. The lineup is asked of the change queue once the move, release, sacking or placement is saved; a sanction applied in a round's review posts each lineup it touches once, as a job of the review. Decided 2026-10-10.

### A driver's accounts
- A driver shall own every Discord account they have raced under. One of them is their **current** account; the others are their past accounts. Any of them identifies the driver.
- A league manager shall be able to make another account a driver's current one, so that a person changing account keeps their history. The account it replaces joins the driver's past accounts.
- Making an account current shall be permitted only while the season is in Placements or in Ongoing, placements, and shall be refused in every other state and where the server holds no live season. Re-keying a profile onto another account is part of settling who sits where; elsewhere moving a driver is the command for changing where a driver sits. A person who changes account between seasons is therefore re-keyed once the next season reaches placements, which is the moment they would be placed anyway.
- Nothing the league holds of the driver shall be rewritten when their account changes. A signup, a result, a standing, a fastest lap and a history entry each keep the account they were written under, and a completed season stays exactly as it was.
- A driver's results, standings, points, positions and history shall count them once, whichever of their accounts each result stands under. Everything drawn or posted from then on shall name them by their current account — a completed season's results or standings drawn again included. A message already posted is not rewritten.
- Any account of the driver's shall name them wherever a driver is named: a result submitted or resubmitted, a penalty, a pardon, an appeal, an amendment, a command, a check-in. It is read at the moment of use, so a submission or a review already open when the account changes accepts both.
- The driver may be named to the command by any of their accounts, and one of their own past accounts may be made current again.
- A driver shall be named to every command and form by mention, never by a bare identifier, which shall be refused wherever a driver is named so. Discord's field for a member shall stay wherever a command offers one, as the easier way to give a mention; an account no longer in the server, and a driver created by test mode, shall be named by a mention typed as `<@id>`. Where a form's driver field is typed because the list of drivers is too long to offer, it shall take an account name, a test name or a mention, and the mention of any account the driver has held shall name them. A roster's lines state each driver's identifier as a value to create the driver with, and are not a driver named to a command. Decided 2026-11-24 and 2026-12-15 (#593).
- Only a member of the server may be made current.
- The driver's roles shall belong to their current account. Making an account current shall give it the signed-up, division and team roles the driver holds, and take them from the account it replaces where that account is still in the server. With the signup module off the driver role is held only by a driver with a committed placement, and moves only for one. A role Discord will not move shall be reported to the league manager; the change of account stands.
- A signup channel held open after an approval or a rejection shall move to the new current account, and shall still be deleted when it was already due. Where the new account holds a held channel of its own, that one is kept and the replaced account's is deleted when the queue reaches it. Permissions on the held channel that Discord will not set shall be reported to the league manager in plain words; the change of account stands.
- An account shall belong to one driver in a league. An account that is a past account of another driver shall be refused.
- The change shall be refused while either the driver or the new account has a signup in progress — collecting, in review, or in correction — and the league manager told to finish or withdraw it first.
- A test-mode driver shall not be given a real account, nor a real driver a test-mode one.
- Where the new account is another driver's current account, the two shall be merged into one driver owning every account of both. The one holding a seat or a signup in the live season is kept — otherwise the driver named — and the other's results, history, seats, attendance and former-driver flag join it, and its nationality where the kept driver holds none.
- The merge shall be refused where both hold a seat or a signup in the live season, and where both took part in the same division — one season's division, by a confirmed seat or by results — so that no one stands twice in one season's standings. The same division in name across different seasons is no obstacle, and different divisions of one season are allowed.
- An account holding no driver profile but results or standings of its own in the league shall be refused on the same rule; otherwise its records become the driver's. Every refusal shall change nothing.
- A past account of a driver shall not sign up; the signup button names the driver's current account instead.
- Only a driver's current account leaving the server is the driver leaving it; a past account leaving changes nothing.
- A driver's portrait shall not be carried, a portrait being the picture of the account itself. The one obtained for the account replaced shall be discarded, and the new account's own shall be obtained as any driver's is.

## When the bot stops
- The bot is a program somebody shall keep running. While it is stopped nothing happens.
- When it starts again it shall recover, each recovery being asked of the change queue, which carries it out: the weather phases, and the notice of a mystery round, that came due for a round whose race is still ahead, where the weather module is enabled; the check-in calls that came due for rounds whose results are not in and whose check-in is not over, each posted late where its round's check-in deadline is still ahead, so that drivers answer in the time left, and otherwise not posted and reported to the log channel, any answers left for the round being cleared (decided 2026-09-24, #429; 2026-10-09); the check-in deadlines that came due; the forecasts and check-in messages due to be deleted 24 hours after their round, each where its module is enabled (decided 2026-09-24, #425); a signup window's closing timer, closing the window at once where its moment has passed and moving its season on as a close does; interrupted result submissions, which shall be cleared and reopened with the league manager told to submit again, save one whose sessions are all entered, which goes on waiting for the previous round; the results submission of a round still to be run whose start came due while the bot was stopped, opened late, save under test mode, where `/test-mode advance` opens it in its turn (decided 2026-11-11); the lineup of a round moved ahead after it started whose new start came due while the bot was stopped, taken late, under test mode too, where the results module is on; penalty and appeal reviews, which shall be posted again rather than discarded, a round or amendment whose change is still in hand on the queue being left to it; abandoned amendment channels, which shall be deleted; configuration and placements reviews left standing, which shall be expired; seasons left part-built; the hub's panel, posted again where it was deleted; and a signup channel held for deletion whose 24 hours passed, deleted even where the signup module is off, nothing being posted.
- After a restart, nothing a member does and nothing that happens on Discord shall change the league until everything that came due while the bot was stopped has been taken up. A member's request made during that catch-up shall be answered, as under way or as refused, once it ends, Discord showing it as in progress meanwhile where the bot has not already acknowledged it (see How a change is carried out), as shall a command that sets something and is answered off the queue; a message typed into a channel the bot keeps for one conversation while an earlier one is held shall be turned away as at any other time. The catch-up shall run each module's own recoveries in its own turn, after the league's own and only for a module that is enabled, save the deletion of a signup channel held for deletion, set out above, which runs whatever signup's switch says, no module's recovery being ordered against another's. A step of it that fails, and a slash-command sync Discord refuses, shall be reported in the log channel, as When a command fails sets out for the bot connecting, naming the rounds a step failed for where it failed for some and not as a whole, and the others shall carry on. Decided 2026-11-11 (#440).
- The end of a season shall not be recovered by the bot's own choice: nothing ends a season that a league admin did not ask to end. A completion, cancellation or abort a league admin asked for, cut off by a stop, shall be finished when the bot starts again, as set out below.
- The cancellation notices of a round called off whose kept event came due while the bot was stopped shall be posted late as that event's own post would be: the check-in notice while the check-in deadline is ahead, the forecast note while the race is ahead, the results and standings notes at once, and under test mode the check-in and results notices left to `/test-mode advance`, as Announcing a cancellation sets out. Decided 2026-12-07 (#757).
- Anything else that came due while the bot was stopped is missed.
- A line the log channel failed to take shall be retried until it is delivered, shall survive a restart and a restore (Saving a state and returning to it), and its eventual delivery shall be recorded in the log channel. A line still undelivered after about an hour shall be reported there. A line kept shall be delivered to the log channel as it is set when the line is delivered, so that a log channel set again takes the lines kept for the one before it. The record of a delivery and the report of a line still undelivered shall not themselves be kept: one the log channel cannot take shall be recorded in the host's log alone. Decided 2026-10-27. One line's delivery failing, a locked database for one, shall never stop the others being retried: the rest of that round of retrying is carried out, and the retrying itself shall go on after a fault. A round of retrying that fails, whole or for some of the lines, shall be reported in the log channel by one line, as When a command fails sets out for a timed job, which, like the record of a delivery, is not itself kept. Decided 2026-11-17 (#453). A post of a change that failed stays stopped on its lane as set out under How a change is carried out.
- A change cut off by a stop shall be finished when the bot starts again, from the first step it had not done; no step done is done twice. A job stopped on a failure shall stay stopped across a restart, on its own lane: the bot shall make no try of its own, only Retry or Discard shall move that lane (Retry alone, for a job that cannot be discarded), and a line in the log channel shall say so. Decided 2026-10-02.
- A confirmation open when the bot stopped shall be recorded as lapsed when it next starts, as a lapse is (The record of what changed), naming the member who started it and the command, or the panel as it is named where no command opened it, and saying that it lapsed when the bot stopped. It shall be recorded by one job on the league's lane, in the catch-up and before anything a member asks for is taken up; where that job fails the lane stops with the usual notice, which names it as "recording the confirmations left open at the last stop" and no command or member, and it may be discarded, which leaves the confirmations it covered to be recorded as lapsed at the next start, not lost, and a confirmation that ended but whose end note was discarded is then recorded as lapsed, though it was answered, replaced or closed by a change. A button a restart left on a private or public message shall be answered and recorded, as The record of what changed sets out. Decided 2026-12-01 (#750).

## Test mode
Test mode exists because the bot is almost entirely time-driven, and a season's behaviour
cannot be observed by waiting for it. [Testing with test mode](../how-to/test-mode.md) describes how to use it; this
section states the rules it holds to.

### What test mode is
- Test mode shall be a state of the server, persisted and surviving a restart, switched by a toggle asking what configuring a league asks. It is chosen for a season, and holds for that season until it ends.
- Test mode shall provide a command firing the next scheduled event at once, in the order the events would have fired, without altering the moment any of them was scheduled for.
    - The deletion of a round's forecasts and check-in messages 24 hours after it shall be such an event, each fired in its turn. Decided 2026-09-24 (#425).
    - Advancing a weather step, a round's check-in step or a round's start, and switching test mode off, ask the change queue for the forecast's draw and post, its deletion, the clearing of every forecast, the check-in call, its last notice or its deadline, or the opening of the round's submission, or with the results module off the closing of the round as final, a round's start being armed whatever the modules; the advance's reply says the step is on the queue, or that it was not due where the queue drops it, naming the round's start rather than a submission where results is off. A restart under test mode still posts no late check-in call and no late last notice, and the advance posts the call and then the last notice in their turn. Decided 2026-11-13 for the last notice. Test mode switched off, or a season ending under it, also takes down at once the check-in calls standing and the notices of cancelled rounds [ATT-TST-029, ATT-TST-030]. A weather step of a round whose race has been run is passed over, and the reply names it, every time the command is run. Decided 2026-10-10, 2026-10-12.
    - A round called off keeps three events, and advance offers each in its turn while its notice is still owed: the check-in call, which posts the cancellation notice; the first forecast or a mystery round's notice, which posts the forecast note; and the round's own time, which posts the results and standings notes. Each reply says the cancellation notice, note or notes are on the queue, naming the channel they go to. Nothing of such a round is offered once its notice is given, or its division cancelled, and its own time is not offered while neither the division's results channel nor its standings channel is set; where a channel is set and both notes were discarded, it is offered again. `/season status` lists a cancelled round as called off. Decided 2026-12-04 (#757).
    - A step that has already run shall be passed over though its timer remains, as a mystery round's notice and the clean-ups are, and the advance shall run the next step due in its place; it shall never answer that a step already run was not due. Decided 2026-11-10 (#283).
- Test mode shall provide synthetic drivers, so that a division may be filled and raced without real Discord accounts.
- While test mode is enabled, a league admin shall be able to set a driver's former-driver flag by hand, to true or to false. This shall be possible in no other circumstance.
- Every test mode command but the toggle shall re-read the state at the moment it is given and shall be refused while test mode is off.
- The toggle, setting a former-driver flag, and adding, removing and clearing drivers created by test mode, and signing a list of them up, shall each be a change on the change queue, as How a change is carried out sets out, and each shall be recorded with an audit entry and a line in the log channel. The toggle shall carry the state it sets, judged when it is pressed: a second press while the first waits shall be refused as a repeat rather than switch it back. A fault in the save shall stop the queue until a league admin discards it, the reply then saying that nothing was changed and to run the command again. Decided 2026-11-09 and 2026-11-10 (#283).

### Entering and leaving it
- A server shall be either running a real league or under test, never both. The drivers created by test mode are kept when it is switched off, and shall not make a server that holds them a real league: they take no part in it.
- The toggle shall be refused unless the server holds a season in Configuration. Test mode shall be fixed for the season when its configuration is confirmed, and shall be switched off when the season is completed, cancelled or aborted.
- Test mode shall not be enabled while the server holds a real driver whose state is anything other than Not Signed Up. A driver profile at Not Signed Up is a former driver or pending deletion, and shall not stand in the way.
    - The refusal shall name how many real drivers the server holds, and the state of test mode shall be left unchanged.
- While test mode is enabled:
    - A real driver shall not be placed in a team, nor shall a member holding no profile, who is a real driver once placed. A driver created by test mode shall be placed as any driver is, once its signup is approved, or with the signup module off straight from Not Signed Up. Decided 2026-11-24 (#624).
    - The season shall open its signup windows as any other season does, and a driver created by test mode shall sign up through them as set out under Fake drivers and rosters. A real member pressing Sign Up shall be refused: "Signups are closed while this server is in test mode. Ask an admin to turn it off." Decided 2026-11-23 (#600).
- Enabling test mode shall create two ordinary points configurations, "Standard" and "Half Points", and attach them to the season in Configuration, but only where the server holds no points configuration of any name and none is attached to the season. Where it holds any, test mode shall create, change and attach nothing, and the manager attaches the league's own. The two shall be created together or not at all, as ordinary configurations of the server indistinguishable from ones a league made itself, and each creation, its points and its attachment shall be recorded with an audit entry as `/results config` records them, so that a test season on a new server passes the points requirement of confirming placements without one being built by hand. Decided 2026-11-17 (#547).
    - Test mode shall attach them at no other moment. A season in test mode with no points configuration attached shall be named as a fault by both reviews and refused by the confirmation of the configuration and of placements, as any other season is. Decided 2026-09-23.
- Test mode shall not relax any requirement of confirming placements, the points configurations among them. In particular, a season holding a round whose moment has passed, or a round already inside one of its enabled modules' configured windows, shall be refused under test mode exactly as it is refused otherwise, so a test season built in the past shall not be confirmable — and the first of those shall refuse it with every module switched off. A test season that quietly lost its check-ins would misreport attendance precisely as a real one does, and is a worse thing to be testing against than a calendar that has to be moved forward.
- While test mode is enabled, each `/driver` command, and the `/signup` commands, shall act on a driver created by test mode as on a real one, and the field naming the driver shall take a mention, offering the server's drivers by name as it is typed, in place of Discord's field for a member; test mode off, the commands shall keep the member field. The `/signup` commands shall be swapped with them: while test mode is enabled the server shall show a `/signup` of its own, whose `cancel` names the driver as `/driver` does and whose `start` signs a driver created by test mode up, every other subcommand acting as the member's at the member's tier, `start` being a league admin's, and the member's `/signup` shall be off the server; test mode off, the reverse. A test-mode `/signup` command shall be refused while test mode is off. The server shall show the one form or the other as the state calls for: the toggle, and a test season's completion, abort or cancellation, swap them, and so does a restart and the `!sync` command, by the state held. A refused swap shall be reported as set out under How a change is carried out. The reply to a change or a command that swaps or re-syncs the `/driver` and `/signup` commands, the `!sync` command among them, shall tell the member to reload Discord before using them, and that a reload clears the replies only they can see; a client loaded before the swap still offers the old commands and Discord answers them with `Unknown Integration`, which the bot never sees. A refused swap changes nothing and shall carry no such notice. A restart replies to no one, so the replies that send a member to a restart shall say to reload Discord after it, before using the commands: the restore of a saved state, which only a restart brings back, and a factory reset while test mode is enabled and `/bot init` while the state held is enabled after a pack, which shall run no swap, their reply saying that a restart is required for the `/driver` and `/signup` commands to show correctly. A restart, or the `!sync` command, while no server is claimed shall sync the global commands and take `/driver` and `/signup` off every server the bot is on, so that a restart puts right the server a factory reset left showing the test-mode form. Decided 2026-11-23 (#600), 2026-11-25 (#631).
- Switching test mode off, by the toggle or at the end of its season, completed, cancelled or aborted, shall never delete a driver created by test mode, and shall delete the saved state as set out under Saving a state and returning to it. Decided 2026-11-30 (#729).
    - Every such driver shall be left at Not Signed Up, as a real driver the driver pass retains is, and keep its history entries linked to it, whether or not it had raced. A completed or cancelled season keeps its seats as that season's record alone, so that the driver holds none; the seats and signups of a season aborted, or cancelled before it was raced, go with the season. The roster's listing shall show a driver's seats in the live season only, and a removal or a clearing shall judge a placement in the live season alone, so that a driver kept from a finished season, never signed up and never raced, may be removed. Test mode being off, a kept driver shall appear in no command, list, picture or count, and shall be usable as before once test mode is switched on again.

### Fake drivers and rosters
- A driver created by test mode shall be created at Not Signed Up from a name alone, with no seat, no signup and no nationality, in any state of the season. It shall then go through the signup as any driver does, a league admin starting its signup and answering its wizard for it, the one difference being the preferred teammate, which is typed, such a driver being no member of the server, or be signed up and approved together with others by the command below, and be placed by `/driver assign`, or by the bulk placement above, once approved, indistinguishable thereafter from a real one. With the signup module off there is no signup, and it shall be placed by `/driver assign`, or in bulk, from Not Signed Up. Decided 2026-11-23 (#600), 2026-11-24 (#624), 2026-12-22 (#864).
- A driver created by test mode shall be refused a seat wherever a real driver placed in the same team would be refused for carrying the division past the capacity of a configured template, and nothing shall be written.
- The identifiers of such drivers shall be drawn from a range above any identifier a real Discord account can hold.
- A driver added by the command that adds one shall never be given an identifier that holds a signup, whichever driver it once was, and shall be given the next identifier above the highest still held that does not. Decided 2026-11-30 (#737).
- A driver created by test mode shall never be granted or revoked a Discord role.
- Every driver command shall act on a driver created by test mode as on a real one, in any state of the season, seating, moving, releasing, sacking and rejecting it, and a driver created by test mode may hold a seat in more than one division, as a real driver may. Under test mode a command shall name the driver by mention, and shall refuse text that names no driver, naming what was typed. The bulk placement shall take mentions only, and shall refuse a mention that names no driver as a numbered line. A real driver shall still be refused a placement while test mode is enabled, and reassigning shall refuse a driver created by test mode on either side. Decided 2026-11-23 (#600).
- A driver created by test mode left Unassigned shall be named by its test name, never by its identifier, in the placements review, in the list of unassigned signups and in its export.
- In the results module's penalty and appeals reviews, a driver created by test mode shall be named by its test name beside its mention wherever the review names a driver — the attendees, the staged penalties, pardons and corrections, the approval question's penalties and pardons, and the replies to each press — and a real driver by mention alone. Decided 2026-11-25 and 2026-12-14 (#706).
- The name of a driver created by test mode shall be held to the rules a division's name is held to, whether the driver is added alone or by a roster. Decided 2026-09-21 (#362).
- The commands adding, removing and clearing drivers created by test mode shall run in any state of the season while test mode is enabled, and shall be refused where it is not, or where the server holds no season. The command removing a driver shall name it by mention, and offer the drivers created by test mode, and no other, by name as it is typed, offering none while test mode is off. Decided 2026-12-15 (#593). The command signing a list up, below, is the exception: it runs only while signups are open.
- Removing a driver created by test mode shall be refused where it has ever signed up, that is, where any signup record of it is kept, approved or rejected, in any season, whatever the signup module's switch says; where its signup is in progress, until the signup is finished by approval or rejection, or cancelled; and where it has raced or holds a confirmed seat. A driver who has signed up, and a driver who has raced, are never removed. A driver has raced where its former-driver flag is set or a division it took part in has been recorded; a confirmed seat is a committed placement in the live season. The refusal shall say first that the driver has signed up and is never removed, whatever else holds of it, and otherwise name the one reason that holds, in this order of precedence where several do: that it has raced, that it carries the former-driver flag, or that it holds a confirmed seat. The flag still counts as racing, so a driver kept by it is told it is never removed, with no advice. It shall name `/driver sack` first only for a confirmed seat, since a sack frees nothing else. Clearing a division shall be refused as a whole where any driver seated in it is so held, naming each driver once: those who have signed up first, in a sentence of their own, and the others after, grouped by the reason that holds of each, in the same order: those who have raced, those who carry the former-driver flag, and those in a confirmed seat, the last with the advice to sack first. Decided 2026-11-23 (#600), 2026-11-30 (#737), 2026-12-04 (#738).
- A driver created by test mode shall be flagged on every graphic, and named in every list, from the nationality it holds, which a league manager may set with signup off, and none where it holds none. Where it holds no signup to the season shown, it shall be named from its latest signup of any season, as any driver is. Decided 2026-11-23 (#600), 2026-12-16 (#878).
- A league admin shall be able to start a driver created by test mode on its signup by command, naming it by mention. It shall be refused for a real driver, while test mode is off, while signups are closed, and for a driver whose signup is under way or approved. The signup shall name the driver by its test name wherever it names it, and the admin shall be named as the one who acted. Decided 2026-11-23 (#600).
- A command shall take a whole roster at once, as comma-separated values written one driver to a line, stating the driver's identifier and name. A header line naming the columns shall be accepted and ignored. Every driver it names shall be created as a driver is created singly, save one the server already holds, below.
    - The identifier stated for a driver shall be the identifier the driver is created with. The roster is authoritative, the files generated beside it naming its drivers by those identifiers. The exceptions are an identifier that holds a signup, and an identifier of a driver the server already holds, below.
    - An identifier below the range reserved for test drivers shall be refused. The lowest identifier of the range is within it, and may be imported. Decided 2026-10-29 (#527).
    - Two drivers sharing an identifier, and two sharing a name, shall each be refused.
    - An identifier that holds a signup, a driver created by test mode once having signed up under it and since having been deleted, shall be refused, as an identifier a real driver, or a driver created by test mode under another name or past Not Signed Up, holds is, so that no driver shows another's answers. Decided 2026-11-30 (#737).
    - A line naming a driver created by test mode that the server already holds, at Not Signed Up, under the same name, shall be accepted, so that the roster may be pasted again whole: nothing shall be created for it and the driver shall be left as it stands, whether it was kept from an earlier season or added in this one. The reply shall count the drivers created, and where any line named a driver already held, add "**K** were already on this server and are left as they are." (**1** was ... is left as it is, for one), and the log line shall then record the count. A roster whose every driver is already held shall change nothing, shall write no audit entry, and shall be answered "ℹ️ Nothing changed: every driver of the roster is already on this server." Decided 2026-12-01 (#729).
    - A line naming an identifier a driver created by test mode holds under another name shall be refused, "Line N: the ID X is **Held Name** on this server, not **Line Name**." A line naming a driver created by test mode that is past Not Signed Up shall be refused: "Line N: **Name** has already signed up." where its signup is under way or approved, and "Line N: **Name** is already placed." where it holds a placement with the signup module off. An identifier held by a real driver shall be refused as before. Decided 2026-12-01 (#729).
    - The whole import shall be refused where any driver of it fails any validation, and every fault shall be named at once. Nothing shall be created in that case.
- A league admin shall be able to create drivers from a pasted list and sign them up and approve them in one command, to build a test season quickly while the flow itself is walked by the wizard where it is the subject. The list shall be comma-separated values written one driver to a line, stating the driver's identifier, name and nationality, the nationality left blank for none, which leaves one a driver already held, a header line naming the columns accepted and ignored. Decided 2026-11-24 (#600).
    - It shall obey the signup: it shall be refused unless signups are open, that is, in Signups and in Ongoing, signups open, and while the signup module is off, unconfigured or offers no availability slot. It shall create, sign up and approve, and leave every driver Unassigned with no seat; placing a driver stays `/driver assign` and the bulk placement.
    - Every driver of the list shall be created as a driver is created singly, save one the server already holds at Not Signed Up under the same name, which is signed up where it stands and keeps its identifier, name and history. Every driver of the list shall hold a signup, approved, to the season and the open window, answered with the defaults the signup module's specification names. No channel, wizard, review panel, role, post or timer shall be made for it.
    - The identifier, name and roster rules above hold for it, the refusals of a held driver included, and a nationality shall be refused while the image module's nationality switch ("images config nationality-toggle") is off, naming the switch, and where the bot does not know it. The whole list shall be refused where any driver of it fails any validation, every fault named at once, and nothing shall be written in that case.
- The list of drivers created by test mode shall show each with its identifier, its state, the nationality it holds, marked where it holds none, and every seat it holds, or none, each seat naming its team by both its shorthand and its full name, so that the shorthand a results paste takes can be copied from the list; it may be limited to one division.

### Saving a state and returning to it
- Four commands shall be available for saving the state of the bot and returning to it: one saving, one locking what was saved, one reporting what is saved, and one restoring it. They shall be subcommands of the test mode commands, that being the only circumstance in which they run.
- Every one of them shall be refused unless the server is in test mode, and unless the member holds the league admin role.
- Saving shall copy both the league database and the database of the scheduler, so that the jobs of a season are restored beside the season itself.
- Saving shall replace whatever was saved before, save where the saved state has been locked. It shall replace both databases or neither: a save that fails leaves the previous pair standing. Where there is no scheduler database, the saved state shall hold the league database and no scheduler database, and no earlier scheduler copy shall remain beside it.
- The saved state shall be deleted when test mode is switched off by the toggle, and when the season it was taken for is completed. A locked state shall be deleted with it, the lock refusing a save rather than outliving the run it was taken in. A season cancelled or aborted shall leave the saved state as it stands, being a season abandoned rather than run to its end.
- The lock shall be set and unset by the same command. A state locked shall refuse to be overwritten by a save, and the lock shall record the member who set it and the moment they did.
- Restoring shall be confirmed before anything is done, and shall be confirmed by the member who commanded it and by no other.
- Restoring shall refuse a saved state that cannot be read as a database, and shall refuse before anything of the live state is disturbed.
- Restoring shall prepare both databases or neither: a restore that fails while preparing leaves nothing prepared. Where the saved state holds no scheduler database, it shall bring back an empty one, so that no job the state did not have is left running. A restart that finds one of the two prepared without the other, or one it cannot read, shall discard both, replace neither, and record the restore as abandoned in the host's log and in one line in the log channel as the bot comes up, saying that nothing was restored. Decided 2026-12-14 (#826).
- Restoring shall keep a copy of the state it replaces, so that a restore nobody wanted may be walked back.
- Restoring shall not replace the databases while the bot runs. It shall prepare the replacement, and the replacement shall be made when the bot next starts, before any part of the bot has opened either database. The manager shall be told that a restart is required.
- From the moment a restore is prepared until the restart, the bot shall take nothing. Every slash command, button and form shall be refused, saying that a restore is waiting and that the bot takes nothing until it is restarted, each refusal recorded as one line in the log channel as The record of what changed sets out; no timed work shall run, and no change shall be carried out. What the bot is asked of itself meanwhile, by an event or by its own bookkeeping, shall wait, to be acted on if the bot carries on and lost at the restart; a request a member made just before shall be refused with the same reason; and a message typed meanwhile, a results paste or a wizard answer, shall keep its waiting mark and shall not be acted on, except that one typed where an earlier one still waits its turn is turned away as at any other time. The reply that the restore is prepared shall say so. The owner-only `!sync` text command is not a slash command, button or form and is not refused. Decided 2026-12-14 (#826).
- Preparing a restore shall stand the bot still before anything is copied, so that nothing done meanwhile is lost to the restore or missed by the copy of the state it replaces. The job the bot has in hand shall finish first, the rest of its change waiting with everything else. From the moment the restore is confirmed, every slash command, button and form shall be refused as above, saying that a restore is being prepared and to try again in a minute. From the moment the restore is prepared, or a prepared file that cannot be removed keeps the bot still, the refusal shall say that a restore is waiting. Where that job has not finished within a minute, nothing shall be restored, the bot shall carry on, and the manager shall be told so. Where preparing fails, nothing shall be restored and the bot shall carry on as before, the manager being told so; where a prepared file cannot be removed after a failure, the bot shall stay still and the manager shall be told to restart it. Decided 2026-12-14 (#826).
- A state restored shall carry the test mode flag it was saved with.
- A state restored shall keep the log lines the bot was keeping to deliver again, and not those the saved state kept: one delivered since would otherwise be posted twice, and one kept since would be lost. Decided 2026-12-14 (#826).
- A state restored shall bring back no change waiting: whatever the saved state held of changes asked for and not finished is dropped as it is restored.
- A state restored shall bring back no open confirmation: those the saved state noted, and those open at the restore itself, are dropped unrecorded, since the restart that completes a restore leaves none a member could answer. Decided 2026-12-01 (#750).

### Saving a season before its placements are confirmed
- Where the server is in test mode, the first confirmation of a season's placements shall ask whether the databases are to be saved before it commits anything. The question shall be put after every validation of the season has passed and before the first thing is written.
- The question shall not be put where the server is not in test mode.
- The question shall offer three answers: to save and confirm, to confirm without saving, and to abandon the confirmation.
- Each answer shall close the question in place, replacing its text with what was answered and leaving no buttons — saving the databases and then confirming, confirming without saving, and abandoning, which says that nothing was approved or saved from the question — and the review's expiry at the question shall be said in the question itself, not in a message beside it. Decided 2026-12-01 (#750); 2026-12-25 (#979).
- The question shall be given what remains of the validity of the review, and not a validity of its own. A review left unanswered at this question shall expire exactly when it would otherwise have expired, and the placements shall not be confirmed. The question shall then say that nothing was approved from it, and to run the review again if it is still needed.
- A saved state that cannot be taken shall not refuse the season. The manager shall be told that it was not taken and the confirmation shall continue.

### Clearing the bot's posts
- A league admin shall be able to clear the bot's own old messages from the channels it posts to, to remove what earlier test runs left behind. The command shall be a subcommand of the test mode commands, shall be a league admin's, given in the interaction channel, and shall be refused while test mode is off, as every test mode command is. It shall be test mode's alone: outside the factory reset and a change taking several of the bot's own messages down from one channel, such as a season review's, no command deletes the bot's messages in bulk.
- It shall delete the bot's own messages and never a message of anybody else. It shall leave:
    - every message the bot holds a record of, in any season, whatever the switch of the module that holds it: the hub's panel, a division's lineup and calendar, the posts of results, standings, verdicts and banners, the check-in calls and the attendance posts, the forecasts, the signup button and the messages of the signup, the review panels and prompts, and the notices of a queue stopped;
    - every message still carrying a button, held or not, since the buttons on a signup wizard's questions are found by reading the channel back and kept nowhere else;
    - every message posted at or after the moment the clearing was confirmed, so that its own acknowledgement is left.
- It shall take the one channel the command names, or, where it names none, every channel the bot posts to or reads from, in any season, but the log channel and the channels the bot created (the wizard, submission and amendment channels), which only naming one reaches. The log channel shall be left alone, and naming it shall be refused, saying so.
    - A channel named that is gone, or where the bot lacks View Channel, Read Message History or Manage Messages, shall be refused, naming the channel and the permission. Where none is named, a channel gone or not manageable shall be passed over and named, and the rest cleared.
- It shall show, before anything is deleted, how many messages it would take from each channel, to the member alone, and ask the member who gave the command to confirm; no other member may. A preview records nothing, and where there is nothing to delete the member shall be told so, with nothing to confirm and nothing recorded.
    - The counts are as of the preview. The messages shall be chosen when the clearing's turn comes, from the channel as it stands then, so that a message posted after the preview and before the confirmation is taken, and one posted after the confirmation is not.
- A confirmed clearing shall be a change on the change queue, as How a change is carried out sets out: refused again at its turn, in the same words, where test mode is off or a channel named is no longer one the bot may clear, and carrying one job for each message deleted. A deletion that fails shall stop the queue until it is retried or discarded; a message discarded is left standing and the outcome shall say so, and a message already deleted by hand is left gone. Only the same clearing, the same channel or none, shall be refused as a repeat of one not yet started.
- Cancelling the confirmation, and leaving it to lapse, shall each be recorded once in the log channel, as The record of what changed sets out, and delete nothing.
- A clearing shall be recorded by one line in the log channel, naming the member and the command, the number of messages deleted in each channel, the channels passed over and the number that could not be deleted. It changes no league configuration and shall carry no audit entry. Decided 2026-12-04 (#753), in place of the command that deleted one to ten of the bot's own messages in a channel, which is retired.
