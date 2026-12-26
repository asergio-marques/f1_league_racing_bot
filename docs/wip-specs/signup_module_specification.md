# Signup module
- [SGN-MOD-001] The signup module governs how a person becomes a driver of a league: the channel they sign up in, the questions the wizard asks, and the approval that admits them.
- [SGN-MOD-002] What a driver *is* — the driver profile, its states, the former-driver rule, a driver's accounts, and placement into a division and team — is specified in [the core specification](core_specification.md), a driver existing whether or not this module is enabled.
- [SGN-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them. A league admin may do whatever a league manager may.

## Switching the module on and off
- [SGN-MOD-004] The module shall be switched on by "module enable signup" and switched off by "module disable signup", each a league admin's command, taking the name of the module and nothing else.
- [SGN-MOD-005] Switching on a module already on, and switching off one already off, shall be refused.
- [SGN-MOD-006] The module shall be switched on, switched off and configured only while the server holds no active season, or while its active season is in Configuration. Confirming the season's configuration fixes all of it until that season ends, with the exceptions below.
  - [SGN-MOD-007] A setting asked for after that shall be refused, naming the season and saying when the setting is available again.
  - [SGN-MOD-008] A signup channel no longer on the server may be replaced at any time, as set out under The signup channel.
  - [SGN-MOD-037] Time slots may be added and removed until the season's signups first open, as set out under Time slots.
- [SGN-MOD-009] Switching the module on or off shall leave the nationality each driver holds as it stands.

### Switching on
- [SGN-MOD-010] Switching the module on again shall check the channel it kept and put the bot's permissions back on it before the module comes on, so that nothing is left half set, as the core specification's "Modules" has it.
  - [SGN-MOD-011] The kept channel shall be checked first:
    - [SGN-MOD-012] one no longer on the server shall be named;
    - [SGN-MOD-013] one another setting has taken meanwhile shall be cleared from the module and named;
    - [SGN-MOD-014] one on which the bot lacks a permission the module needs shall stop the switching on, the module staying off, naming what is lacking and the ways out.
  - [SGN-MOD-015] The bot's permissions shall then be set as they are when the channel is set, with the league's base role as it then stands. What a league set on the channel by hand beside them shall stand.
  - [SGN-MOD-016] Where setting them fails part-way, or the module cannot be saved afterwards, what was set shall be taken back, the module shall stay off, and the league admin shall be told to switch it on again.
  - [SGN-MOD-017] Where Discord refuses that taking back, the reply and the log channel shall say that the bot's permissions were left on the channel, naming it, and that switching the module on again, or removing them by hand, puts it right.
- [SGN-MOD-018] The reply shall say that signup is enabled and name a kept channel that is to be set again, where there is one. It shall not list what is still to be configured.

### Switching off
- [SGN-MOD-019] Switching the module off shall keep the signup channel, the time slots, the question settings, the signups kept with each season and the configuration kept beside them. All shall stand again when the module is next switched on. The league's base role and driver role, being core's, are untouched.
- [SGN-MOD-020] The signup channel shall stay hidden as it was: @everyone stays denied View Channel, and the base role and the bot keep their permissions there.
- [SGN-MOD-021] The manager role and the league admin role shall keep View Channel and be allowed Use Application Commands, but shall no longer be given Send Messages there. What a league set on the channel by hand beside it stands.
  - [SGN-MOD-022] Where Discord refuses to take Send Messages off those roles, the module shall still be switched off, and the reply and the log channel shall name the channel and say that Send Messages is to be removed there by hand.
- [SGN-MOD-023] While the module is off it shall answer for no channel, so that another setting may take the signup channel. A channel so taken keeps the permissions signup left on it until they are changed by hand.
- [SGN-MOD-024] Where a signup window is still open, switching the module off shall close it first, as set out under Closing the window.
  - [SGN-MOD-025] As the module is fixed from the confirmation of a season's configuration until the season ends, this arises only where the season's end left the window open, its own close having been discarded. No season is then moved.
  - [SGN-MOD-026] Where the window has opened, closed or reopened since the switching off was asked for, it shall be refused and nothing changed.
  - [SGN-MOD-027] Where the window was closed but the switching off itself was then discarded, the reply shall say that the module is still on, that signups were closed, and how many drivers were returned.
- [SGN-MOD-028] A driver's signup channel awaiting its deletion shall still be deleted on time while the module is off, nothing being posted, whether its signup ended before the switching off or with a season's end followed by it. One whose time passed while the bot was stopped, or whose timer was lost, shall be deleted when the bot next starts, the module being on or off.
- [SGN-MOD-029] No other timer of a signup shall run while the module is off: no signup is then ended for inactivity, nor its driver told so after a restart.
- [SGN-MOD-030] "signup config view" is the only signup command that shall remain available while the module is off.

## What the module needs of the season
- [SGN-MOD-031] While the module is on, the confirmation of a season's configuration shall be refused until the signup channel, the league's base role and its driver role are set, the channel is on the server and holds what the bot needs there, both roles are on the server, and the driver role is one the bot can grant. The configuration review shall name every fault and withhold its button.
- [SGN-MOD-032] While the module is on, the first confirmation of a season's placements, from Placements, shall be refused where the signup channel is unset, no longer on the server, or lacks what the bot needs there. The placements review shall name the fault and withhold its Approve button, and the approval shall judge it again when it comes up to run. None of it is judged again where placements are confirmed mid-season.
  - [SGN-MOD-033] Once the configuration is confirmed, a channel lacking what the bot needs is put right by giving the bot those permissions, since the command setting the channel is then refused unless the channel is gone from the server.
- [SGN-MOD-034] While the module is on, the configuration review, and the placements review run while the season is in Placements, shall each show the signup channel, the time type, whether a time image is required, whether a nationality is asked, and every time slot.
- [SGN-MOD-035] Opening and closing the window moves the season between its stages, as set out under Opening the window and Closing the window, and as the core specification's "The life of a season" has it.
- [SGN-MOD-036] With the module off, no signup is made or approved, and drivers are placed as the core specification's "Placement into a division and team" sets out.

## Concepts
- [SGN-CON-001] Signup - What a driver submits, through the wizard, to take part in a season: their answers, the season and the window it came through, and whether it was approved.
- [SGN-CON-002] Signup window - The time during which drivers may sign up, from its opening to its close. A season may have several, one at a time.
- [SGN-CON-003] Signup channel - The one channel of the league, set by "signup channel", in which the "signups are open" and "signups are closed" messages stand, with the Sign Up button.
- [SGN-CON-004] Driver's signup channel - The private channel the bot opens for one driver's signup, in which the wizard asks its questions and the signup is reviewed.
- [SGN-CON-005] Wizard - The run of questions in a driver's signup channel. It stands at the question the driver is to answer, or is **unengaged**, asking nothing. Those are its only states.
  - [SGN-CON-006] Each driver has a wizard of their own, standing where that driver stands. Any number of drivers may sign up at once, each independently of the others.
  - [SGN-CON-007] The wizard is unengaged while a signup awaits review or a correction is being chosen, and once the driver becomes Unassigned or Not Signed Up.
- [SGN-CON-008] Time slot - A day of the week and a time of day, in UTC, at which a driver may say they can race.
- [SGN-CON-009] Signup track - A track chosen as the window opens, for which each driver is asked a time.
- [SGN-CON-010] Signup under way - A signup whose driver is in one of four states, which the core specification names: Pending Signup Completion, while the wizard asks its questions; Pending Admin Approval, while the signup awaits review; Awaiting Correction Parameter, while a league manager chooses what is to be corrected; and Pending Driver Correction, while the driver corrects it.
- [SGN-CON-011] Unsettled signup - As the core specification defines it: one whose driver is Unassigned, Pending Admin Approval, Awaiting Correction Parameter or Pending Driver Correction.
- [SGN-CON-012] Review panel - The message in a driver's signup channel that shows their answers, with the Approve, Request Changes and Reject buttons.
- [SGN-CON-013] Hold - The 24 hours for which a driver's signup channel is kept after the signup ends, readable by the driver but closed to their typing, before it is deleted.
- [SGN-CON-014] "The league's queue", "a driver's lane", "stop", "Retry" and "Discard" are to be understood as the core specification's "How a change is carried out" has them. A driver's lane is the lane of their signup channel.

## Configuring the signup module
- [SGN-SET-001] Every command under "signup" is a league manager's, save "signup start", which exists in test mode alone and is a league admin's.
- [SGN-SET-002] Whether a driver is asked their nationality is no setting of this module. It is the nationality switch of the image module ("images config nationality-toggle"), on by default, as the image specification sets out. It governs the wizard whatever the state of test mode.

### The signup channel
- [SGN-SET-003] The signup channel shall be set by "signup channel".
  - [SGN-SET-004] Naming the channel already set shall change nothing, its permissions included.
  - [SGN-SET-005] It shall not be the interaction channel, nor, as the core specification's "Channels" has it, any other channel the bot already uses.
- [SGN-SET-006] The module shall use the league's base role and driver role, which are core's and set by core's own commands.
- [SGN-SET-007] While the module is on, the signup channel shall be visible only to the bot and to holders of the base role, the manager role and the league admin role.
  - [SGN-SET-008] Holders of the base role shall be able to press the buttons there. No other interaction shall be possible to them in the channel: no message, thread, reaction or slash command.
  - [SGN-SET-009] Holders of the manager role and of the league admin role shall be able to send messages there, and shall keep whatever else they can do there, whether or not they hold the base role too.
- [SGN-SET-010] Setting the signup channel shall set those permissions upon it.
  - [SGN-SET-011] They replace every permission set on the channel before, those set by hand included.
  - [SGN-SET-012] The bot's Mention @everyone, @here and All Roles there shall be kept where the bot held it, and never given where it did not.
- [SGN-SET-013] Setting the league's base role shall give the new role its permissions there and take away those of the role it replaces, leaving every other permission on the channel as it stands, whether the module is on or off. While the module is off, a kept channel that another setting has since taken shall be left alone.
  - [SGN-SET-058] Where Discord refuses those permissions, the base role shall stay set, and the command's reply and the log channel shall both say that the signup channel's permissions could not be updated and are to be put right by hand.
- [SGN-SET-057] Changing the manager role or the league admin role shall leave the permissions of the signup channel, and of the drivers' signup channels already open, as they stand. The league gives the new role its access there, and takes away the old one's, by hand. A driver's signup channel opened afterwards is given the roles as they then are.

#### What the bot needs there
- [SGN-SET-014] The bot needs, on the signup channel:
  - [SGN-SET-015] View Channel and Send Messages, to post there;
  - [SGN-SET-016] Manage Channel and Manage Permissions, to set who may see it;
  - [SGN-SET-017] Mention @everyone, @here and All Roles, only where the base role does not allow anyone to mention it, so that the opening of signups notifies the holders of the role.
- [SGN-SET-018] Embed Links is not needed there.
- [SGN-SET-019] All of it shall be asked for by "signup channel", by the switching on of the module, by the configuration review and by the confirmation of placements. "signup open" shall ask for what it needs to post and to ping.
- [SGN-SET-020] A refusal over a base role the bot cannot ping shall name both ways out: give the bot Mention @everyone, @here and All Roles in the signup channel, or let anyone mention the base role. Where another permission is missing beside it, the second way shall be offered for the mention alone.

#### Setting and replacing it
- [SGN-SET-021] "signup channel" shall refuse a new channel on which the bot lacks anything it needs, in the words every command setting a channel uses, both when it is asked and when the change starts.
- [SGN-SET-022] It shall be refused, before anything is changed, where the bot lacks Manage Channel or Manage Permissions on the old signup channel, which it is to clear, naming both and the channel.
- [SGN-SET-023] Where the league's server is not to hand, the command shall fail with nothing changed, the member being told to run it again.
- [SGN-SET-024] The permissions shall be set after the channel is saved: the new channel's first, and the old channel's cleared last, so that a refusal on the new channel never leaves the old one already cleared.
  - [SGN-SET-025] Clearing the old channel removes every permission set on it, those set by hand included, so that it is as visible as its category or the server makes it.
  - [SGN-SET-026] Where Discord refuses a permission on the new channel, that channel stays the signup channel, the old one is cleared all the same, and the command shall say that the permissions on it could not be set, and why, for the league to put right by hand.
  - [SGN-SET-027] Where the old channel's permissions cannot be cleared, the move stands, and the command shall name the old channel, to be put right by hand.
- [SGN-SET-028] Where the configuration of the active season is confirmed and the signup channel is no longer on the server, the command shall be allowed all the same, to replace it, even while the queue is stopped.
- [SGN-SET-029] Where signups are open when the channel is replaced, the "signups are open" message, with its Sign Up button, shall be posted in the new channel once its permissions are set.
  - [SGN-SET-030] It shall be taken down from there when signups close. Nothing is taken down from the old channel, which is no longer on the server.
  - [SGN-SET-031] Where it cannot be posted, the command shall say so.
    - [SGN-SET-032] It shall add that drivers cannot sign up until signups are closed and opened again, and name any part of the message left standing, to be deleted by hand.
  - [SGN-SET-033] No Sign Up button shall be posted while a close's "signups are closed" message waits on the queue, whether or not the queue is stopped. The reply shall say that no button was posted because signups are closing, and that Retry on the close's notice posts the closed message in the new channel.
- [SGN-SET-034] Where signups are closed when the channel is replaced, and the "signups are closed" message stands in another channel, it shall be posted in the new channel once its permissions are set, and only then taken down from the other, so that the signup channel always shows one message or the other. A replacement for a channel no longer on the server receives it too.
  - [SGN-SET-035] Where it cannot be posted, the command shall say so. The message stays where it was, for the next opening to take down, or, where that channel is gone from the server, the reply shall say that no message stands to take down.
  - [SGN-SET-036] Where it is posted but cannot be taken down from the old channel, the command shall name the message, to be deleted by hand, and the failure shall be recorded in the log channel.
  - [SGN-SET-037] Where no such message stands, nothing shall be posted.

### The questions
- [SGN-SET-038] "signup time-type" shall switch between "Time Trial" and "Short Qualification", which is what the wizard calls the times it asks for. It is "Time Trial" by default.
- [SGN-SET-039] "signup time-image" shall switch on and off whether a time is accepted only with an image. It is on by default.

### Time slots
- [SGN-SET-040] No time slot is configured by default, and no more than 25 may be.
  - [SGN-SET-056] A season's configuration may be confirmed with none configured.
  - [SGN-SET-059] Time slots may be added and removed until the season's signups first open, and are then fixed until the season ends.
- [SGN-SET-041] "signup time-slot add" shall add a time slot, taking a day of the week and a time of day, in 24-hour form or with am or pm.
  - [SGN-SET-042] The time is accepted in any common spelling — "14:30", "14.30", "14h30", "1430", "7pm", "2:30 pm", or an hour alone — and is always shown in 24-hour form. A time that cannot be read shall be refused.
  - [SGN-SET-043] A day and time already configured shall be refused.
- [SGN-SET-044] Slot times are recorded and shown in UTC, and no time zone shall be configurable.
- [SGN-SET-045] Each time slot shall be shown with a number, its position in chronological order. The number is a convenience of display: adding or removing a slot renumbers every later one.
- [SGN-SET-046] "signup time-slot remove" shall remove the time slot of the number given. It shall be refused where none is configured.
  - [SGN-SET-047] A number that no slot holds shall be refused.
  - [SGN-SET-048] The slot removed is the one that held the number when the command was run, even where a change ahead of it has renumbered the list since. Where that slot is already gone, the command shall be refused.
- [SGN-SET-049] Adding and removing a slot shall each be answered with the whole list as it then stands.
- [SGN-SET-050] "signup time-slot list" shall list the configured time slots, each with its number, day and time.
- [SGN-SET-051] A driver's recorded availability shall follow the time slot itself, never its number. Changing the list shall not change what any driver is recorded as having said, and a slot removed and added again at the same day and time shall again mean what the drivers who chose it meant.
- [SGN-SET-052] Where a driver's recorded availability names a time slot that no longer exists, it shall be shown as an unknown slot, and shall mark no column of the export of unsettled signups.

### Viewing the configuration
- [SGN-SET-053] "signup config view" shall show the signup channel, the base role, the driver role, whether signups are open, the time type, whether a time image is required, and the image module's nationality switch with the command that sets it.
  - [SGN-SET-054] It shall answer as text, seen only by the member who ran it, under three headings: Channel and roles, Signups, and Questions.
  - [SGN-SET-055] A channel or role not set shall be shown as not configured, with the command that sets it. One no longer on the server shall be shown as not found.

## The signup window

### Opening the window
- [SGN-WIN-001] "signup open" shall open the signup window, taking any number of signup tracks, none included, and optionally a close time.
  - [SGN-WIN-002] The tracks given are the ones each driver is asked a time for, and shall be kept with the window.
  - [SGN-WIN-003] Tracks are given by their numbers in the league's list of tracks, separated by spaces or commas. An unknown one shall refuse the whole command, naming every unknown number and the range that is valid. A number given more than once shall refuse it too, naming the number.
  - [SGN-WIN-004] Where no track is given, no time shall be asked for, and drivers shall have no time sum to be seeded on.
- [SGN-WIN-090] "signup open" is available only while the active season is in Waiting or in Ongoing.
- [SGN-WIN-005] Opening the window shall move the season from Waiting to Signups, or from Ongoing to Ongoing, signups open.
- [SGN-WIN-006] Signups shall not be opened while the signup channel, the base role or the driver role is unset, while either role is no longer on the server, or while the driver role is one the bot cannot grant, as the core specification sets out. Every such fault shall be named at once, with the command that puts it right.
- [SGN-WIN-007] Nor, those being in order, shall they be opened:
  - [SGN-WIN-008] while signups are already open, which is judged before any of the above, and refused alone;
  - [SGN-WIN-009] while no time slot is configured;
  - [SGN-WIN-010] while the signup channel is no longer on the server;
  - [SGN-WIN-011] while the bot lacks View Channel or Send Messages on the signup channel, the refusal naming what it needs; or
  - [SGN-WIN-012] while it cannot ping the base role there, the refusal naming both ways out.
- [SGN-WIN-013] Every refusal shall be made before anything is posted, and recorded in the log channel.
- [SGN-WIN-014] Opening the window is a change of the change queue. Signups shall be open only once the "signups are open" message is up: a post Discord refuses stops the queue with signups still closed, and discarding it leaves them closed, the outcome saying so.
  - [SGN-WIN-015] The message shall be posted in the signup channel as it stands when the post is made, and not as it stood when the command was run.
  - [SGN-WIN-016] Where the arming of the close time is discarded, signups are open without it, and the reply shall say so, how to arm it again, and that the bot arms it when it next starts.

#### The "signups are open" message
- [SGN-WIN-017] The message shall stand in the signup channel with the Sign Up button beneath it.
- [SGN-WIN-018] It shall give:
  - [SGN-WIN-019] the time slots;
  - [SGN-WIN-020] the signup tracks, or that none is specified;
  - [SGN-WIN-021] the time type;
  - [SGN-WIN-022] whether an image is required with each time;
  - [SGN-WIN-023] whether a nationality is asked;
  - [SGN-WIN-024] the close time, only where one is set and still to come; and
    - [SGN-WIN-025] It is shown in each reader's own time zone, with the time remaining.
  - [SGN-WIN-026] last, a mention of the base role and a line asking its members to click below to sign up.
- [SGN-WIN-027] It shall be plain text and never an embed, so that the mention notifies the members holding the role. It shall ping nobody else.
- [SGN-WIN-028] A message too long for one post shall be posted in as many as it needs, in order, the mention and the button on the last. The parts shall be taken down together, however the window closes.
  - [SGN-WIN-029] Where Discord refuses a part after others are posted, those posted shall be taken down before the post is tried again. Where the post is discarded instead, the outcome shall name the parts left standing, to be deleted by hand.
- [SGN-WIN-030] The "signups are closed" message of the last close shall be taken down only once the "signups are open" message is up, and from the channel it was posted in, so that the signup channel always shows one or the other. This holds where the module was switched off and on again between the two.
  - [SGN-WIN-031] Where taking it down is discarded, signups are open all the same, and the reply shall name the message, to be deleted by hand.

### The close time
- [SGN-WIN-032] A close time is a date and time in ISO 8601 form, in the future, read as UTC where it gives no time zone. At that moment the bot shall close the window itself.
- [SGN-WIN-033] It may be set as the window opens, by "signup open", or afterwards, by the commands below. The two shall hold to one rule on what a valid close time is.
- [SGN-WIN-034] The three commands below shall be refused while signups are closed.
- [SGN-WIN-035] "signup close-time add" shall set a close time. It shall be refused where one is set and still to come, the refusal naming "signup close-time modify".
- [SGN-WIN-036] "signup close-time modify" shall replace a close time still to come with another. It shall be refused where there is none, the refusal naming "signup close-time add".
  - [SGN-WIN-037] Given the time already set, it shall change nothing and say so.
- [SGN-WIN-038] "signup close-time cancel" shall clear the close time, signups then staying open until closed by hand. It shall be refused where none is set.
- [SGN-WIN-039] A close time already passed counts as none for "signup close", "signup close-time add", "signup close-time modify" and the "signups are open" message. "signup close-time cancel" alone treats it as set.
  - [SGN-WIN-040] It is not cleared by passing. Where the bot's own close at that time was discarded, it stays, counting as none, until the window is closed, or the time is replaced or cancelled. Cancelling it is the one way to keep signups open past it, since the bot closes the window when it next starts.
  - [SGN-WIN-041] Where "signup close-time add" replaces a time already passed, the audit entry shall record the passed time as the value replaced.
- [SGN-WIN-042] Where a close time is saved but the automatic close could not be armed, the reply shall say so, and that the bot arms it when it next starts.

### Closing the window
- [SGN-WIN-043] The window shall be closed by "signup close", which takes no parameters; at its close time; at the end of the season; when every division of the season is done; or by switching the module off.
- [SGN-WIN-044] Closing the window by command or at its close time shall move the season from Signups to Placements. From Ongoing, signups open, it shall move it to Ongoing, placements where any signup is unsettled, and to Ongoing where none is.
- [SGN-WIN-045] Closing the window shall return to Not Signed Up only the drivers in Pending Signup Completion.
  - [SGN-WIN-046] Drivers in Pending Admin Approval, Awaiting Correction Parameter and Pending Driver Correction shall keep their place, and may still be approved, rejected or corrected after the window has closed. A league manager may ask for changes after it has closed.
  - [SGN-WIN-047] A driver's last answer still waiting its turn when the close runs is overtaken by it, and the driver is returned as the others are.
  - [SGN-WIN-048] Where the season ends, or is wound down because every division of it is done, the others are returned too, as the core specification's "The driver pass" and "Pending completion" have it.
- [SGN-WIN-049] Each driver returned shall be told once, in their signup channel, that signups have closed, and the channel shall then be held, as set out under The notice and the hold, even where the bot was stopped part-way. A driver who has begun a new signup since shall be left alone.
- [SGN-WIN-050] The Sign Up button shall be taken down, from the channel it was posted in even where the signup channel has since been replaced, and a "signups are closed" message shall be posted in the signup channel as it stands when the post is made.
  - [SGN-WIN-051] That message shall notify nobody.
  - [SGN-WIN-052] A Sign Up button that could not be taken down shall start nothing: a press shall be refused, signups being closed, unless the module is on and signups are open.

#### "signup close"
- [SGN-WIN-053] "signup close" shall be refused:
  - [SGN-WIN-054] where signups are not open;
  - [SGN-WIN-055] while a close time is set and still to come, the refusal giving the time and naming "signup close-time cancel"; and
  - [SGN-WIN-056] while the season's completion, cancellation, abort or wind-down to Pending completion is in hand on the queue, waiting, running or stopped. The refusal shall say that the season's end is in hand and closes signups itself, name its job, and say to press Retry or Discard on its notice if it has stopped. It shall be refused at once, before any confirmation is asked for.
- [SGN-WIN-057] Where no signup is under way, the window shall be closed at once.
- [SGN-WIN-058] Where any is, the league manager shall first be asked to confirm, in a private panel that lists the drivers whose signups are under way, each with a link to their signup channel. The lists are as set out below.
  - [SGN-WIN-059] The drivers the close returns to Not Signed Up shall be listed apart from those it does not, and the panel shall say plainly that the latter keep their place and may still be approved, rejected or corrected.
  - [SGN-WIN-060] Each of the two lists shall name at most ten drivers, and give the number of the rest.
  - [SGN-WIN-061] Where every signup under way is one the close leaves alone, the confirmation shall still be asked for, and shall say that nobody will lose their signup.
- [SGN-WIN-062] The panel shall close in place once answered, with no buttons, and say there what became of it:
  - [SGN-WIN-063] on "🔒 Close signups", "✅ Confirmed. The outcome follows.";
  - [SGN-WIN-064] on "Keep it", "↩️ Kept. Nothing was done from this confirmation.";
  - [SGN-WIN-065] after five minutes, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/signup close` again if it is still needed."
  - [SGN-WIN-066] "Keep it" and a lapse shall each be recorded, saying that nothing was done from the confirmation and that the command is to be run again if it is still needed, and claiming nothing of whether signups are open.
- [SGN-WIN-067] Only the league manager who ran the command may answer the panel. A press by anyone else shall be refused as not theirs, recorded, and leave the panel as it stands.
- [SGN-WIN-091] A second press of the panel, arriving before the first has closed it, shall be refused and recorded.
- [SGN-WIN-068] A confirmation answered after the window has changed shall be refused, and nothing closed:
  - [SGN-WIN-069] where signups are no longer open, a second confirmation answered after the first has closed them included;
  - [SGN-WIN-070] where signups were closed and opened again since it was asked;
  - [SGN-WIN-071] where a close time still to come has been set since, in the words of the command's own refusal; and
  - [SGN-WIN-072] where the season's end has come to be in hand, both when it is pressed and when the close comes to run.
- [SGN-WIN-073] Once the window is closed, the reply shall say so, and, where the close was confirmed, how many drivers were returned to Not Signed Up.

#### Carrying out a close
- [SGN-WIN-074] Every close is a change of the change queue. The window is recorded closed, and the season moved on, only as the "signups are closed" message is posted, so that a post Discord refuses stops the queue with signups still open.
- [SGN-WIN-075] A step of a close that fails shall stop the queue until it is retried or discarded. One discarded shall be named in the reply, where a member asked for the close, and in the log channel:
  - [SGN-WIN-076] drivers who could not be returned to Not Signed Up. Every one of them keeps their signup as it stands, with their state, their signup channel and its timers, and is neither told nor their channel locked;
  - [SGN-WIN-077] a driver who could not be told that signups had closed. Until the notice is retried or discarded, nothing of their channel is locked or set for deletion; once it is discarded, the channel is locked and set for deletion all the same;
  - [SGN-WIN-078] a channel that could not be locked, saying that the driver can still type in it until it deletes itself a day on, and that it may be deleted by hand sooner;
  - [SGN-WIN-079] a channel that could not be set for deletion, to be deleted by hand;
  - [SGN-WIN-080] the Sign Up button, where it could not be removed; and
  - [SGN-WIN-081] the window itself, where it was not closed. The reply shall say that signups were not closed and that the command is to be run again. That is not refused for the close time even where the close discarded was the automatic one, its close time having passed.
- [SGN-WIN-082] A driver whom the close finds already moved on shall be left alone: neither counted, nor told, nor their channel held. That is no failure.
- [SGN-WIN-083] A season whose end, or whose wind-down to Pending completion, is in hand on the queue closes the window itself, and no other close shall move it on. The bot's own close shall then be dropped as no longer due; where it has begun but not yet returned its drivers, it shall return none, close nothing and write no line.
  - [SGN-WIN-084] A wind-down counts only while the season is raced with every division finished or cancelled. One the bot asks for in case a division was the last, and drops when it was not, holds no close back.
- [SGN-WIN-085] In a close made by a season's end:
  - [SGN-WIN-086] a driver whose closing notice is discarded shall be named, in the outcome of a completion, a cancellation or an abort, as having had their signup channel closed without its notice. Where every division is done, the log channel's record of the discard alone names it;
  - [SGN-WIN-087] discarding the "signups are closed" message drops that post alone, the outcome saying that the window was not recorded closed. Each driver returned shall still be told and their channel locked; and
  - [SGN-WIN-088] a "signups are closed" message that went out, but whose record of the window closed then failed and was discarded, shall stay, and "signup close" records the window closed; and
  - [SGN-WIN-089] a driver whose signup has ended and who has no signup channel left shall be passed over, and named in the outcome and in the log channel as having had none left to tell. So it is where a close cut off by a stop of the bot is finished.

## The wizard

### Starting a signup
- [SGN-WIZ-001] A driver starts a signup with the Sign Up button, which is for members holding the league's base role.
- [SGN-WIZ-002] The driver shall be in Not Signed Up. Starting shall move them to Pending Signup Completion.
  - [SGN-WIZ-003] A driver whose earlier signup ended without their being approved may start another as often as they wish while signups are open.
  - [SGN-WIZ-004] A signup starts with no answers, whatever the driver gave in an earlier one.
- [SGN-WIZ-005] The button shall refuse, privately, naming what stands in the way:
  - [SGN-WIZ-065] a member who does not hold the league's base role, a league manager or a league admin included;
  - [SGN-WIZ-006] a driver whose signup is under way, or already approved;
  - [SGN-WIZ-007] a past account of a driver of the league, naming the driver's current account: a signup is made from the account the driver uses now;
    - [SGN-WIZ-008] A league manager may make a past account current again with "driver reassign", but not while signups are open, nor while either account has a signup in progress, as the core specification's "A driver's accounts" has it. The driver therefore signs up from their current account, and may be moved to the other once their signup is approved and the window has closed.
  - [SGN-WIZ-009] any driver, while signups are closed, or while a close of the window waits on the queue, saying that signups are closing;
  - [SGN-WIZ-010] any driver, where the bot may not create a channel, or the category the channel would stand in has no room for another; and
  - [SGN-WIZ-011] a real member, while test mode is on, saying that signups are closed while the server is in test mode.
- [SGN-WIZ-012] The driver's Discord username and their display name on the server shall be recorded as the signup starts.
- [SGN-WIZ-013] A signup shall be made throughout, its corrections included, under the settings that stood when its channel was made: whether a nationality is asked, the time type, whether an image is required, the time slots, the signup tracks and the teams offered.

#### The driver's signup channel
- [SGN-WIZ-014] The bot shall open a private channel for the signup, named "username-signup", visible only to the driver, to holders of the manager role and to holders of the league admin role.
  - [SGN-WIZ-015] The username is written in lower case, with a hyphen in place of any character but a letter from a to z, a digit, an underscore or a hyphen.
  - [SGN-WIZ-016] The channel shall stand in the same category as the league's signup channel, or in none where that has none.
- [SGN-WIZ-017] Holders of the manager role and of the league admin role may write in every other driver's signup channel at any time.
- [SGN-WIZ-018] A channel left by an earlier signup of the driver shall be deleted first, before the new one is made.
- [SGN-WIZ-019] The channel is made when the league's queue reaches it. Where Discord refuses it all the same, the queue stops until it is retried or discarded.
  - [SGN-WIZ-020] Where it is discarded, the driver stays Not Signed Up and shall be told to press Sign Up again.
- [SGN-WIZ-021] Once the channel stands, the reply to the button shall link it.
- [SGN-WIZ-022] The first message in the channel shall welcome the driver, mentioning them, and put the first question.

### The questions
- [SGN-WIZ-023] The wizard shall put these questions one at a time and in this order, each only once the one before it has been answered:
  - [SGN-WIZ-024] **Nationality**, only where the image module's nationality switch is on. A nationality adjective ("British"), a country's name ("United Kingdom") or "other" is accepted, in any case. A two-letter country code is not. Every member state of the United Nations is known, and Palestine and Taiwan beside them.
    - [SGN-WIZ-069] A country shall be known by the name the United Nations gives it and by its everyday names ("Türkiye" and "Turkey", "Cabo Verde" and "Cape Verde", "Great Britain" and "United Kingdom"), with or without its accents and hyphens, and with either form of apostrophe.
    - [SGN-WIZ-025] It is kept as one nationality adjective, whichever form was typed. "Other" is kept as "Other".
  - [SGN-WIZ-026] **Platform**, one of Steam, EA, Xbox and PlayStation, by button.
  - [SGN-WIZ-027] **Platform ID**, typed.
    - [SGN-WIZ-028] An empty one shall be refused.
  - [SGN-WIZ-029] **Availability**, one or more time slots, picked from a menu that lists each by its day and time, in chronological order and without its number.
  - [SGN-WIZ-030] **Driver type**, Full-Time Driver or Reserve Driver, by button. It is asked whether or not the league runs with reserves, as the core specification has it.
  - [SGN-WIZ-031] **Preferred teams**, up to three of the league's teams, ranked. Asked of a full-time driver only, never of a reserve.
    - [SGN-WIZ-032] They are picked one at a time, by button, in order of preference, a team already picked not being offered again.
    - [SGN-WIZ-033] Each team is offered and recorded by its full name, in the order the core specification lists them, the Reserve team not among them.
    - [SGN-WIZ-034] "No Preference" may be pressed instead of picking.
      - [SGN-WIZ-035] Pressed after one or two picks, it ends the question and keeps the picks made.
    - [SGN-WIZ-036] A button shall record the team its label names, whichever message it is pressed on. A team already picked shall be refused.
  - [SGN-WIZ-037] **Preferred teammate**, a member of the server picked from Discord's own list of members, or "No Preference".
    - [SGN-WIZ-038] Only a member holding the league's base role shall be taken, and never the driver themself.
    - [SGN-WIZ-039] A pick of anyone else, or of a member no longer on the server, shall be refused, saying why, the role being judged as the pick is processed.
    - [SGN-WIZ-040] The member's display name and username shall be kept as they stood, as "Liam (liam44)", as text that notifies nobody and still reads after the member leaves.
  - [SGN-WIZ-041] **A time for each signup track**, in turn, named as the time type has it. Not asked where the window has no signup tracks.
    - [SGN-WIZ-042] A time shall be typed as `M:SS.mmm`, `SS.mmm` or `H:MM:SS.mmm`: always a dot with exactly three digits after it, and seconds and minutes after a colon in two digits under sixty. Whitespace around it is ignored.
    - [SGN-WIZ-043] A time in any other form, such as `1:23:456` or `1:23.4`, shall be refused. It shall not be converted, padded or rounded.
    - [SGN-WIZ-044] Where an image is required, a time without one shall be refused.
      - [SGN-WIZ-045] The image shall be attached to the same message as the time, and the question shall say that one is needed.
  - [SGN-WIZ-046] **Notes**, typed, of at most 50 characters, or none, by the "No Notes" button or by typing "no notes".
- [SGN-WIZ-047] Each question shall be headed with its number, counting only the questions the driver is asked, so that the numbers run without a gap. The picks of preferred teams share one number, and so do the times of the tracks.
- [SGN-WIZ-048] The platform ID and the notes are free text. One holding a role mention, "@everyone" or "@here", in any case, shall be refused, saying why. An emoji or markup in them shall be kept, the answers being shown only as text.
- [SGN-WIZ-049] A message typed at a question answered by buttons or a menu alone — the platform, the availability, the driver type, the preferred teams and the preferred teammate — shall be refused, asking the driver to use them.
- [SGN-WIZ-050] Once the last question is answered, the signup shall be submitted for review and the driver moved to Pending Admin Approval.

### Answering
- [SGN-WIZ-051] A driver shall be able to type in their signup channel only while a question answered by typing stands. Typing shall be taken away while one answered by buttons or a menu alone stands — the platform, the availability, the driver type, the preferred teams and the preferred teammate — and whenever the wizard is unengaged.
- [SGN-WIZ-052] The wizard shall ignore a message by anyone but the driver.
- [SGN-WIZ-053] A typed answer shall be marked at once as seen, and judged and answered on its turn on the driver's lane. The next question, or the refusal, follows when that lane reaches it.
- [SGN-WIZ-054] An answer refused shall be told why, and shall leave its question standing, to be answered again, save where the driver's 24 hours have run out, as set out under Lapsing.
  - [SGN-WIZ-055] It shall not start the driver's 24 hours again.
  - [SGN-WIZ-056] A refusal quoting a wrong answer shall quote only so much of it as fits one message.
- [SGN-WIZ-057] An answer typed while an earlier one waits its turn shall be turned away at once and deleted, with a note, which stays, that the earlier one is still waiting and this one was not taken. Where Discord refuses the note or the deletion, it is not tried again, and no lane stops for it.
- [SGN-WIZ-058] A press of a button, or a pick from a menu, shall be acknowledged privately as under way, and the acknowledgement updated with what became of it.
- [SGN-WIZ-059] A button pressed, or a menu used, by anyone but the driver, or on a question already answered, shall be refused, saying why.
- [SGN-WIZ-066] A driver shall not change an answer once it is taken, save where a correction asks for it. To change one otherwise, they withdraw and sign up again.
- [SGN-WIZ-060] A question answered, by button or by typing, shall keep only its Cancel Signup button, its other buttons and its menu being taken down once the answer is taken.
- [SGN-WIZ-061] Where Discord refuses to take buttons down, on a question, a replaced review panel, a correction's choices or a signup that has ended, or to read the channel back to find them, the driver's lane shall not stop for it. The answer, the panel, the question asked again and the ending stand, one line in the log channel records the refusal, and a press of a button so left shall be refused. Any other fault still stops the lane.
- [SGN-WIZ-062] A step of a driver's answers that Discord refuses shall stop that driver's lane alone, until it is retried or, where it may be, discarded. No other driver's signup, and no change of the league's, waits on it.
- [SGN-WIZ-063] A change of the driver's status, and the sending of the signup for review, are the league's queue's. The driver sees only the mark on their message, or, where a button gave the last answer, that it was taken, until it has reached them.
- [SGN-WIZ-064] These steps, save the two below, shall not be discarded, since without them the signup would stay unsettled for good, and an unsettled signup stops the season's placements from being confirmed: posting the review panel, a correction's lapse and its choice, the signup's timers, the saving of a submitted signup, and the ending of a signup.
  - [SGN-WIZ-067] Setting the first 24 hours of a new signup may be discarded. The log channel shall then say that the signup will not lapse until the driver gives a valid answer or the bot restarts, and that "signup cancel" ends it, and the driver shall be told likewise that it will not lapse meanwhile.
  - [SGN-WIZ-068] Ending the signup of a driver who has left the server may be discarded. The log channel shall then say that the signup is still open, and that it is ended by rejecting it on its review panel, where it awaits review, or by deleting the driver's signup channel.

## Reviewing a signup
- [SGN-REV-001] Once a signup is submitted, its answers shall be kept as a signup of the season and of the window it came through, images excepted.
- [SGN-REV-002] A signup awaiting review never lapses, however long the review takes.
- [SGN-REV-003] Approve, Request Changes and Reject are a league manager's, whether or not the window is still open. A driver who is no league manager shall be refused them, though they can read the channel the buttons stand in.
  - [SGN-REV-004] Nobody shall approve, reject or ask for changes to their own signup, a league admin included.
- [SGN-REV-005] The first decision on a signup stands. Approve, Request Changes or Reject pressed on a signup no longer awaiting review — one decided, being corrected, or ended — shall be refused, saying that it has already been actioned.

### The review panel
- [SGN-REV-006] The bot shall post the review panel in the driver's signup channel, with the Approve, Request Changes and Reject buttons.
- [SGN-REV-007] It shall show the driver, their display name and username, nationality, platform, platform ID, availability by day and time, driver type, preferred teams in order, preferred teammate, the time for each signup track, and notes. It shall end by asking the driver to wait for an admin to validate the signup.
  - [SGN-REV-008] The display name, the username, the platform ID and the preferred teammate shall be given in code, so that each reads as it was written. "No Preference" is no name and stays plain.
  - [SGN-REV-009] "Not collected" shall stand for a reserve's preferred teams, and for a nationality the signup did not ask. "No Preference" for preferred teams is a full-time driver's who chose none.
- [SGN-REV-010] It shall notify the driver whose signup it is and nobody else, whatever the answers it quotes hold.
- [SGN-REV-011] It shall be posted whatever the league's configuration and the driver's answers. One too long for one message shall be posted in parts, with its buttons on the last.
- [SGN-REV-012] Where the driver withdraws while the panel still waits to be posted, it shall be dropped.
- [SGN-REV-013] A panel posted afresh, once a correction is submitted or its five minutes lapse, replaces the earlier one. The earlier panel's buttons, and any correction choices still showing, shall be taken down as the fresh one is posted.
- [SGN-REV-014] Only the panel last posted for a signup acts. A press on an earlier one, still standing only where Discord refused to take its buttons down, shall be refused and recorded, saying that the panel has been replaced by a newer one below and that nothing was changed. Where the signup is not awaiting review at that moment, the refusal is that of a signup already actioned.
  - [SGN-REV-015] The same holds for a reason typed, or an approval asked for, from a panel replaced before the change came up to run.
  - [SGN-REV-016] It holds too for a panel left in the channel of an earlier signup, once the driver has signed up again in another channel, even before the new signup's panel is posted.

### Approving
- [SGN-REV-017] Approving a signup shall move the driver to Unassigned.
- [SGN-REV-018] It shall grant the driver the league's driver role, as the core specification's "The league's roles" has it. Where the role cannot be granted — it is missing, the driver has left the server, or Discord refuses — the approval shall stand, and the league manager and the log channel shall be told.
- [SGN-REV-019] Approving a signup that holds a nationality shall make it the driver's, in place of the one they held. A signup holding none, the question not having been asked, shall leave the one the driver holds.
  - [SGN-REV-020] The signup keeps its own answer whatever the driver comes to hold. A correction amends that answer before the approval makes it the driver's.
  - [SGN-REV-021] A signup that is rejected, withdrawn, cancelled or lapsed, or deleted with its season, shall leave the driver's nationality as it stands.
- [SGN-REV-022] The driver's time sum shall be taken at that moment, as set out under Seeding.
- [SGN-REV-023] The driver shall be told in their signup channel that they are approved and now Unassigned, by whom, and that the channel will be deleted in 24 hours.

### Rejecting and requesting changes: the reason
- [SGN-REV-024] On Reject or Request Changes, the league manager shall be asked for a reason, and the next message they type in the channel shall be taken as it.
  - [SGN-REV-025] That message shall be deleted, and its text given to the driver. One with no text shall count as "No specific reason given."
  - [SGN-REV-050] A reason longer than 1,000 characters shall be refused, the league manager being told the limit. Nothing is then decided, and the button is to be pressed again.
  - [SGN-REV-026] A manager who presses either button again is asked again, the later press replacing the earlier.
  - [SGN-REV-027] Two managers may each be asked for a reason at once. The first to give one decides.
- [SGN-REV-028] The reason shall be given within five minutes. Otherwise the request lapses, the manager is told that nothing was rejected, or that no changes were requested, and that the signup still awaits review.
  - [SGN-REV-029] Where the signup has moved on by then, the manager and the log channel shall be told that instead.
- [SGN-REV-030] A reason that arrives after the signup has moved on shall be refused, naming the button pressed, and the driver shall keep their state.
- [SGN-REV-031] Rejecting a signup shall end it, as set out under Ending a signup.
  - [SGN-REV-032] The driver shall be told in their signup channel that they are rejected, by whom and why.

### Corrections
- [SGN-REV-033] Requesting changes shall move the driver to Awaiting Correction Parameter. The bot shall then offer, in the driver's signup channel, a button for each answer that may be corrected.
  - [SGN-REV-034] Only an answer the signup asked for shall be offered: the nationality only where the settings the signup started under asked it, the times only where the window has signup tracks, and the preferred teams only for a full-time driver.
  - [SGN-REV-035] The choice is a league manager's, and need not be that of the manager who asked for the changes. Nobody shall make it on their own signup.
  - [SGN-REV-036] One answer is chosen. Where several want correcting, each takes a request of its own, any number of times.
- [SGN-REV-037] Once an answer is chosen, the driver shall be moved to Pending Driver Correction and the wizard shall put that question alone, under the same rules as at first.
  - [SGN-REV-038] The choices' buttons shall be taken down before the driver is asked.
  - [SGN-REV-039] The driver shall be mentioned, and told which answer to give again and the manager's reason.
  - [SGN-REV-040] A question put again for a correction, and every later message of that correction, shall carry no number, its heading being the question's name alone.
  - [SGN-REV-041] A correction of the times asks for every signup track's again, and one of the preferred teams starts with none picked.
- [SGN-REV-042] A correction of the driver type which turns a reserve full-time shall go on to ask the preferred teams, as at first, before returning to review.
  - [SGN-REV-043] A full-time driver corrected to reserve keeps no preferred teams, and one corrected back is asked for them again. The same driver type given again asks nothing more and changes no teams.
- [SGN-REV-044] Once the driver has answered, they shall be moved back to Pending Admin Approval and a fresh review panel posted.
- [SGN-REV-045] A correction shall amend the signup it was asked of, and shall not make a new one.
- [SGN-REV-046] Where no answer is chosen within five minutes, the driver shall be moved back to Pending Admin Approval and a fresh review panel posted.
  - [SGN-REV-047] The five minutes run from when the choices appear. A choice pressed in time counts though it is carried out later.
  - [SGN-REV-048] The driver's signup channel shall be told, naming the driver, whether the five minutes ran out or the bot restarted, and mentioning the league manager who asked for the changes.
- [SGN-REV-049] A choice pressed after the request has ended — its five minutes lapsed, another answer chosen, or the signup ended — shall be refused, saying that the correction request has ended, and nothing changed. So shall one left from an earlier request, though a newer request's choices stand.

## Ending a signup
- [SGN-END-001] A signup under way ends without being approved when the driver withdraws, when it lapses, when a league manager rejects or cancels it, when the driver leaves the server, when its channel is deleted, or when the window or the season closes under it. The driver shall then be Not Signed Up.
  - [SGN-END-002] A driver so left without the former-driver flag is pending deletion, as the core specification's "Leaving the league" sets out, and is not deleted at once.
- [SGN-END-003] A signup shall be ended once, however many endings of it are asked for. An ending asked for while a different one of the same driver waits shall be judged when its turn comes: carried out where the signup is still under way, and otherwise refused, saying that it has ended, has moved on, or that the driver has none in progress. Only the same ending, asked for again while the first waits, shall be refused as a repeat.
- [SGN-END-004] No driver whose signup has ended, by approval included, shall ever be told that it lapsed.

### Withdrawing
- [SGN-END-005] A Cancel Signup button shall be at hand to the driver throughout, on every question and while the signup is reviewed or corrected. It ends the signup.
  - [SGN-END-006] It serves while a correction is being chosen as well.
  - [SGN-END-007] One press ends the signup, without a confirmation, and ends the whole of it, not the correction alone.
- [SGN-END-008] A press after the signup has ended, or been approved, shall be refused, saying so, and nothing posted or changed: a driver who is Unassigned or Assigned keeps their state, seat and roles.

### Lapsing
- [SGN-END-009] A driver in Pending Signup Completion or Pending Driver Correction who does not answer within 24 hours shall have their signup ended.
  - [SGN-END-010] The 24 hours run from when the bot shows the question, for every question, the preferred teams a correction goes on to included. A signup whose question could not be posted does not lapse while that question waits to be. Where the question is discarded instead, they run from the discard.
  - [SGN-END-011] An answer typed before they ran out counts, though it is saved after. Where such an answer is refused once they have run out, the signup shall end then.
  - [SGN-END-012] A correction that lapses ends the whole signup, though it had once been complete.

### "signup cancel"
- [SGN-END-013] "signup cancel" shall end the signup under way of the driver it names, whichever of the four states they are in. A league manager may cancel their own.
  - [SGN-END-014] It opens a form with one optional reason. Submitting the form ends the signup at once. Closing it does nothing and records nothing.
    - [SGN-END-015] The reason may hold up to 1,000 characters.
  - [SGN-END-016] The driver's signup channel shall be told that the signup was cancelled by the manager, with the reason where one was given.
  - [SGN-END-017] The driver may press Sign Up again while signups are open.
- [SGN-END-018] It shall be refused, saying why, and nothing changed:
  - [SGN-END-019] for a driver with no signup under way;
  - [SGN-END-020] for a driver already approved, pointing to "driver reject" where they are Unassigned;
  - [SGN-END-021] while the module is off; and
  - [SGN-END-022] while a manager who pressed Reject or Request Changes on the signup is still to give the reason, until it is given or lapses.
    - [SGN-END-023] That is judged when the command is run and when its form is submitted, never when the cancellation comes to run.
    - [SGN-END-050] A Reject pressed after the cancellation is asked for lets it go ahead, and the reason typed then is refused, the signup having moved on.
- [SGN-END-024] A cancellation that finds the signup approved, or the module off, by the time it runs shall be refused and recorded. The manager shall be told why, and the driver's channel told nothing.
- [SGN-END-025] Where the driver's signup channel is gone, the signup ends and nothing is posted.

### Leaving the server
- [SGN-END-026] A driver who leaves the server while their signup is under way shall have it ended and their channel deleted, with no notice and no hold, as soon as the queue reaches it. A stopped queue leaves the channel standing until it clears. Where Discord refuses that deletion, the league's queue stops until it is retried or discarded.
  - [SGN-END-027] That holds in all four states, Awaiting Correction Parameter included.
- [SGN-END-028] An Unassigned or Assigned driver who leaves keeps their state and their seats, and this module does nothing but record it.
- [SGN-END-029] Where a member leaves before their signup channel is made, their request shall be dropped.

### A signup channel deleted or gone
- [SGN-END-030] Where a driver's signup channel is deleted while their signup is under way, whether the bot sees it go or finds it gone, their signup shall end, nothing being posted.
  - [SGN-END-031] The bot shall find it gone when it restarts, or when a review panel is due there, on the signup being submitted or a correction's five minutes lapsing.
  - [SGN-END-032] A channel deleted after its signup has ended changes nothing.
  - [SGN-END-033] A driver who has meanwhile withdrawn, left or signed up again, or whose signup channel is another, shall be left alone.
  - [SGN-END-034] This ending shall not be discarded.
- [SGN-END-035] Where the league's server cannot be found, or Discord cannot confirm that the channel is gone, no signup shall be ended for it:
  - [SGN-END-036] a restart ends nothing;
  - [SGN-END-037] the notice of a correction's lapse stops the league's queue until it is retried or discarded; and
  - [SGN-END-038] the review panel stops the driver's own lane alone.

### The notice and the hold
- [SGN-END-039] However a signup ends, by approval included, the driver's signup channel shall be told, save where the driver has left the server or the channel is gone.
- [SGN-END-040] Once the notice is posted, the channel shall be held: the driver can still read it and can no longer type in it, and it shall be deleted 24 hours later.
  - [SGN-END-041] This is so after an approval and a withdrawal as after any other ending, and the notice shall say that the channel will be deleted in 24 hours.
- [SGN-END-042] Where Discord refuses the notice, the channel shall be neither locked nor set for deletion until the notice is retried or discarded.
  - [SGN-END-043] It stops the driver's own lane where a withdrawal, an approval, a rejection or a league manager's cancellation asked for it, and the league's queue where a close of the window, a lapse or a season's end did.
  - [SGN-END-044] A notice discarded leaves the channel locked and set for deletion without it, and shall be named in the log channel, and in the outcome too where a close of the window or a season's completion, cancellation or abort asked for it.
- [SGN-END-045] As the channel is locked, every button and menu the bot left in it shall be taken down: Cancel Signup, the review panel's and a correction's choices.
- [SGN-END-046] The deletion runs on the driver's own lane. Where Discord refuses it, that lane alone stops, the channel standing until it is retried or discarded.
- [SGN-END-047] A held channel shall follow the driver to a new account, as the core specification's "A driver's accounts" has it.

### Every state and event
- [SGN-END-048] What becomes of a driver, by the state they are in and what happens, shall be as follows. The rules above govern where more is to be said.

| What happens | Not Signed Up | Pending Signup Completion | Pending Admin Approval | Awaiting Correction Parameter | Pending Driver Correction | Unassigned or Assigned |
|---|---|---|---|---|---|---|
| Presses Sign Up | Signup starts | Refused | Refused | Refused | Refused | Refused |
| Presses Cancel Signup | Refused | Signup ends | Signup ends | Signup ends | Signup ends | Refused |
| Approve, Request Changes or Reject pressed | Refused | Refused | Carried out | Refused | Refused | Refused |
| A correction's choice pressed | Refused | Refused | Refused | Carried out | Refused | Refused |
| "signup cancel" | Refused | Signup ends | Signup ends | Signup ends | Signup ends | Refused |
| 24 hours without an answer | Nothing | Signup ends | Nothing | Nothing | Signup ends | Nothing |
| Five minutes without a choice | Nothing | Nothing | Nothing | Back to Pending Admin Approval | Nothing | Nothing |
| Leaves the server | Nothing | Signup ends | Signup ends | Signup ends | Signup ends | Recorded only |
| Their signup channel is deleted | Nothing | Signup ends | Signup ends | Signup ends | Signup ends | Nothing |
| The window closes | Nothing | Signup ends | Nothing | Nothing | Nothing | Nothing |
| Every division is done | Nothing | Signup ends | Signup ends | Signup ends | Signup ends | Not Signed Up, unless holding a confirmed placement |
| The season ends | Nothing, before the driver pass | Signup ends | Signup ends | Signup ends | Signup ends | Not Signed Up, by core's driver pass |
| The bot restarts | Nothing | Carries on | Carries on | Back to Pending Admin Approval | Carries on | Nothing |

- [SGN-END-049] At a season's end, the driver pass may then delete a driver who is Not Signed Up, whether returned to it by that end or in it already, as the core specification's "The driver pass" has it.

## Unsettled signups

### The list
- [SGN-UNS-001] "signup unassigned list" shall list the unsettled signups of the current season: every Unassigned driver, in seeding order, then every driver whose signup awaits review or correction, who holds no seed.
  - [SGN-UNS-030] A driver whose signup awaits review or correction shall be listed with that signup's answers, here and in the export, whatever earlier signup of theirs was approved.
  - [SGN-UNS-002] It shall answer as text, seen only by the member who ran it.
  - [SGN-UNS-003] For each driver it shall give:
    - [SGN-UNS-004] the seed;
      - [SGN-UNS-005] in its place, "Awaiting approval" for a driver whose signup awaits review or the choice of a correction, and "Correcting" for one correcting theirs;
    - [SGN-UNS-006] the display name, in code, and the Discord user ID;
    - [SGN-UNS-007] the platform;
    - [SGN-UNS-008] the availability, in full;
      - [SGN-UNS-009] by day and time in chronological order, each choice that is no longer configured being shown as an unknown slot;
    - [SGN-UNS-010] the driver type;
    - [SGN-UNS-011] the preferred teams of a full-time driver, in order;
    - [SGN-UNS-012] the preferred teammate, in code, or "N/A" for no preference;
    - [SGN-UNS-013] the time sum; and
    - [SGN-UNS-014] the notes.
  - [SGN-UNS-015] What a driver has none of shall be shown as a dash, and a line of notes left out.
  - [SGN-UNS-016] A list too long for one message shall be divided between drivers, never within one.
- [SGN-UNS-017] Where no signup is unsettled, the list and the export shall each say so, and no file shall be sent.

### Seeding
- [SGN-UNS-018] Unassigned drivers shall be seeded by the sum of their signup times, the lowest first: 3:40.055 is seed 1, 3:40.097 seed 2, and 3:41.423 seed 3.
  - [SGN-UNS-019] A driver with no recorded time shall be seeded last.
  - [SGN-UNS-020] Ties shall be broken by the order in which the signups were submitted, meaning when each first reached Pending Admin Approval, which neither approval nor a correction shall move.
- [SGN-UNS-021] The sum shall be taken when the signup is approved, and not again thereafter.
  - [SGN-UNS-022] A signup not yet approved shows none.

### The export
- [SGN-UNS-023] "signup unassigned export" shall give the same drivers, in the same order, as a CSV file.
  - [SGN-UNS-024] Its columns shall be the seed, the display name, the Discord user ID, the driver type, the time sum, one for each time slot configured, three for the preferred teams, the platform and the platform ID.
  - [SGN-UNS-025] Each time slot's column shall mark the drivers who chose it.
    - [SGN-UNS-026] It is headed by the slot's day and time, and marked with an "X".
  - [SGN-UNS-027] The names in it are plain text, a file showing no formatting.
  - [SGN-UNS-028] What a driver has none of shall be left empty, the seed of a driver not yet approved included.
  - [SGN-UNS-029] It shall be seen only by the member who ran it.
  - [SGN-UNS-031] The reply shall say how many signups are in it, and how many of their drivers are Unassigned and how many are in review, a signup being corrected counting as in review.

## The signups kept
- [SGN-DAT-001] A signup shall belong to its season, and to the window it came through, and shall be kept permanently as part of that season's history. A later signup shall not overwrite it.
- [SGN-DAT-002] Every signup that reached Pending Admin Approval shall be kept, whatever became of it: approved, rejected when reviewed or afterwards, withdrawn, or cancelled. One abandoned, or lapsed, before it was submitted shall not be.
- [SGN-DAT-003] A driver who signs up more than once in a season shall keep every signup, one record to each.
- [SGN-DAT-004] The signups of a driver deleted by the driver pass shall stay with the season, under the driver's Discord account.
- [SGN-DAT-005] The season's signup configuration shall be kept with the season, so that a signup kept remains readable: its time type and whether an image was required as they stood when the configuration was confirmed, and its time slots as they stood when signups first opened.
  - [SGN-DAT-006] It is kept only where the module was on when the configuration was confirmed.
  - [SGN-DAT-007] Whether the season asked a nationality is kept by the image module, whether or not this module is on.
- [SGN-DAT-017] Each window's signup tracks and close time shall be kept with the window, so that a signup kept remains readable.
- [SGN-DAT-008] The signups of a season aborted, or cancelled before it was raced, shall be deleted with it.
- [SGN-DAT-009] A signup shall keep the Discord account it was made from, and belongs to the driver whichever of their accounts that is.
  - [SGN-DAT-010] The username and display name recorded with it shall stay as they were when the driver's current account changes.

### Which signup stands for a driver
- [SGN-DAT-011] Where a driver holds more than one signup to a season, under one account or several, their signup to it is the most recent approved one, or the most recent of all where none was approved. The list of unsettled signups and its export are the exception, as set out under The list.
- [SGN-DAT-012] A signup is approved when a league manager approves it, and ceases to be when the approved driver is turned down.
  - [SGN-DAT-013] That is, by "driver reject" or by a season winding down. A driver who is sacked keeps an approved signup.
- [SGN-DAT-014] Wherever the bot names a driver from their signup, it shall read their signup to the season concerned, in the graphics of a season and in the notice that a driver has left the server alike.
  - [SGN-DAT-015] Where they have none to that season, it shall read their latest of any season.
- [SGN-DAT-016] A driver's nationality is never read from a signup, but from the driver.

## What is recorded
- [SGN-LOG-001] What a command, a button, a form or a confirmation records in the log channel is as the core specification's "The record of what changed" sets out. The rules below are the signup module's own.
- [SGN-LOG-002] Every refusal of "signup channel" shall be recorded.
- [SGN-LOG-003] Every answer given by a wizard's button or menu — the platform, the availability, the driver type, each preferred team, the preferred teammate, and "No Preference" to either — shall be recorded with the answer, one line to each press or pick. A press that submits the signup or a correction records only that.
- [SGN-LOG-004] A typed answer shall be recorded only where it is refused, the line saying that the signup was submitted being the record of what was typed.
- [SGN-LOG-005] A refused press of a wizard's button, use of its menu or pick of a teammate, and a refused press of a review button or of a correction's choice, shall be recorded.
- [SGN-LOG-006] Pressing Reject or Request Changes shall be recorded, and so shall the lapse of the reason asked for, and the refusal of one that is too long.
- [SGN-LOG-007] The choice of the answer to be corrected shall be recorded, naming the league manager, the driver and the answer.
- [SGN-LOG-008] The lapse of that choice shall be recorded, naming the league manager who asked for the changes and the driver, and saying which of these followed:
  - [SGN-LOG-009] the driver is back awaiting review, with a fresh review panel in their channel;
  - [SGN-LOG-010] their channel was gone and their signup ended; or
  - [SGN-LOG-011] they were no longer awaiting review when the panel came to be posted, and none was posted.
- [SGN-LOG-012] A signup ended by its 24 hours shall be recorded, naming the driver and saying that they may press Sign Up again while signups are open, whether the time ran out as the bot ran or a restart found it passed.
- [SGN-LOG-013] A withdrawal shall be recorded.
- [SGN-LOG-014] A signup ended because its channel was gone shall be recorded, naming the driver and the channel, saying that they may press Sign Up again while signups are open, and whether the channel was gone when the review panel was due, was deleted, or was found deleted when the bot restarted.
- [SGN-LOG-015] A driver who leaves the server while their signup is under way, or while Unassigned or Assigned, shall be recorded, by name and account and with the state they were in, given by the name the core specification gives it.
- [SGN-LOG-016] The line of a rejection, of a request for changes and of a cancellation shall give the reason.
- [SGN-LOG-030] The line of an approval shall give the nationality it changed.
- [SGN-LOG-017] A close of the window that no member ran — at its close time, at a restart that finds it passed, at a season's end, or when every division is done — shall be recorded in one line, naming no member, with the number of drivers returned. Nothing shall be written where there was no window to close.
  - [SGN-LOG-028] A close at its close time or at a restart shall name in that line each step that was not done, and where the window itself was not closed shall say that the close is incomplete.
  - [SGN-LOG-029] At a season's end, or when every division is done, what was not done shall be named in the record of that end.
  - [SGN-LOG-018] The line of the module's switching off shall likewise give the drivers returned.
- [SGN-LOG-019] Buttons that Discord refuses to take down shall be recorded in one line, naming the driver's channel, saying that they could not all be removed and that a press of one is refused. A message found already gone is recorded in a line of its own.

### Audit entries
- [SGN-LOG-020] Every decision a person makes on a signup shall be recorded as an audit entry beside its log line, naming who made it, the driver, and the state the driver left and the state they reached:
  - [SGN-LOG-021] the start of a signup, by a member or by a league admin for a driver created by test mode;
  - [SGN-LOG-022] Approve, Reject and Request Changes;
  - [SGN-LOG-023] a league manager's choice of the answer to be corrected;
  - [SGN-LOG-024] the driver's own withdrawal; and
  - [SGN-LOG-025] a league manager's cancellation.
- [SGN-LOG-026] An approval's audit entry shall record the nationality the driver held and the one they now hold, where it changed.
- [SGN-LOG-027] An ending the bot makes itself — the 24 hours lapsing, a signup channel gone, a driver leaving the server — is no person's decision and writes none.

## When the bot restarts
- [SGN-RST-001] A signup under way, save one in Awaiting Correction Parameter, shall carry on after the bot stops and starts again: the wizard stands at the question it stood at, and the buttons already posted still work. The driver is told nothing of it.
- [SGN-RST-002] An answer typed while the bot was stopped is not read, then or later, and does not count as given. The driver's 24 hours run on meanwhile.
- [SGN-RST-003] A signup whose 24 hours ran out while the bot was stopped shall be ended when it starts.
- [SGN-RST-004] Every driver in Awaiting Correction Parameter shall be returned to Pending Admin Approval, whatever remains of the five minutes, as set out under Corrections.
  - [SGN-RST-005] A choice pressed in time, and still waiting on the queue as the bot stopped, shall count all the same.
- [SGN-RST-006] A signup whose channel was deleted while the bot was stopped shall be ended, as set out under A signup channel deleted or gone.
- [SGN-RST-007] A reason a league manager had still to type is no longer waited for, and nothing is recorded of it. The manager presses the button again.
- [SGN-RST-008] A "signup close" confirmation left open shall be recorded as lapsed.
- [SGN-RST-009] A held channel whose 24 hours passed shall be deleted, whether the module is on or off, nothing being posted.
- [SGN-RST-010] A close time still to come shall be set again. One already passed shall close the window at once, whether it passed while the bot was stopped or its own close was discarded before.
- [SGN-RST-011] A close in hand when the bot stopped shall be finished, as the core specification's "When the bot stops" has it.

## Test mode
- [SGN-TST-001] A driver created by test mode signs up as any driver does, through a window opened as any other.
- [SGN-TST-025] "signup start", a league admin's command that exists only while test mode is on, shall do for a driver created by test mode what the Sign Up button does for a member, naming the driver by mention.
  - [SGN-TST-002] It shall be refused for a real driver, while test mode is off, while signups are closed, and for a driver whose signup is under way or approved, the first and the last two naming the driver.
- [SGN-TST-003] The signup channel of a driver created by test mode shall be named from its test name, and be visible only to holders of the manager role and of the league admin role.
- [SGN-TST-004] Wherever a signup names such a driver — its channel, its welcome, the review panel, a correction's prompts, its notices, the log channel, the queue's lines and the replies to whoever acted — it shall use the test name, never a mention.
  - [SGN-TST-005] Its test name stands for both its Discord username and its display name.
- [SGN-TST-026] Wherever what a league admin does for such a driver in its signup is told or recorded, in the driver's signup channel included, that league admin shall be named as the one who acted.
- [SGN-TST-006] While test mode is on, any league admin may type its answers, press its buttons and use its menus, each answer being the driver's own.
  - [SGN-TST-007] Its preferred teammate is typed, the driver being no member of the server, with the same "No Preference" button, and is held to the rule on free text.
  - [SGN-TST-008] Its availability is picked from the same menu as any driver's.
- [SGN-TST-009] Its review panel shall notify nobody.
- [SGN-TST-010] It shall be granted no role on approval, and the approval shall carry no note of it.
- [SGN-TST-011] It holds a nationality as any driver does: the one its approved signup gave, or, with this module off, the one a league manager set with "driver nationality".
  - [SGN-TST-012] "test-mode roster add" and the import command take none. "test-mode roster sign-up-bulk" takes it from its list, and shall refuse one while the image module's nationality switch is off.
  - [SGN-TST-013] "test-mode roster list" shall show the nationality each driver holds, and mark one holding none.
- [SGN-TST-014] "test-mode roster sign-up-bulk", a league admin's command, shall sign up and approve drivers created by test mode together, as the core specification's "Fake drivers and rosters" sets out. It is the one place a signup is made without its wizard being answered.
  - [SGN-TST-015] It shall be refused unless the module is on and configured, signups are open and a time slot is configured.
  - [SGN-TST-016] Each driver's signup shall be recorded as submitted to the season and the open window, and the driver moved through Pending Signup Completion and Pending Admin Approval to Unassigned. The driver is thereafter read as any approved driver is, and placed by "driver assign".
  - [SGN-TST-017] Its answers shall be:
    - [SGN-TST-018] the nationality of the list, which becomes the driver's; a blank leaves the one the driver held;
    - [SGN-TST-019] the platform Steam, with the test name as the platform ID, the username and the display name;
    - [SGN-TST-020] every time slot;
    - [SGN-TST-021] the driver type Full-Time Driver; and
    - [SGN-TST-022] no preferred teams, teammate, times or notes.
  - [SGN-TST-023] It shall make no signup channel, wizard, review panel, role, post or timer.
  - [SGN-TST-024] The start and the approval of each signup shall be recorded as audit entries naming the league admin, as though they had pressed the buttons.
