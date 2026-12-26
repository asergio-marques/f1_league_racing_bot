# Signup module
- [SGN-MOD-001] The signup module governs how a person becomes a driver of a league: the channel they sign up in, the questions the wizard asks, and the approval that admits them.
- [SGN-MOD-002] What a driver *is* — the driver profile, its states, the former-driver rule, a driver's accounts, and placement into a division and team — is specified in [the core specification](core_specification.md), a driver existing whether or not this module is enabled.
- [SGN-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them. A league admin may do whatever a league manager may.

## Switching the module on and off
- [SGN-MOD-004] The module shall be switched on by "module enable signup" and switched off by "module disable signup", each a league admin's command, taking the name of the module and nothing else.
- [SGN-MOD-005] Switching on a module already on, and switching off one already off, shall be refused.
- [SGN-MOD-006] The module shall be switched on, switched off and configured only while the server holds no active season, or while its active season is in Configuration. Confirming the season's configuration fixes all of it until that season ends.
  - [SGN-MOD-007] A setting asked for after that shall be refused, naming the season and saying when the setting is available again.
  - [SGN-MOD-008] The one exception is a signup channel no longer on the server, which may be replaced at any time, as set out under The signup channel.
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
- [SGN-MOD-032] While the module is on, the confirmation of a season's placements shall be refused where the signup channel is unset, no longer on the server, or lacks what the bot needs there. The placements review shall name the fault and withhold its Approve button, and the approval shall judge it again when it comes up to run.
  - [SGN-MOD-033] Once the configuration is confirmed, a channel lacking what the bot needs is put right by giving the bot those permissions, since the command setting the channel is then refused unless the channel is gone from the server.
- [SGN-MOD-034] While the module is on, the configuration review and the placements review shall each show the signup channel, the time type, whether a time image is required, whether a nationality is asked, and every time slot.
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
  - [SGN-SET-008] Holders of the base role shall be able to press the buttons there, and shall not be able to send messages.
  - [SGN-SET-009] Holders of the manager role and of the league admin role shall be able to send messages there.
- [SGN-SET-010] Setting the signup channel shall set those permissions upon it.
  - [SGN-SET-011] They replace every permission set on the channel before, those set by hand included.
  - [SGN-SET-012] The bot's Mention @everyone, @here and All Roles there shall be kept where the bot held it, and never given where it did not.
- [SGN-SET-013] Setting the league's base role shall set the permissions again, taking away those of the role it replaces, whether the module is on or off. While the module is off, a kept channel that another setting has since taken shall be left alone.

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
  - [SGN-SET-026] Where Discord refuses a permission on the new channel, that channel stays the signup channel, the old one is cleared all the same, and the command shall say which permissions could not be set, for the league to put right by hand.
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
- [SGN-WIN-001] "signup open" shall open the signup window, taking any number of signup tracks, none included, and optionally a close time. It is available only while the active season is in Waiting or in Ongoing.
  - [SGN-WIN-002] The tracks given are the ones each driver is asked a time for, and shall be kept with the window.
  - [SGN-WIN-003] Tracks are given by their numbers in the league's list of tracks, separated by spaces or commas. An unknown one shall refuse the whole command, naming every unknown number and the range that is valid.
  - [SGN-WIN-004] Where no track is given, no time shall be asked for, and drivers shall have no time sum to be seeded on.
- [SGN-WIN-005] Opening the window shall move the season from Waiting to Signups, or from Ongoing to Ongoing, signups open.
- [SGN-WIN-006] Signups shall not be opened while the signup channel, the base role or the driver role is unset, while either role is no longer on the server, or while the driver role is one the bot cannot grant, as the core specification sets out. Every such fault shall be named at once, with the command that puts it right.
- [SGN-WIN-007] Nor, those being in order, shall they be opened:
  - [SGN-WIN-008] while signups are already open;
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
  - [SGN-WIN-040] It is not cleared by passing. Where the bot's own close at that time was discarded, it stays, counting as none, until the window is closed, or the time is replaced or cancelled.
  - [SGN-WIN-041] Where "signup close-time add" replaces a time already passed, the audit entry shall record the passed time as the value replaced.
- [SGN-WIN-042] Where a close time is saved but the automatic close could not be armed, the reply shall say so, and that the bot arms it when it next starts.

### Closing the window
- [SGN-WIN-043] The window shall be closed by "signup close", which takes no parameters; at its close time; at the end of the season; when every division of the season is done; or by switching the module off.
- [SGN-WIN-044] Closing the window by command or at its close time shall move the season from Signups to Placements. From Ongoing, signups open, it shall move it to Ongoing, placements where any signup is unsettled, and to Ongoing where none is.
- [SGN-WIN-045] Closing the window shall return to Not Signed Up only the drivers in Pending Signup Completion.
  - [SGN-WIN-046] Drivers in Pending Admin Approval, Awaiting Correction Parameter and Pending Driver Correction shall keep their place, and may still be approved, rejected or corrected after the window has closed. A league manager may ask for changes after it has closed.
  - [SGN-WIN-047] A driver's last answer still waiting its turn when the close runs is overtaken by it, and the driver is returned as the others are.
  - [SGN-WIN-048] Where the season ends, the driver pass of the core specification returns the others too.
- [SGN-WIN-049] Each driver returned shall be told once, in their signup channel, that signups have closed, and the channel shall then be held, as set out under The notice and the hold, even where the bot was stopped part-way. A driver who has begun a new signup since shall be left alone.
- [SGN-WIN-050] The Sign Up button shall be taken down, from the channel it was posted in even where the signup channel has since been replaced, and a "signups are closed" message shall be posted in the signup channel as it stands when the post is made.
  - [SGN-WIN-051] That message shall notify nobody.
  - [SGN-WIN-052] A Sign Up button that could not be taken down shall start nothing: a press shall be refused, signups being closed, unless the module is on and signups are open.

#### "signup close"
- [SGN-WIN-053] "signup close" shall be refused:
  - [SGN-WIN-054] where signups are not open;
  - [SGN-WIN-055] while a close time is set and still to come, the refusal giving the time and naming "signup close-time cancel"; and
  - [SGN-WIN-056] while the season's completion, cancellation, abort or wind-down to Pending completion is in hand on the queue, waiting, running or stopped. The refusal shall say that the season's end is in hand and closes signups itself, name its job, and say to press Retry or Discard on its notice if it has stopped.
- [SGN-WIN-057] Where no signup is under way, the window shall be closed at once.
- [SGN-WIN-058] Where any is, the league manager shall first be asked to confirm, in a private panel that lists the drivers whose signups are under way, each with a link to their signup channel.
  - [SGN-WIN-059] The drivers the close returns to Not Signed Up shall be listed apart from those it does not, and the panel shall say plainly that the latter keep their place and may still be approved, rejected or corrected.
  - [SGN-WIN-060] Each of the two lists shall name at most ten drivers, and give the number of the rest.
  - [SGN-WIN-061] Where every signup under way is one the close leaves alone, the confirmation shall still be asked for, and shall say that nobody will lose their signup.
- [SGN-WIN-062] The panel shall close in place once answered, with no buttons, and say there what became of it:
  - [SGN-WIN-063] on "🔒 Close signups", "✅ Confirmed. The outcome follows.";
  - [SGN-WIN-064] on "Keep it", "↩️ Kept. Nothing was done from this confirmation.";
  - [SGN-WIN-065] after five minutes, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/signup close` again if it is still needed."
  - [SGN-WIN-066] "Keep it" and a lapse shall each be recorded, saying that nothing was done from the confirmation and that the command is to be run again if it is still needed, and claiming nothing of whether signups are open.
- [SGN-WIN-067] Only the league manager who ran the command may answer the panel. A press by anyone else shall be refused as not theirs, recorded, and leave the panel as it stands. A second press, arriving before the first has closed the panel, shall be refused and recorded.
- [SGN-WIN-068] A confirmation answered after the window has changed shall be refused, and nothing closed:
  - [SGN-WIN-069] where signups are no longer open, a second confirmation answered after the first has closed them included;
  - [SGN-WIN-070] where signups were closed and opened again since it was asked;
  - [SGN-WIN-071] where a close time still to come has been set since, in the words of the command's own refusal; and
  - [SGN-WIN-072] where the season's end has come to be in hand, both when it is pressed and when the close comes to run.
- [SGN-WIN-073] Once the window is closed, the reply shall state how many drivers were returned to Not Signed Up.

#### Carrying out a close
- [SGN-WIN-074] Every close is a change of the change queue. The window is recorded closed, and the season moved on, only as the "signups are closed" message is posted, so that a post Discord refuses stops the queue with signups still open.
- [SGN-WIN-075] A step of a close that fails shall stop the queue until it is retried or discarded. One discarded shall be named in the reply, where a member asked for the close, and in the log channel:
  - [SGN-WIN-076] drivers who could not be returned to Not Signed Up. Every one of them keeps their signup as it stands, with their state, their signup channel and its timers, and is neither told nor their channel locked;
  - [SGN-WIN-077] a driver who could not be told that signups had closed. Until the notice is retried or discarded, nothing of their channel is locked or set for deletion; once it is discarded, the channel is locked and set for deletion all the same;
  - [SGN-WIN-078] a channel that could not be locked, saying that the driver can still type in it until it deletes itself a day on, and that it may be deleted by hand sooner;
  - [SGN-WIN-079] a channel that could not be set for deletion, to be deleted by hand;
  - [SGN-WIN-080] the Sign Up button, where it could not be removed; and
  - [SGN-WIN-081] the window itself, where it was not closed. The reply shall say that signups were not closed and that the command is to be run again, which closes them at once even where the close discarded was the automatic one, its close time having passed.
- [SGN-WIN-082] A driver whom the close finds already moved on shall be left alone: neither counted, nor told, nor their channel held. That is no failure.
- [SGN-WIN-083] A season whose end, or whose wind-down to Pending completion, is in hand on the queue closes the window itself, and no other close shall move it on. The bot's own close shall then be dropped as no longer due; where it has begun but not yet returned its drivers, it shall return none, close nothing and write no line.
  - [SGN-WIN-084] A wind-down counts only while the season is raced with every division finished or cancelled. One the bot asks for in case a division was the last, and drops when it was not, holds no close back.
- [SGN-WIN-085] In a close made by a season's end:
  - [SGN-WIN-086] a driver whose closing notice is discarded shall be named as returned but not told;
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
  - [SGN-WIZ-006] a driver whose signup is under way, or already approved;
  - [SGN-WIZ-007] a past account of a driver of the league, naming the driver's current account: a signup is made from the account the driver uses now;
    - [SGN-WIZ-008] A league manager may make a past account current again with "driver reassign", which is refused while signups are open, as the core specification's "A driver's accounts" has it. The driver therefore signs up from their current account, and is moved to the other once the window has closed.
  - [SGN-WIZ-009] any driver, while signups are closed, or while a close of the window waits on the queue, saying that signups are closing;
  - [SGN-WIZ-010] any driver, where the bot may not create a channel, or the category the channel would stand in has no room for another; and
  - [SGN-WIZ-011] a real member, while test mode is on, saying that signups are closed while the server is in test mode.
- [SGN-WIZ-012] The driver's Discord username and their display name on the server shall be recorded as the signup starts.
- [SGN-WIZ-013] A signup shall be made throughout, its corrections included, under the settings that stood when its channel was made: whether a nationality is asked, the time type, whether an image is required, the time slots, the signup tracks and the teams offered.

#### The driver's signup channel
- [SGN-WIZ-014] The bot shall open a private channel for the signup, named "username-signup", visible only to the driver, to holders of the manager role and to holders of the league admin role.
  - [SGN-WIZ-015] The username is written in lower case, with a hyphen in place of any character but a letter, a digit, an underscore or a hyphen.
  - [SGN-WIZ-016] The channel shall stand in the same category as the league's signup channel, or in none where that has none.
- [SGN-WIZ-017] Holders of the manager role and of the league admin role may write in every driver's signup channel at any time.
- [SGN-WIZ-018] A channel left by an earlier signup of the driver shall be deleted first, before the new one is made.
- [SGN-WIZ-019] The channel is made when the league's queue reaches it. Where Discord refuses it all the same, the queue stops until it is retried or discarded.
  - [SGN-WIZ-020] Where it is discarded, the driver stays Not Signed Up and shall be told to press Sign Up again.
- [SGN-WIZ-021] Once the channel stands, the reply to the button shall link it.
- [SGN-WIZ-022] The first message in the channel shall welcome the driver, mentioning them, and put the first question.

### The questions
- [SGN-WIZ-023] The wizard shall put these questions one at a time and in this order, each only once the one before it has been answered:
  - [SGN-WIZ-024] **Nationality**, only where the image module's nationality switch is on. A nationality adjective ("British"), a country's name ("United Kingdom") or "other" is accepted, in any case. A two-letter country code is not. Every member state of the United Nations is known, and Palestine and Taiwan beside them.
    - [SGN-WIZ-025] It is kept as one nationality adjective, whichever form was typed.
  - [SGN-WIZ-026] **Platform**, one of Steam, EA, Xbox and PlayStation, by button.
  - [SGN-WIZ-027] **Platform ID**, typed.
    - [SGN-WIZ-028] An empty one shall be refused.
  - [SGN-WIZ-029] **Availability**, one or more time slots, picked from a menu that lists each by its day and time, in chronological order and without its number.
  - [SGN-WIZ-030] **Driver type**, Full-Time Driver or Reserve Driver, by button. It is asked whether or not the league runs with reserves, as the core specification has it.
  - [SGN-WIZ-031] **Preferred teams**, up to three of the league's teams, ranked. Asked of a full-time driver only, never of a reserve.
    - [SGN-WIZ-032] They are picked one at a time, by button, in order of preference, a team already picked not being offered again.
    - [SGN-WIZ-033] Each team is offered and recorded by its full name, in the order the core specification lists them, the Reserve team not among them. A team's shorthand, typed, shall be understood, and the full name recorded.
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
  - [SGN-WIZ-046] **Notes**, typed, of at most 50 characters, or none, by the "No Notes" button.
- [SGN-WIZ-047] Each question shall be headed with its number, counting only the questions the driver is asked, so that the numbers run without a gap. The picks of preferred teams share one number, and so do the times of the tracks.
- [SGN-WIZ-048] The platform ID and the notes are free text. One holding a role mention, "@everyone" or "@here", in any case, shall be refused, saying why. An emoji or markup in them shall be kept, the answers being shown only as text.
- [SGN-WIZ-049] A message typed at the availability or the preferred teammate question shall be refused, asking for a pick.
- [SGN-WIZ-050] Once the last question is answered, the signup shall be submitted for review and the driver moved to Pending Admin Approval.

### Answering
- [SGN-WIZ-051] A driver shall be able to type in their signup channel only while a question answered by typing stands. Typing shall be taken away while one answered by buttons or a menu alone stands — the platform, the availability, the driver type, the preferred teams and the preferred teammate — and whenever the wizard is unengaged.
- [SGN-WIZ-052] The wizard shall ignore a message by anyone but the driver.
- [SGN-WIZ-053] A typed answer shall be marked at once as seen, and judged and answered on its turn on the driver's lane. The next question, or the refusal, follows when that lane reaches it.
- [SGN-WIZ-054] An answer refused shall leave its question standing, to be answered again.
  - [SGN-WIZ-055] It shall not start the driver's 24 hours again.
  - [SGN-WIZ-056] A refusal quoting a wrong answer shall quote only so much of it as fits one message.
- [SGN-WIZ-057] An answer typed while an earlier one waits its turn shall be turned away at once and deleted, with a note, which stays, that the earlier one is still waiting and this one was not taken. It shall not be tried again.
- [SGN-WIZ-058] A press of a button, or a pick from a menu, shall be acknowledged privately as under way, and the acknowledgement updated with what became of it.
- [SGN-WIZ-059] A button pressed, or a menu used, by anyone but the driver, or on a question already answered, shall be refused, saying why.
- [SGN-WIZ-060] A question answered, by button or by typing, shall keep only its Cancel Signup button, its other buttons and its menu being taken down once the answer is taken.
- [SGN-WIZ-061] Where Discord refuses to take buttons down, on a question, a replaced review panel, a correction's choices or a signup that has ended, or to read the channel back to find them, the driver's lane shall not stop for it. The answer, the panel, the question asked again and the ending stand, one line in the log channel records the refusal, and a press of a button so left shall be refused. Any other fault still stops the lane.
- [SGN-WIZ-062] A step of a driver's answers that Discord refuses shall stop that driver's lane alone, until it is retried or discarded. No other driver's signup, and no change of the league's, waits on it.
- [SGN-WIZ-063] A change of the driver's status, and the sending of the signup for review, are the league's queue's. The driver sees only the mark on their message until it has reached them.
- [SGN-WIZ-064] These steps shall not be discarded, since without them the signup would stay unsettled for good, and an unsettled signup stops the season's placements from being confirmed: posting the review panel, a correction's lapse and its choice, the signup's timers, the saving of a submitted signup, and the ending of a signup.

## Reviewing a signup
- [SGN-REV-001] Once a signup is submitted, its answers shall be kept as a signup of the season and of the window it came through, images excepted.
- [SGN-REV-002] A signup awaiting review never lapses, however long the review takes.
- [SGN-REV-003] Approve, Request Changes and Reject are a league manager's, whether or not the window is still open. A driver who is no league manager shall be refused them, though they can read the channel the buttons stand in.
  - [SGN-REV-004] A league manager may review signups, but shall not approve their own.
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
- [SGN-REV-014] Only the panel last posted for a signup acts. A press on an earlier one, still standing only where Discord refused to take its buttons down, shall be refused and recorded, saying that the panel has been replaced by a newer one below and that nothing was changed.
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
  - [SGN-REV-035] The choice is a league manager's, and need not be that of the manager who asked for the changes.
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
- [SGN-END-001] A signup under way ends when the driver withdraws, when it lapses, when a league manager rejects or cancels it, when the driver leaves the server, when its channel is deleted, or when the window or the season closes under it. The driver shall then be Not Signed Up.
  - [SGN-END-002] A driver so left without the former-driver flag is pending deletion, as the core specification's "Leaving the league" sets out, and is not deleted at once.
- [SGN-END-003] A signup shall be ended once, however many endings of it are asked for. An ending asked for while a different one of the same driver waits shall be judged when its turn comes: carried out where the signup is still under way, and otherwise refused, saying that it has ended, has moved on, or that the driver has none in progress. Only the same ending, asked for again while the first waits, shall be refused as a repeat.
- [SGN-END-004] A signup shall be marked as ended in the same save as the change of the driver's state, whatever ended it, approval included, so that no driver whose signup has ended is ever told that it lapsed.

### Withdrawing
- [SGN-END-005] A Cancel Signup button shall be at hand to the driver throughout, on every question and while the signup is reviewed or corrected. It ends the signup.
  - [SGN-END-006] It serves while a correction is being chosen as well.
  - [SGN-END-007] One press ends the signup, without a confirmation, and ends the whole of it, not the correction alone.
- [SGN-END-008] A press after the signup has ended, or been approved, shall be refused, saying so, and nothing posted or changed: a driver who is Unassigned or Assigned keeps their state, seat and roles.

### Lapsing
- [SGN-END-009] A driver in Pending Signup Completion or Pending Driver Correction who does not answer within 24 hours shall have their signup ended.
  - [SGN-END-010] The 24 hours run from when the bot shows the question, for every question, the preferred teams a correction goes on to included.
  - [SGN-END-011] An answer typed before they ran out counts, though it is saved after.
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
    - [SGN-END-023] That is judged when the command is run and when its form is submitted, never when the cancellation comes to run. A Reject pressed after the cancellation is asked for lets it go ahead, and the reason typed then is refused, the signup having moved on.
- [SGN-END-024] A cancellation that finds the signup approved, or the module off, by the time it runs shall be refused and recorded. The manager shall be told why, and the driver's channel told nothing.
- [SGN-END-025] Where the driver's signup channel is gone, the signup ends and nothing is posted.

### Leaving the server
- [SGN-END-026] A driver who leaves the server while their signup is under way shall have it ended and their channel deleted, with no notice and no hold, as soon as the queue reaches it. A stopped queue leaves the channel standing until it clears.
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
  - [SGN-END-037] the notice of a correction's lapse stops the league's queue until it is retried; and
  - [SGN-END-038] the review panel stops the driver's own lane alone.

### The notice and the hold
- [SGN-END-039] However a signup ends, by approval included, the driver's signup channel shall be told, save where the driver has left the server or the channel is gone.
- [SGN-END-040] Once the notice is posted, the channel shall be held: the driver can still read it and can no longer type in it, and it shall be deleted 24 hours later.
  - [SGN-END-041] This is so after an approval and a withdrawal as after any other ending, and the notice shall say that the channel will be deleted in 24 hours.
- [SGN-END-042] Where Discord refuses the notice, the channel shall be neither locked nor set for deletion until the notice is retried or discarded.
  - [SGN-END-043] It stops the driver's own lane where a withdrawal, an approval, a rejection or a league manager's cancellation asked for it, and the league's queue where a close of the window, a lapse or a season's end did.
  - [SGN-END-044] A notice discarded leaves the channel locked and set for deletion without it, and shall be named in the outcome.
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
| The season ends | Nothing | Signup ends | Signup ends | Signup ends | Signup ends | Not Signed Up, by core's driver pass |
| The bot restarts | Nothing | Carries on | Carries on | Back to Pending Admin Approval | Carries on | Nothing |

## Unsettled signups

### The list
- [SGN-UNS-001] "signup unassigned list" shall list the unsettled signups of the current season: every Unassigned driver, in seeding order, then every driver whose signup awaits review or correction, who holds no seed.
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

## The signups kept
- [SGN-DAT-001] A signup shall belong to its season, and to the window it came through, and shall be kept permanently as part of that season's history. A later signup shall not overwrite it.
- [SGN-DAT-002] Every signup that reached Pending Admin Approval shall be kept, whatever became of it: approved, rejected when reviewed or afterwards, withdrawn, or cancelled. One abandoned, or lapsed, before it was submitted shall not be.
- [SGN-DAT-003] A driver who signs up more than once in a season shall keep every signup, one record to each.
- [SGN-DAT-004] The signups of a driver deleted by the driver pass shall stay with the season, under the driver's Discord account.
- [SGN-DAT-005] The season's signup configuration — its time slots, its time type, and whether an image was required — shall be kept with the season as it stood when the configuration was confirmed, and each window's signup tracks and close time with the window, so that a signup kept remains readable.
  - [SGN-DAT-006] It is kept only where the module was on when the configuration was confirmed.
  - [SGN-DAT-007] Whether the season asked a nationality is kept by the image module, whether or not this module is on.
- [SGN-DAT-008] The signups of a season aborted, or cancelled before it was raced, shall be deleted with it.
- [SGN-DAT-009] A signup shall keep the Discord account it was made from, and belongs to the driver whichever of their accounts that is.
  - [SGN-DAT-010] The username and display name recorded with it shall stay as they were when the driver's current account changes.

### Which signup stands for a driver
- [SGN-DAT-011] Where a driver holds more than one signup to a season, under one account or several, their signup to it is the most recent approved one, or the most recent of all where none was approved.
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
- [SGN-LOG-005] A refused press of a wizard's button, a review button or a correction's choice shall be recorded.
- [SGN-LOG-006] Pressing Reject or Request Changes shall be recorded, and so shall the lapse of the reason asked for.
- [SGN-LOG-007] The choice of the answer to be corrected shall be recorded, naming the league manager, the driver and the answer.
- [SGN-LOG-008] The lapse of that choice shall be recorded, naming the league manager who asked for the changes and the driver, and saying which of these followed:
  - [SGN-LOG-009] the driver is back awaiting review, with a fresh review panel in their channel;
  - [SGN-LOG-010] their channel was gone and their signup ended; or
  - [SGN-LOG-011] they were no longer awaiting review when the panel came to be posted, and none was posted.
- [SGN-LOG-012] A signup ended by its 24 hours shall be recorded, naming the driver and saying that they may press Sign Up again while signups are open, whether the time ran out as the bot ran or a restart found it passed.
- [SGN-LOG-013] A withdrawal shall be recorded.
- [SGN-LOG-014] A signup ended because its channel was gone shall be recorded, naming the driver and the channel, saying that they may press Sign Up again while signups are open, and whether the channel was gone when the review panel was due, was deleted, or was found deleted when the bot restarted.
- [SGN-LOG-015] A driver who leaves the server while their signup is under way, or while Unassigned or Assigned, shall be recorded, by name and account and with the state they were in.
- [SGN-LOG-016] The line of a rejection, of a request for changes and of a cancellation shall give the reason. That of an approval shall give the nationality it changed.
- [SGN-LOG-017] A close of the window that no member ran — at its close time, at a restart that finds it passed, at a season's end, or when every division is done — shall be recorded in one line, naming no member, with the number of drivers returned and each step that failed. It shall be written only where a window was actually closed.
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
- [SGN-RST-001] A signup under way shall carry on after the bot stops and starts again: the wizard stands at the question it stood at, and the buttons already posted still work. The driver is told nothing of it.
- [SGN-RST-002] An answer typed while the bot was stopped is not read, then or later, and does not count as given. The driver's 24 hours run on meanwhile.
- [SGN-RST-003] A signup whose 24 hours ran out while the bot was stopped shall be ended when it starts.
- [SGN-RST-004] Every driver in Awaiting Correction Parameter shall be returned to Pending Admin Approval, whatever remains of the five minutes, as set out under Corrections.
  - [SGN-RST-005] A choice pressed in time, and still waiting on the queue as the bot stopped, shall count all the same.
- [SGN-RST-006] A signup whose channel was deleted while the bot was stopped shall be ended, as set out under A signup channel deleted or gone.
- [SGN-RST-007] A reason a league manager had still to type is no longer waited for, and nothing is recorded of it. The manager presses the button again.
- [SGN-RST-008] A "signup close" confirmation left open shall be recorded as lapsed.
- [SGN-RST-009] A held channel whose 24 hours passed shall be deleted, whether the module is on or off, nothing being posted.
- [SGN-RST-010] A close time still to come shall be set again, and one that passed while the bot was stopped shall close the window at once.
- [SGN-RST-011] A close in hand when the bot stopped shall be finished, as the core specification's "When the bot stops" has it.

<!-- Below: the former text, until every section above is in place. -->

The signup module governs how a person becomes a driver of a league: the channel they sign up
in, the questions the wizard asks, and the approval that admits them.

What a driver *is* — the driver profile, its states, the former-driver rule, and placement into
a division and team — is specified in [the core specification](core_specification.md), a driver
existing whether or not this module is enabled.

# Signup wizard and flow
## Enabling signup flow
- The signup module shall be enabled, disabled and configured only while the server holds no active season, or while its active season is in Configuration. Every command below that enables, disables or configures the module shall be refused otherwise, and confirming a season's configuration fixes all of it for that season.
- A "module enable signup" command shall be a league admin's and shall enable signup functionality. This command shall take the module name and nothing else.
- The general sign up channel shall be set by a "signup channel" command. The module shall use the league's base role and driver role, which are core's and set by core's own commands, as the core specification sets out.
    - Setting the sign up channel shall apply the channel permissions described below. Setting the base role shall re-apply them, removing the overwrite of the role it replaces, whether the module is enabled or disabled; while the module is disabled, a kept channel that another setting has since taken shall be left alone. Decided 2026-12-08 (#800).
    - The command shall refuse a new channel on which the bot lacks any of the four things it needs there (below), or the leave to ping the base role, in the words every command setting a channel uses, as the core specification's "Channels" has it, when it is asked and again as the change starts. Decided 2026-11-18 (#570).
    - Setting who may see a channel needs both the bot's Manage Channels and its Manage Roles, which Discord shows on a channel as Manage Channel and Manage Permissions. Where the bot lacks either on the old signup channel it is to clear, the command shall be refused before anything is changed, naming both and the channel. Where the league's server is not to hand, the permissions cannot be judged or set, and the command shall fail with nothing changed, the member told to run it again, though every other command setting a channel stands aside there. Decided 2026-11-18 (#570). The permissions shall be set after the channel is saved, the new channel's first and the old channel's cleared last, so that a refusal on the new channel never leaves the old one already cleared. Where Discord refuses a change the bot could not foresee, the channel stays saved as the signup channel and the command shall say which permissions could not be set, the channel being put right by hand; the old channel's permissions are cleared all the same. Decided 2026-09-28, 2026-11-13. Where the move succeeds but the old channel's permissions cannot be cleared, the move stands and the command shall say so, naming the old channel, which is then to be put right by hand, as a hub channel left locked is. Decided 2026-09-30.
    - Every refusal of the command shall be recorded in the log channel, as the core specification's "The record of what changed" asks.
    - Where the active season's configuration is confirmed and the signup channel stored is no longer on the server, the command shall be allowed all the same, to replace it: it repairs what signups cannot run without, and may be set while the queue is stopped, as the other settings that point the bot at a channel may. Decided 2026-11-14.
    - Where signups are open when the signup channel is replaced, the bot shall post the "signups are open" message with its Sign Up button in the new channel, once its permissions are set, so that drivers can sign up in it at once, recording the channel it was posted in beside it, so that the close takes the button down from there; where that cannot be posted, the command shall say so. Nothing shall be taken down from the old channel, since the command is allowed while signups are open only once the old channel is no longer on the server, the message having gone with it. **No Sign Up button shall be posted while a close's "signups are closed" notice waits on the change queue**, stopped included: signups are being closed, and the notice posts in the new channel when it is retried, so a live button there would stand beside it. The reply shall say that no button was posted because signups are closing, and that Retry on the close's notice posts the closed notice in the new channel. Decided 2026-11-14, 2026-11-25 (#645), 2026-11-30 (#687).
    - Where signups are closed when the signup channel is replaced, and the "signups are closed" message the last close posted stands in another channel, the bot shall post it again in the new channel once its permissions are set, recording it with the channel it was posted in, and only then take it down from the channel it stood in, so that the signup channel always shows one or the other. A replacement for a channel no longer on the server receives it too. Where it cannot be posted, the command shall say so, and the message stays where it was, for the next opening to take down there, or, where that channel is gone from the server and the message with it, the reply shall say that no notice stands to take down. Where it is posted but cannot be taken down from the old channel, the command shall say so, naming it, to be deleted by hand, and the failure is recorded in the log channel. Where no such message stands, nothing is posted. Decided 2026-11-25 (#665).
    - Until the channel and both roles are set, it shall not be possible to open signups. Nor shall it be while either role is no longer on the server, or while the driver role is one the bot cannot grant, as the core specification sets out; every fault shall be named at once, with the command that puts it right. Decided 2026-09-22.
    - While the signup module is enabled, confirming a season's configuration shall be refused until the channel and both roles are set, the channel is on the server and holds what the bot needs there (below), both roles are on the server and the driver role is one the bot can grant, and the bot shall name each fault. The review shall name each and withhold its button. Decided 2026-11-18 (#449).
    - While the signup module is enabled, approving a season's placements shall be refused too where the signup channel is unset, no longer on the server or lacks what the bot needs there, the placements review naming it and withholding its Approve button, and the approval shall judge it again when it comes up to run. Once the configuration is confirmed, a channel that lacks what the bot needs is put right by giving the bot those permissions, since the command that sets the channel is refused then unless the channel is gone from the server. Decided 2026-11-18 (#449).
- **Enabling the module again shall check the channel it kept and put the bot's permissions back**, as the core specification's "Modules" has it, in this order and as steps of the enable, so that nothing is half set. The channel kept shall be checked first: one no longer on the server shall be named, one another setting took meanwhile shall be cleared from the module and named, and one on which the bot lacks a permission the module needs (below) shall stop the enable, signup staying off, with what it lacks named and the ways out. The bot's permissions shall then be put back as they are set when the channel is set, with the league's base role as it stands then, and what a league set on the channel by hand beside them shall stand. Only then shall the module come on. Where putting them back fails part-way, what was put back shall be taken back, signup stays off and the league admin is told to enable it again; where the module cannot be saved after they were put back, they shall be taken back too. Where Discord refuses a take-back, the reply and the log channel shall say that the bot's permissions were left on the channel, naming it, and that enabling signup again, or removing them by hand, puts it right. Decided 2026-11-17, 2026-11-18 (#449). The reply shall say that signup is enabled and name a kept channel to be set again, where there is one, and shall not list what is still to be configured. Decided 2026-12-23 (#912).
- **What the signup channel needs of the bot** is stated once: View Channel and Send Messages to post there, and Manage Channel and Manage Permissions to set who may see it, the "signups are open" message being plain text, so that no Embed Links is asked. Where the league's base role does not allow anyone to mention it, the bot needs Mention @everyone, @here and All Roles there as well, so that the message's ping notifies the holders of the role. The enable's check, the command setting the channel, the season's configuration review and the approval of its placements hold the channel to all of it, and "signup open" to the posting needs and the ping. Every refusal for a base role the bot cannot ping names both ways out: give the bot Mention @everyone, @here and All Roles in the signup channel, or let anyone mention the base role; where another permission is missing beside it, letting anyone mention the base role is offered for the mention permission alone. Setting the channel's permissions shall keep the bot's Mention @everyone, @here and All Roles there where the bot held it before they were set, so that a grant made on the signup channel alone is not taken away by the command it satisfied, and shall never give the bot it where it did not hold it. Decided 2026-12-14 (#825).
- The general sign up channel shall be visible only to holders of the manager role, holders of the league admin role, and those with the base role.
- The general sign up channel may not be the bot interaction channel.
- The bot shall modify the permissions of the channel configured as general sign-up channel so that it is only visible to holders of the league admin role, holders of the manager role, and users with the "base role". No other interaction aside from pressing a button shall be possible in this channel, for those of the "base role".
- <NEW COMMAND> A "module disable signup" command shall be a league admin's and will disable signup functionality, keeping the sign up channel, hidden as it was: @everyone stays denied View Channel, the league's base role keeps its permissions, and the bot keeps its own, so that switching the module on again can put the rest back. The manager role and the league admin role keep View Channel and are allowed Use Application Commands, but are no longer given Send Messages there, and what a league set on the channel by hand beside it stands. Decided 2026-12-05 (#800). The channel, the time slots and the question settings shall not be cleared, and shall stand again when the module is next enabled. Where Discord refuses to take Send Messages off those roles, the module shall still be disabled, and the reply and the log channel shall say so, naming the channel and saying that Send Messages there is to be removed by hand. While the module is disabled it shall answer for no channel, so that another setting may take the sign up channel; a channel so taken keeps the permissions signup left on it until they are changed by hand. Decided 2026-11-17, 2026-11-18 (#449), 2026-12-05 (#800). Neither shall the signups kept with each season, the signup configuration kept beside them, nor the league's base role and driver role, which are core's. A signup channel held for deletion 24 hours after its signup ended shall still be deleted on time after signup is switched off, nothing being posted, whether the signup ended before the switch-off or the season ended and the switch-off followed within the 24 hours; a channel whose 24 hours passed while the bot was stopped, or whose timer was lost, shall be deleted when the bot next starts, signup being off or on, nothing being posted; no other timer of a signup runs while the module is off, so no signup is cancelled for inactivity then, nor told so after a restart. Decided 2026-11-13.

## Signup module configuration
- Whether a driver's nationality is requested during the signups is not a setting of this module. It is the nationality switch of the image module ("images config nationality-toggle"), on by default, which the image specification sets out: where it is on the wizard asks the driver its nationality first, and where it is off the wizard starts at the platform and asks none. It governs the wizard whatever the state of test mode, and a signup in progress keeps the question it was started with, as it keeps the rest of the season's configuration. Decided 2026-12-15 (#878).
    - A driver created by test mode holds a nationality as any driver does, the one its approved signup gave or, with this module off, the one a league manager set with "driver nationality". The "test-mode roster add" and import commands take none; "test-mode roster sign-up-bulk" takes it from its list, and refuses one while the image module's nationality switch is off.
    - The "test-mode roster list" command shall display the nationality each driver holds, and shall mark a driver holding none.
- A "signup time-type" command shall be made available which toggles between two options: "Time Trial" or "Short Qualification". The option chosen will be recorded for use in the signup wizard. By default, the "Time Trial" option is active.
- A "signup time-image" command shall be made available which will toggle on and off whether an image is required to be posted so that a signup time is accepted. The option chosen will be recorded for use in the signup wizard. By default, the time image will be necessary.
- A "signup config view" command shall display the configured channel, both roles, whether signups are open, the two settings above and the image module's nationality switch, naming the command that sets it. It shall be the only signup command that remains available while the module is disabled.
- A "signup time-slot add" command shall be made available to introduce the time slots users may select for their availability. This command will accept a day of the week and a time of day in the HH:mm format (military time) or hh:mm AM/PM format. There will be no configured time slots by default. Each time slot shall be attributed an integer, in chronological order. Slot times are recorded and displayed as UTC; no timezone shall be configurable.
    - The integer is a display convenience and nothing more. It is a position in the chronological list, so it shall be recomputed whenever the list changes: adding a slot renumbers every later slot, and removing one renumbers every slot after it.
    - A driver's recorded availability shall follow the time slot itself and not the integer it was shown against. Changing the list of time slots shall not change what any driver is recorded as having said. A time slot removed and re-introduced at the same day and time shall again mean what the drivers who chose it meant.
    - Where a driver's recorded availability names a time slot that no longer exists, that availability shall be reported as an unknown slot, and shall mark no column of the unassigned export.
- A "signup time-slot remove" command shall be made available to remove time slots configured above. The available time slots will be listed with clarification to what day of the week and time of day they pertain to. If there are no configured time slots, this command will be blocked.
- A "signup time-slot list" command shall list the configured time slots.
- No more than 25 time slots may be configured.
- The three configuration commands above and the time-slot commands are a league manager's.
- A "signup open" command shall be made available only while the active season is in Waiting or in Ongoing, and shall be refused in every other state. Opening the window shall move the season from Waiting to Signups, or from Ongoing to Ongoing, signups open. The command shall take 0..x tracks of those configured must be selected by the user; these are the sign-up tracks to be shown to the user later, so the choices will require persistance.
    - This command shall additionally accept an optional close time, as an ISO 8601 UTC datetime that shall be in the future. When given, the bot shall close the signup window automatically at that instant, and shall re-arm or immediately execute the closure after a restart.
    - The announcement shall state the close time when one is set and still to come; a close time already passed shall not be shown as one to come (decided 2026-11-30, #687).
    - **Opening the window shall be a change of the change queue**, as the core specification's "How a change is carried out" has it: the command is acknowledged at once and its reply updated with the outcome. **Signups shall be open only once the "signups are open" message is up**: the window is recorded open in the step that posts the message, so a post Discord refuses stops the queue with signups still closed, and a Discard of that step leaves them closed, the outcome saying so. Decided 2026-10-13.
- It shall not be possible to open signups if there are no configured time slots.
- It shall be possible to set 0 signup tracks. Where no tracks are set, no signup times shall be collected and drivers shall have no time sum to be seeded on.
- Once enabled, the bot shall post a button that allows the initiation of the signup procedure by users with the "base role" in the "general sign up channel". Likewise, the bot shall post a message informing that "signups are open", listing the signup tracks as well, as well as whether image proof of the signup times is necessary.
    - **The "signups are open" message shall be plain text, never an embed, so that its mention of the base role notifies the members holding it**, Discord notifying no mention inside an embed. It shall end with that mention and a line asking the members to click below to sign up, above the Sign Up button. Where it runs past what one message holds (2,000 characters), it shall be posted in as many messages as it needs, in order, with the mention and the Sign Up button on the last, and the parts shall be taken down together, wherever the window closes: the command, the close time, a restart past it, switching the module off or a season's end. The bot shall ping no one but the base role there. Where Discord refuses a part after others are posted, the parts posted shall be taken down before the post is tried again, and where the step is discarded instead, the outcome shall name the parts left standing, for deletion by hand. Decided 2026-12-14 (#825).
    - The "signups are closed" message the last close posted shall stay until the "signups are open" message is posted, and shall be taken down only then, from the channel it was posted in, so that the channel always shows one or the other, switching the module off and on again between the two included, the module finding it again from the configuration it kept. Decided 2026-09-28, 2026-11-14, 2026-11-18, 2026-11-24 (#645), 2026-11-25 (#665). A replacement of the signup channel while signups are closed carries it across, as the "signup channel" command has it.
    - Where the bot lacks a permission it needs on the channel — View Channel and Send Messages — or cannot ping the base role there (Mention @everyone, @here and All Roles, asked only where the role does not allow anyone to mention it), the command shall be refused before anything is posted, naming it and, for the ping, both ways out, and signups shall not be opened. A post Discord refuses all the same stops the change queue, as above. Decided 2026-09-28, 2026-10-13, 2026-12-14 (#825).
    - Every refusal of the command shall be recorded in the log channel, as the core specification's "The record of what changed" asks.
- A "signup close" command shall be made available, no parameters. When run, if there are no incomplete signups (no users in the Pending Signup Completion, Pending Admin Approval, Awaiting Correction Parameter, Pending Driver Correction states), the signups will be immediately closed; otherwise, if there are incomplete signups, the administrator shall be informed of all the drivers and their signup channels, and prompted to either confirm or cancel the closing of the signups via buttons.
        - Closing the window, by this command or at its close time, shall move the season from Signups to Placements. From Ongoing, signups open it shall move the season to Ongoing, placements where any signup remains unsettled — any driver Unassigned, Pending Admin Approval, Awaiting Correction Parameter or Pending Driver Correction — and to Ongoing where none does.
        - **Closing the window shall be a change of the change queue**, whoever or whatever closes it: this command, its close time, a restart past the close time, a season's end, every division done, or turning the module off. The window is recorded closed, and the season moved on as the close moves it, in the step that posts the "signups are closed" message, so no window is closed with its season left behind, and a post Discord refuses stops the queue with signups still open. A job of the close that fails stops the queue until it is retried or discarded; a close in hand when the bot stops is finished when it starts again, as the core specification's "When the bot stops" has it. A season whose end, or whose wind-down to Pending completion, is in hand on the queue is left to it, which closes the window itself: no close shall move that season on, and the bot's own close, at its close time or at a restart past it, shall be dropped as no longer due, or, where it has begun but not yet returned its drivers, shall return none and close nothing, writing no line. A wind-down counts only while the season is raced with every division finished or cancelled, as it needs to run: one the bot asks in case a division was the season's last, and drops when it was not, holds no close back (decided 2026-10-13, replacing the recovery of 2026-10-10 that moved a season on at the next start; 2026-10-21).
        - A driver's closing notice that Discord refuses shall stop the change queue until it is retried or discarded, nothing of their channel locked or set for deletion meanwhile. A notice a league admin discards shall be named in the close's reply and in the log channel, as not told that signups had closed; their channel is still locked and set for deletion. Where the notice was posted and the channel then could not be locked, the reply and the log shall name that, saying that the driver can still type in the channel until it deletes itself a day on and that it may be deleted by hand sooner; where it could not be set for deletion, they shall name that instead, for the channel to be deleted by hand (decided 2026-10-09, 2026-10-10, 2026-10-13, 2026-10-23).
        - A driver returned by a close shall be owed their closing notice in the save that returns them, and shall be told once and their channel closed, even where the bot was stopped part-way. A driver who has begun a new signup since shall be left alone (decided 2026-10-10, 2026-10-13).
        - Where the save returning the drivers fails, it shall stop the change queue, and every driver shall keep their signup as it stands — their state, their signup channel and its timers. A Discard shall name the drivers as not returned, and the close shall neither tell them nor lock their channel (decided 2026-10-10, 2026-10-13).
        - Closing the window shall transition only drivers in the Pending Signup Completion state to Not Signed Up. Drivers in Pending Admin Approval, Awaiting Correction Parameter and Pending Driver Correction shall retain their state and may still be approved, rejected or corrected after the window has closed.
        - A driver in Awaiting Correction Parameter shall be counted and listed among the incomplete signups, but the close shall not move them. A league manager may request changes after the window has closed, so a close is not a boundary for a driver mid-review; the restart rule below is what guarantees they never stay there (decided 2026-09-15).
        - The confirmation shall list the drivers the close will transition to Not Signed Up apart from those it will not, and say plainly that the latter keep their place and may still be approved, rejected or corrected. It shall not describe as affected a driver the close does not move. Where every incomplete signup is one the close leaves alone, the confirmation shall still be asked for, and shall say that nobody will lose their signup. Once the close is confirmed, the reply shall state how many drivers it transitioned to Not Signed Up (decided 2026-09-23).
        - This command shall be refused while a close time is armed and still to come, and the refusal shall state the armed time and name the "signup close-time cancel" command. Closing a window ahead of its close time is deliberately two steps, and the command the refusal names shall be one that exists (decided 2026-09-15). A close time already passed is not armed for this purpose: the command closes the window at once, as where the automatic close at that time was discarded (decided 2026-11-30, #687).
        - This command shall be refused at once, before any confirmation, while the season's completion, cancellation, abort or wind-down to Pending completion is in hand on the change queue, waiting, running or stopped, a wind-down counting as the close above has it: the refusal shall say that the season's end is in hand and closes signups itself, name its job, and say to press Retry or Discard on its notice if it has stopped, and nothing shall be closed. A Confirm pressed once such an end has come to be in hand shall be refused the same way, when pressed and again as the close comes to run (decided 2026-10-21).
        - Cancelling the confirmation, and letting its five minutes lapse, shall each be recorded, saying that nothing was done from the confirmation and that the command is to be run again if it is still needed, and claiming nothing of whether signups are open: they may have been closed another way meanwhile. The confirmation is a private panel that closes in place, with no buttons, and says what became of it there rather than in a message beside it: on "🔒 Close signups" it reads "✅ Confirmed. The outcome follows."; on "Keep it", "↩️ Kept. Nothing was done from this confirmation."; and where its five minutes lapse, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/signup close` again if it is still needed." Only the manager who ran the command may answer it: a press by anyone else shall be refused as not theirs, recorded, and leave the panel as it stands. A second press, arriving before the first has closed the panel, shall be refused and recorded. A confirmation open when the bot stops shall be recorded as lapsed at the next start (decided 2026-12-02, #750; the closing words 2026-12-25, #979).
        - A confirmation answered after the window has changed shall be refused, and nothing closed: where signups are no longer open, where they were reopened since it was asked, and where a close time still to come has been armed since, the refusal then being the command's own, stating the armed time and naming "signup close-time cancel". A second "🔒 Close signups" on another confirmation, after the first has closed the window, is the first of these (decided 2026-09-30).
        - Every step of a close is a job of its change. A job that fails shall stop the queue and be tried again; one a league admin discards shall be named in the reply and in the log: a driver who could not be returned to Not Signed Up, a driver who could not be told, the Sign Up button not removed, a channel not locked or set for deletion, and the window not closed, in which case the reply shall say that signups were not closed and that the command is to be run again, which closes them at once even where the close the discard left behind was the automatic one, its close time having passed (decided 2026-11-30, #687). A driver the close finds already moved on is neither counted nor a failure, and shall be left alone: neither told nor their channel held. The same holds for "module disable signup", whose line also states the drivers it returned (decided 2026-09-30, 2026-10-13).
- Once closed, the button that allows the initiation of the signup shall be deleted by the bot, from the channel it was posted in even after the signup channel has been replaced since, which shall likewise post a message informing that "signups are closed", in the signup channel as it then stands, read when the post is made, so that a notice stopped on a channel gone from the server and retried after the league set another posts in the new one. Decided 2026-11-24 (#645), 2026-11-30 (#687).
    - Every close of the window that no member ran — at its close time, at a restart that finds the time passed, at a season's end, and when every division is done — shall be recorded in the log channel in one line, naming no member, stating the drivers returned and each step that failed. It shall be written only where a window was actually closed, a disabled module producing nothing (decided 2026-09-30).
    - A sign up button the close could not delete shall start nothing: a press shall be refused, as signups being closed, unless the signup module is enabled and signups are open (decided 2026-09-30).
- A "signup close-time" command group shall be made available to manage the close time of an open signup window. All three of its commands are a league manager's, and all three shall be refused while signups are closed, there being no window for a close time to belong to.
    - A "signup close-time add" command shall accept a close time on the same terms as "signup open" — ISO 8601, read as UTC where no timezone is given, and in the future — and shall arm it. It shall be refused where a close time is already armed and still to come, and the refusal shall name the "modify" command; where the stored close time has already passed, it shall replace it, the audit entry recording the passed time as the value replaced.
    - A "signup close-time cancel" command shall clear the close time and cancel the scheduled closure. Signups shall stay open until closed by hand. It shall be refused where no close time is set, a close time already passed being set: it clears that too, the one way to keep the window open past a close time that has passed.
    - A "signup close-time modify" command shall replace an armed close time with a new one on the same terms, cancelling the scheduled closure and scheduling the replacement. It shall be refused where no close time is armed and still to come, and the refusal shall name the "add" command.
    - **A close time already passed counts as none** wherever a league reads it but in the "cancel" command: closing by hand, "add", "modify" and the announcement. "Cancel" alone treats it as set. It is not cleared by passing: the bot's own close at that time, or at a restart that finds it passed, still closes the window as before, and where that close was discarded the stored time stays, counting as none, until the window is closed, the time is replaced or it is cancelled (decided 2026-11-30, #687).
    - The close time "signup open" accepts is retained alongside this group, so a close time may be armed as the window opens or afterwards. The two shall hold to one rule, and shall not be able to disagree about what a valid close time is (decided 2026-09-15).

## Signup wizard
### Wizard flow
    - The signup button shall refuse an account that is a past account of a driver of the league, and name the driver's current account: a signup is made from the account the driver uses now, and a league manager may make a past account current again with the "driver reassign" command. That command is refused while a signup window is open, being available only while the season is in Placements or Ongoing, placements, so the driver shall sign up from their current account and be re-keyed when the window closes and its drivers are placed.
    - Once the signup button is pressed by someone in the "not signed up" state, the bot will create a new channel titled "username-signup", in which the signup wizard shall be engaged. This channel shall be visible only to the user who engaged the signup wizard, the holders of the manager role and the holders of the league admin role.
        - The channel shall be created when the change queue reaches it, as a job of the signup, and the channel an earlier signup of the driver left standing shall be deleted by the first job, ahead of it. Before it asks, the button shall check that the bot may create the channel and that its category has room, and shall refuse the driver, privately, naming the cause; it shall likewise refuse a driver while a close of the window waits on the queue, saying that signups are closing. A creation Discord refuses all the same stops the change queue until it is retried or discarded. Decided 2026-10-13.
    - A league manager and a league admin alike shall be able to type at will in the signup channels of all drivers.
    - The start of the signup wizard shall change the state of the driver from "not signed up" to "pending signup completion".
    - A league admin shall be able to start the signup of a driver created by test mode with a "signup start" command of the test-mode form of "signup", naming the driver by mention. It shall do what the button does for a member, with no member behind it: the channel is named from the driver's test name, it is visible to the holders of the interaction and league admin roles alone, and the welcome is posted naming the driver by its test name. It shall be refused for a real driver, while test mode is off, while signups are closed, and for a driver whose signup is under way or approved, the first and the last two naming the driver. A real member pressing the button while test mode is on shall be refused, saying signups are closed while the server is in test mode. Decided 2026-11-23 (#600).
    - A league admin shall be able to sign up and approve drivers created by test mode in bulk, with the test-mode "roster sign-up-bulk" command, which the core specification sets out (Fake drivers and rosters). It shall be the one place a signup is made for a driver without its wizard being answered, and shall be refused unless the module is enabled and configured, signups are open and an availability slot is set. For each driver it shall record a submitted signup to the season and the window open, with default answers, and move the driver through "pending signup completion" and "pending admin approval" to "unassigned": the nationality of the list where it gives one, which becomes the driver's and which a blank leaves as the driver held it, the platform Steam, the driver's test name as its platform identifier, its Discord username and its server display name, every availability slot, the driver type "Full-Time Driver", and no preferred teams, teammate, lap times or notes. It shall make no signup channel, wizard, review panel, role, post or timer. The start and the approval of each signup shall be recorded as audit entries naming the league admin, as they are where the admin pressed the buttons. A driver so approved shall be read as any approved driver is, and placed by "driver assign". Decided 2026-11-24 (#600).
    - Wherever a signup names a driver created by test mode — its channel, its welcome, the review panel, a correction's prompts, its notices, its lines in the log channel, the change queue's lines and the replies to whoever acted — it shall name it by its test name, never as a mention, and shall name the league admin who acted as the one who acted. Decided 2026-11-23 (#600).
    - Pressing the signup wizard button by a driver in any other state will yield an appropriate error message visible only to them, naming what stands in the way: a signup already in progress, or a signup already approved.
    - During the wizard, the bot shall request the following information from the user one-by-one and in this order, recording their answers:
        - Nationality - accepts a nationality adjective ("British"), a country name ("United Kingdom"), or the string "other", case insensitive. A two-letter country code is not accepted. The vocabulary covers every UN member state, together with Palestine and Taiwan; a value outside it is rejected and the answer re-requested.
        - Platform (Steam/EA/Xbox/Playstation) - single choice (buttons)
        - Platform ID - string input, validated only as the free-text answers below are.
        - Availability - one or more of the configured time slots, picked from one menu that lists each by its day and time, in chronological order, without its number. A message typed at the question shall be refused, asking for a pick, and the question shall stand. A fake driver is answered for with the same menu, and a correction asks the same way. Decided 2026-12-22 (#863).
        - Full-Time Driver or Reserve driver - single choice (buttons), asked whether or not the league runs with reserves (core specification, Running without reserves). Decided 2026-12-22 (#746).
        - Preferred teams - choice of a maximum of 3 among teams configured (excludes Reserves). A team is offered and recorded by its **full name**, which is what every posting shows; a driver typing a team's shorthand instead shall be understood, and the full name recorded. Decided 2026-09-22 (#381). The teams shall be offered in the order the core specification lists them. Decided 2026-12-25 (#909) - if possible do buttons, otherwise have 3 preferred team dialogs that removes those previously selected, this way there is a ranked choice. An extra option will be added for "no preference" and the likes. They are asked of a full-time driver only, never of a reserve. Decided 2026-12-22 (#884).
        - Optional preferred teammate - a member of the server, picked from Discord's member picker, with a button for the "no preference" option. The league's base role decides who may be picked: only a member holding it shall be taken, and never the driver themself. A pick of anyone else, or of a member no longer in the server, shall be refused, saying why, and the question shall stand with its picker to pick again, the role being judged as the pick is processed. What is kept shall be the member's display name and username as they stood when picked, "Liam (liam44)", as plain text, which notifies nobody and still reads after the member leaves. It is kept without formatting marks, and written in code, as any member's name is, wherever the league's members at large cannot read it (the core specification). A message the driver manages to type at the question shall be refused, asking for a pick. For a driver created by test mode, which is no member of the server, the teammate is string input, typed, with the same "no preference" button. A correction of the teammate asks the same way. Decided 2026-12-22 (#864).
        - Time Trial/Qualification time for track 1..x - Each track is to be done in turn. Each track is only accepted once the time is posted in the form every time the bot reads is written in, together with an image (depending on configuration): `M:SS.mmm`, `SS.mmm` or `H:MM:SS.mmm`, always a dot and exactly three digits after it, seconds and minutes after a colon being two digits under sixty. Text displayed to user shall vary according to the admin configuration of Time Trial or Short Qualification. A time in any other form, such as `1:23:456` or `1:23.4`, shall be refused and the time re-requested; it shall not be converted, padded or rounded. Surrounding whitespace is ignored. Decided 2026-09-21 (#362), withdrawing the conversion of `M:ss:mss` and the padding and rounding of the milliseconds.
        - Extra notes/observations - string input, limited to 50 characters. Make available a button that will account for the "no preference" option.
    - Each question shall be headed with its step number, the questions numbered in the order the driver is asked them: one the driver is not asked takes no number, so the numbers a driver is shown run without a gap. The picks of preferred teams share one number, and so do the times of the tracks. Decided 2026-12-22 (#860).
    - The platform ID, the notes and, for a driver created by test mode, the preferred teammate are free text. An answer to any of them holding a role mention, "@everyone" or "@here", in any case, shall be refused, saying why, and the answer re-requested. An emoji or markup in them shall be kept, the answers being shown only as text. Decided 2026-09-21 (#362), 2026-12-22 (#864).
    - The panel presenting a signup for review shall notify the driver whose signup it is and nobody else, a fake driver's panel nobody at all: no other member, no role, and nobody by "@everyone" or "@here", whatever the answers it quotes hold.
    - The panel shall give the driver's display name, username, Platform ID and preferred teammate in code, so that each reads as it was written; "No Preference" is no name and stays plain. Decided 2026-12-22 (#901).
    - The panel shall say "Not collected" for a reserve's preferred teams, and for a nationality the signup did not ask. "No Preference" for preferred teams is a full-time driver's who chose none. Decided 2026-12-22 (#884).
    - The panel shall be posted whatever the league's configuration and the driver's answers: one too long for one message shall be posted in parts, with its Approve, Request Changes and Reject buttons on the last. A driver who withdraws while their panel is still waiting to be posted shall have it dropped, not posted. A refusal that quotes a wrong answer shall quote only so much of it as fits one message. Decided 2026-11-13.
    - A review panel posted afresh, after a correction is submitted or its five minutes lapse, replaces the earlier one: the earlier panel's buttons, and the correction choices still showing, shall be taken down as the fresh one is posted, and a first submission has none to take down. Where Discord refuses, the fresh panel is still posted, and one line in the log channel names the driver's channel and says the buttons could not all be removed and that a press of one is refused. Only the panel last posted for a signup acts: a press of Approve, Request Changes or Reject on an earlier one, which keeps its buttons only where Discord refused to take them down, shall be refused, saying that the panel has been replaced by a newer one below and that nothing was changed, and recorded. The same refusal meets a reason typed, or an approval asked, from a panel that was replaced before the change came up to run. So is a press on a panel left in the channel of an earlier signup, once the driver has signed up again in another channel, even before the new signup's panel is posted. Each of the two grounds, the panel and the channel, applies only where both its sides are known, so a signup with no panel recorded yet still refuses a press from the channel of an earlier signup. Decided 2026-11-30 (#747); the channel ground decided 2026-12-01 (#747).
    - There shall be an "unengaged" state for the signup wizard. This, and the information requests above, shall mark the only states necessary for the signup wizard entity itself.
    - Every answer given by a wizard button or menu — the platform, the availability, full-time or reserve, each preferred team and "no preference", the teammate picked and its "no preference" — shall be recorded in the log channel with its answer, one line per press or pick; a press that ends the wizard records only the end, as a submission or a correction submitted. An answer typed as a message is not a command, button or form, and shall record only its refusal, the "submitted" line being the record of what was typed. A button pressed, or a menu used, by someone other than the driver, or on a step already answered, shall be refused, saying why, and recorded (decided 2026-09-30), save that while test mode is on any league admin may press a button, or use a menu, of the wizard of a driver created by test mode, the answer being the driver's own (decided 2026-11-23, #600).
    - A preferred-team button shall record the team its own label names, whichever message it is pressed on; a team already picked shall be refused (decided 2026-09-30).
    - It shall be possible to have multiple users engage in the signup wizard flow simultaneously and independently of one another. Therefore, as a natural conclusion of the requirement immediately above, the current state of the signup wizard will be individual pertaining to each driver entry in the database.
    - If a user enters the "unassigned" or the "not signed up" state, their signup wizard state will immediately change to "unengaged".
    - While in the "unengaged" state, the user/driver performing the signup shall lose the ability to post messages in their signup channel. It shall be possible for the driver to post messages in the channel in any other state of the signup wizard, save while a question answered by buttons or a menu alone stands — the platform, the availability, full-time or reserve, the preferred teams and the preferred teammate — where typing shall be taken away. Decided 2026-12-22 (#863, #864).
    - The signup wizard shall ignore any and all messages by users that are not the driver performing the signup, save that while test mode is on a league admin may type the answers of a driver created by test mode, each being saved as the driver's own (decided 2026-11-23, #600).
    - **A typed answer shall be marked at once as seen, and saved and answered on its turn**, as a job of the driver's own lane of the change queue: the next question is asked, or the refusal given, when the queue reaches it. An answer typed before the 24 hours below ran out counts though it is saved after. An answer typed while an earlier one waits shall be turned away at once, with a note in the channel that the earlier one is still waiting and this one was not taken, and deleted, the note staying; a refusal of either is not tried again. Every press of a wizard button shall be acknowledged privately as under way, and the acknowledgement updated with what became of it. Decided 2026-10-13.
    - A driver's answers run on their own lane, and a job of them that Discord refuses stops that lane alone, until it is retried or discarded; no other driver's signup and no league change waits on it. A job of a signup without which the driver would be left awaiting a review nobody can give, or a correction nobody can choose, shall not be discarded, since an unsettled signup stops the season's placements from being confirmed: posting the review panel, a correction's lapse and its choice, the signup's timers, saving a submitted signup and ending a signup (decided 2026-10-23). Every change of a driver's status, and the signup sent for review, are the league's, and are asked of the league's lane: the driver sees only the mark on their message meanwhile. A driver's last answer still waiting when a close of the window runs is overtaken by the close, which returns the driver as it returns the others. Decided 2026-10-13.
    - Taking buttons down — an answered question's, a replaced panel's, a correction's choices', and every button at the end of a signup — and the reading back of the channel to find them shall not stop that lane where Discord refuses: the answer, the fresh panel, the re-prompt and the closing stand, a line in the log channel recording the refusal, and a press of a button left is refused as ever. Any other fault still stops the lane (decided 2026-11-30, #747).
    - Once engaged, the signup wizard shall also record the users' Discord username and the name displayed on the server.
        - For a driver created by test mode, both shall be its test name.
        - If the Discord User ID associated with a driver profile is changed, the discord username and display name shall likewise be overwritten by those of the new account.
    - Once all the information in this form is finalized, the one performing the signup shall enter the "pending admin approval" state.
    - A button shall be made available to drivers in "pending signup completion", "pending admin approval" and "pending driver correction" states to withdraw their signup. This will be the only way to make corrections due to constraints. This button will be available throughout the signup wizard as well.
        - A question the driver has answered, by a button or by typing, keeps only its Cancel Signup button: its other buttons, and its menu, shall be taken down once the answer is taken, so that the one answered cannot be pressed again, and where Discord refuses, the answer stands, one line in the log channel records it, and the next question is asked. Decided 2026-11-30 (#747).
        - When the signup ends, by whatever route, every button and menu the bot left in the driver's channel shall be taken down — the questions' Cancel Signup included, the review panel's and a correction's choices' — as the channel is locked. One that Discord refuses to take down is recorded in the log channel, naming the channel, and the closing goes on, a press of it being refused as above; a message found already gone is recorded in a line of its own. Decided 2026-11-30 (#747).
        - A press of that button after the signup has already ended — withdrawn, rejected, expired, closed or approved — shall be refused, saying so, and nothing posted or changed again: a driver who is Unassigned or Assigned keeps their state, seat and roles. A withdrawal shall be recorded (decided 2026-09-30, 2026-11-13).
    - A signup shall be ended once, however many endings of it are asked: a withdrawal, a rejection, an expiry, a manager's cancellation and the like. An ending asked while a different ending of the same driver waits shall be taken in and judged when its turn comes, never refused as already asked: it is carried out where the signup is still under way (an expiry that proves not due), and refused by its own check, saying the signup has ended, has moved on, or that the driver has no signup in progress, where the one ahead ended it. Only the same ending asked again while the first waits is refused as a repeat (decided 2026-11-18, #502).
    - A "signup cancel" command shall be made available to league managers, taking the driver (decided 2026-11-18, #502). It ends a signup that is under way — a driver filling in the wizard, awaiting review, awaiting a correction choice or re-entering a correction — which a driver who does not withdraw would otherwise hold for up to 24 hours, and which could otherwise be ended by a manager only as a rejection once it awaits review. It opens a form with one optional reason; submitting it ends the signup at once, and closing the form does nothing and records nothing. The driver is then Not Signed Up and may press Sign Up again while signups are open, their timers are dropped, and their channel is told that the signup was cancelled by the manager, with the reason where one was given, and deleted 24 hours later, as a rejection does. A league manager may cancel their own signup.
        - It shall be refused, saying why, and nothing changed, for a driver with no signup under way; for one already approved, which is Unassigned (pointing to "driver reject") or Assigned; while the signup module is off; and while a manager has pressed Reject or Request Changes on the driver's signup and is still to type the reason, until the reason is given or lapses, when the command may be run again. The last is judged when the command is run and when its form is submitted, never when the cancellation comes to run: a Reject pressed after the cancellation is asked lets it go ahead, and the reason typed then is refused as having moved on. A cancellation that finds the signup approved, or the module off, by the time it runs is refused and recorded; the manager is told why, and the driver's channel is told nothing. Where the driver's signup channel is gone, the signup ends and nothing is posted.
    - Once the "pending admin approval" state is reached, signup information shall be persisted (excluding images) alongside the new state, as a signup of the season and of the window it came through. The bot shall post 3 buttons: 1 to approve signup, 1 to request changes, 1 to reject sign-up outright. These buttons are a league manager's, and shall be refused to the driver whose signup they judge, who can read the channel they are posted in.
    - If the user leaves the server during the signup (meaning Pending Signup Completion, Pending Admin Approval, Pending Driver Correction states), their signup will be cancelled and the channel deleted as soon as the queue reaches it: a stopped queue leaves the channel standing until it clears.
    - Where a driver's signup channel is gone when their review panel is due — when the signup is submitted, or when a correction's five minutes lapse — their signup shall end as when they leave the server: they return to "not signed up", as a job of the league's queue that shall not be discarded, nothing is posted in the channel that is gone, and the log channel is told, naming the driver and the channel, that their signup channel was gone and their signup ended, and that they may press Sign Up again while signups are open. A driver who withdrew, left or signed up again meanwhile is left alone. Where the league's server cannot be found, or Discord cannot confirm that the channel is gone, the job posting the lapse's notice shall stop the league's queue until it is retried, and the job posting the review panel, which runs on the driver's own lane, shall stop that driver's lane alone, no league change waiting on it (decided 2026-10-23, 2026-11-13).
    - Where a driver's signup channel is deleted while their signup is under way (pending signup completion, pending admin approval, awaiting a correction parameter, pending driver correction), whether the bot sees it go or finds it gone when it restarts, their signup shall end the same way, the log channel saying whether the channel was deleted or found deleted when the bot restarted; a channel deleted after its signup ended changes nothing. This ending is a job of the league's queue that shall not be discarded, and a driver who was not in progress, or whose signup channel is another, is left alone. Where a restart cannot confirm that a channel is gone, or cannot find the league's server, it ends nothing (decided 2026-10-24, "Any signup in progress").
    - If the driver does not change from the "Pending Signup Completion" state for 24 hours, their signup will be cancelled and the channel deleted after another 24 hours (still visible to the driver at hand, but impossible to interact with it). A message informing of the cancellation shall be posted by the bot. The 24 hours run from when the bot showed the question. The deletion after another 24 hours is a job of the driver's own lane: Discord's refusal of it stops that lane alone, the channel standing until it is retried or discarded.
        - The cancellation, here and in the next rule, shall also be recorded in the log channel, naming the driver, saying that they may press Sign Up again while signups are open, whether it came on the 24 hours or on a restart that found them passed (decided 2026-09-30).
    - If the driver does not change from the "Pending Driver Correction" state for 24 hours, their signup will be cancelled and the channel deleted after another 24 hours (still visible to the driver at hand, but impossible to interact with it). A message informing of the cancellation shall be posted by the bot. The 24 hours run from when the bot showed the question, the preferred teams a correction goes on to included. Decided 2026-12-22 (#884).
    - If a driver's signup is rejected, or cancelled with "signup cancel", by a league manager, their signup will be cancelled and the channel deleted after another 24 hours (still visible to the driver at hand, but impossible to interact with it). A message informing of the cancellation shall be posted by the bot.
    - Once a signup is deemed cancelled, the driver's state will change to "not signed up". A driver reaching it without the former-driver flag is pending deletion, as [the core specification](core_specification.md) sets out, and is not deleted at once.
    - If a driver with an active signup channel reengages the signup procedure via the signup wizard start button, any existing signup channel associated with the user shall be deleted by the first job of the new signup, ahead of the new channel's creation.
    - The closing notice shall be posted before the channel is held. Where Discord refuses it, the job shall stop its change until it is retried or discarded, the channel neither locked nor set for deletion meanwhile: the driver's own lane where a withdrawal, an approval, a rejection or a manager's cancellation asked for the notice, and the league's queue where a close of the window, an expiry or a season's end did. A notice a league admin discards leaves the channel locked and set for deletion without it, named in the outcome. This replaces the rule, withdrawn on 2026-10-13, that a channel whose notice could not be posted was kept readable with no deletion set (decided 2026-10-09, 2026-10-13).
    - A signup shall be marked as ended, in the same save as the change of state, whatever ended it — withdrawal, expiry, rejection, a manager's cancellation, approval, a close of the window or a signup channel gone — so that a restart never tells a driver whose signup has ended that it expired (decided 2026-10-10).
    - A close a season's end makes on the change queue shall record, in the save that returns each driver, that the driver is owed their closing notice; each is told once and their channel closed, even where the bot was stopped part-way, before or after the window was recorded closed. Where a league admin discards a driver's own closing notice, that driver shall be named as returned but not told, their channel still locked and set for deletion. Discarding the "Signups are now closed" post drops only that post, the outcome saying that the window was not recorded closed; each returned driver shall still be told and their channel locked by their own jobs. A "Signups are now closed" post that went out, and whose record of the window closed then failed and was discarded, stays standing: it tells drivers the truth, and "signup close" records the window closed (decided 2026-10-10, 2026-10-15).
    - Wherever a season's end, or the finishing of a close a stop cut off, comes to tell a driver whose signup has ended and finds no signup channel left, it shall pass them over, nothing to lock or delete, and name them in its outcome and its log line as having had no signup channel left to tell (decided 2026-10-10).
    - If a driver's signup is approved via the aforementioned button by a league manager, the driver entry shall move to the "unassigned" state.
    - Approving a signup that holds a nationality shall make it the driver's, replacing the one the driver held, in the same save as the approval, and the approval's audit entry shall record the nationality the driver held and the one they now hold, where it changed. A signup holding none, because the switch was off or the answer was not asked, shall leave the nationality the driver holds. The signup keeps its own answer whatever the driver comes to hold, and a correction requested of it amends that answer before the approval makes it the driver's. A rejected, withdrawn, cancelled or expired signup, and one deleted with an aborted season, shall leave the driver's nationality as it stands. Decided 2026-12-15, 2026-12-16 (#878).
    - If changes are requested to a drivers' signup, the driver will be changed to the "pending driver correction" state. Several buttons will appear, each one pertaining to a sign up parameter, which is to be pressed by a league manager exclusively to designate which aspect of the signup requires new information. Only a parameter the signup asked is offered: nationality only where the configuration the signup started under asked it (the image module's nationality switch as it stood when the signup started), lap times only where the signup window has signup tracks, and preferred teams only where the signup under review is a full-time driver's (decided 2026-12-22, #884).
    - If the league manager does not select a signup parameter to correct in 5 minutes, then the user will be moved back to "pending admin approval" state. The driver holds the "awaiting correction parameter" state throughout that window, between "pending admin approval" and "pending driver correction". The 5 minutes run from when the choices appear, and a choice pressed in time counts though it runs later.
    - The choices' buttons shall be taken down once one is chosen, before the driver is asked again, and when the 5 minutes lapse or a restart returns the review, as the fresh panel is posted. Where Discord refuses, one line in the log channel records it and the driver is still asked again. Decided 2026-11-30 (#747).
    - A restart shall return every driver in "awaiting correction parameter" to "pending admin approval", whatever remains of their 5 minutes. The state exists only while a league manager is mid-decision, and a manager whose bot has restarted is no longer mid-decision. Without this the driver was left there for good: the state appears in no listing, and their own signup button refuses them as already in progress (decided 2026-09-15).
    - Whenever that window lapses — on the 5 minutes elapsing or on a restart — the bot shall post to the driver's signup channel, naming the driver, saying which of the two happened, and mentioning the league manager who requested the correction. The mention shall be in that channel rather than the log, the log being where mentions are deliberately rendered as plain text. The driver reads that channel and shall see that the review has returned to a league manager (decided 2026-09-15).
    - That lapse, on the 5 minutes elapsing or on a restart, shall also be recorded in the log channel, naming the league manager who requested the correction and the driver, and saying that the driver is back in the approval queue with a fresh review panel in their channel, or, where their channel is gone, that their signup ended, or, where the driver was no longer awaiting review when the panel came to be posted (they withdrew or left, or the season's end closed their signup), that they were no longer awaiting review and no fresh review panel was posted (decided 2026-09-30, 2026-10-23, 2026-11-14).
    - A press of a correction choice after its window has ended — the 5 minutes lapsed, another parameter was chosen, or the signup was approved or rejected — shall be refused, saying the correction request has ended, and nothing changed. So shall a press of a choice left from an earlier request, though a newer request's choices stand (decided 2026-12-22, #884). A choice made in time shall be recorded, naming the manager, the driver and the parameter (decided 2026-09-30).
    - Pressing Reject or Request Changes shall be recorded, the next message the league manager types in the channel being taken as the reason. The reason shall be given within 5 minutes: otherwise the request lapses, the manager is told that nothing was rejected, or that no changes were requested, and the signup still awaits review, and the lapse is recorded. Where the signup has moved on by the time the reason lapses — the driver withdrew, or another manager decided it — the manager and the log are told that it moved on and that nothing was rejected, or that no changes were requested, rather than that it still awaits review (decided 2026-11-18, #502). A manager who presses again is asked again. A restart drops a reason being waited for, unrecorded, the manager pressing the button again (decided 2026-09-30).
    - Every decision a person makes on a signup shall be recorded as an audit entry beside its log line, naming who made it, the driver, and the state the driver left and the state they reached: the start of a signup, by a member pressing the button or by a league admin for a driver created by test mode, Approve, Reject, Request Changes, a manager's choice of the field to correct, the driver's own withdrawal, and a manager's cancellation. An ending the bot makes itself — the 24 hours lapsing, a signup channel gone, a driver leaving the server — is not a person's decision and writes none (decided 2026-11-18, #502).
    - A reason that arrives after the signup has moved on — approved, withdrawn, or otherwise no longer awaiting review — shall be refused, naming the button pressed, and the driver shall keep their state (decided 2026-09-30, #492).
    - Where the driver role cannot be granted on approval — the role is missing, the driver has left the server, or Discord refuses — the approval shall stand, and the league manager shall be told, and the log line shall say so. A driver created by test mode is granted no role, and its approval shall carry no such note.
    - Once the parameter to be changed is selected, the driver state will then change to "pending driver correction" state, and the signup wizard shall transition directly from the "unengaged" state to the parameter's appropriate state. The acceptance criteria are the same for each one of the parameters. After valid input (depending on each parameter), the driver will be moved to the "pending admin approval" state, and the wizard to "unengaged", save that a correction of the driver type which turns a reserve full-time goes on to ask the preferred teams, as a first signup asks them, and returns to review after them. A full-time driver corrected to reserve keeps no preferred teams, and one corrected back to full-time is asked for them again. The same driver type given again asks nothing more and changes no teams. Decided 2026-12-22 (#884). A question asked again for a correction, and every later message of that correction, shall carry no step number, its heading being the question's name alone. Decided 2026-12-22 (#860).
        - This effectively means that when a driver is in "pending signup completion" state, the signup wizard shall transition states sequentially, but when a driver is in "pending driver correction" state, the signup wizard will hop from "unengaged" to parameter states and back directly, by way of the preferred teams alone where a reserve is corrected to full-time (decided 2026-12-22, #884).

## Placement of drivers
    - A "signup unassigned list" command shall list the unsettled signups of the current season: every driver in the "unassigned" state, in seeding order, followed by every driver awaiting approval or correction, who holds no seed. This command will return text, seen by the member who ran it alone, giving each driver's display name and preferred teammate in code (decided 2026-12-22, #901), and containing the following data, per line:
        - Seeding (to be explained later)
        - Discord User ID and display name
        - Platform
        - Availability
        - Full-Time/Reserve preference
        - Preferred teams, if full-time, in order from their signup
        - Preferred teammate, use N/A if signup information holds "no preference"
        - Sum of all signup times
        - Signup notes
    - An easier, quicker way to implement the above command will be to have an "unassigned" driver list that is indexed by seeding number, holding only the "discord user ID" and the sum of all signup times. This last parameter shall determine the seeding; drivers with lower signup time sum shall be seeded higher (e.g. 3:40.055 would be seed 1, 3:40.097 seed 2, 3:41.423 seed 3, etc). This way, the seeding is always kept up to date.
        - The sum of signup times shall be computed at the transition to "unassigned" and shall not be recomputed thereafter. Drivers with no recorded time shall be seeded last, and ties shall be broken by the order in which the signups were submitted — the moment each reached "pending admin approval" for the first time — which neither approval nor a correction shall move.
    - A "signup unassigned export" command shall return the same drivers as a CSV file, in the same order. The columns shall be: seed, display name, Discord user ID, driver type, time sum, one column per configured availability slot marking those the driver selected, three preferred team columns, platform and platform ID. A file shows no formatting, so the names in it are plain text.
    - The placement of a driver into a division and team, and the rejection of an Unassigned driver by the "driver reject" command, are specified in [the core specification](core_specification.md).

## Signup data
- A signup shall belong to the season, and to the window it came through, and shall be kept permanently as part of that season's history. It shall not be overwritten by a later signup.
- Every completed signup shall be kept — one that reached "pending admin approval" — whatever became of it: approved, rejected when reviewed or afterwards, or withdrawn or cancelled by a manager after it reached review. A signup abandoned during the wizard, or timed out before completion, shall not be kept.
- A driver who signs up more than once in a season shall keep every signup, one record to each.
- A correction requested of a driver shall amend the signup it was requested of, and shall not make a new one.
- The signups of a driver deleted by the driver pass shall remain with the season, identified by the driver's Discord account.
- The season's signup configuration — its time slots, its time type, and whether a time image was required — shall be kept with the season as it stood when the configuration was confirmed, and each window's tracks and close time shall be kept with the window, so that a signup kept remains readable. A driver's availability names the season's slots, and their times name the window's tracks. Whether the season asked a nationality is kept by the image module, which the image specification sets out, whether or not this module is enabled.
- The signups of an aborted season, and of one cancelled before it is raced, shall be deleted with it. Decided 2026-12-04 (#740).
- A signup shall keep the Discord account it was made from, and shall belong to the driver whichever of their accounts that is (see *A driver's accounts* in [the core specification](core_specification.md)). Where a driver holds more than one signup to a season, under one account or several, their signup to it is the most recent approved one, or the most recent of all where none was approved. A signup is approved when a league manager approves it, and ceases to be when the approved driver is turned down.
- Wherever the bot names a driver from their signup it shall read the driver's signup to the season concerned: the graphics of a season, and the notice that a driver has left the server, alike, a driver created by test mode as any other. Where a driver has no signup to the season concerned, the bot shall read the driver's latest signup of any season. Decided 2026-11-23 (#600). A driver's nationality is never read from a signup, but from the driver (decided 2026-12-16, #878).

The name of the commands is an example and only tentative. If further commands are required, please inform.
