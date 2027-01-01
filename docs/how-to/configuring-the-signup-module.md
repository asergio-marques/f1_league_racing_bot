# Setting up the signup module

Turn the signup module on and your drivers enrol themselves. You post one button; each driver who presses it gets a private channel, works through a short questionnaire, and lands in a queue for you to approve or turn away. What comes out the other end is a list of approved drivers ranked by lap time, ready to be put into teams.

This guide is the **order to do things in**, from switching the module on to a season's placements confirmed and its lineups posted. Every `/signup` command is listed at the end, under [Commands](#commands), with its options and who may run it. The commands that put an approved driver into a team are walked through in step 9.

This guide covers the signup module only. Setting the bot up, creating a season and moving it through its stages, adding divisions, adding rounds and naming a division's lineup channel are a job of their own — follow **[Setting up the bot for your league](configuring-the-core-bot.md)** for those. Where signups depend on one of them, it is named and linked, not explained.

---

## A note on four words

**Wizard** — the private channel a driver gets when they press the button, and the run of questions inside it. One per driver, named after them, deleted 24 hours after their signup ends. A closing notice Discord refuses stops that driver's conversation, or the league's queue where a close of the window, an expiry or a season's end asked for it, until it is tried again, by you or by the bot, or a league admin discards it; the channel is neither locked nor set for deletion meanwhile, and a notice you discard leaves it locked and set for deletion without it.

**Slot** — a day and time you offer as a race slot, so drivers can say which ones they can make. You set the list; they tick the ones that suit. Nothing else in the bot uses them — they exist so you can work out who can race when.

**Seed** — a driver's rank in the approved queue, worked out by adding up the lap times they submitted. Fastest total is seed 1. It is a sorting aid for you, not something the bot acts on.

**Unassigned** — an approved driver who is in no team yet. This is a state on the driver, not on their signup, and it is the whole point of the exercise: signups turn strangers into Unassigned drivers, and placement turns Unassigned drivers into a lineup.

A driver's status lives on the driver, not on their signup form. "Reserve" is an answer they gave to a question, not a status. "Withdrawn", "rejected" and "timed out" all land in the same place — Not Signed Up, as though they had never started.

---

## Before you start

**The bot must already be set up.** You need the interaction channel, the manager role and the log channel in place, and your league's **base role** and **driver role** set with `/bot base-role` and `/bot driver-role`. If you have not got that far, follow [Setting up the bot for your league](configuring-the-core-bot.md#step-1--tell-the-bot-who-is-in-charge) first; this guide picks up from there.

**Both privileged intents must be on.** The bot does not start without them. **Server Members** lets it give and take back roles, and **Message Content** lets it read what your drivers type in the wizard. See [Privileged Gateway Intents](../../README.md#privileged-gateway-intents).

**Signups belong to a season.** Drivers sign up for each season, not once for the league: when a season ends, every driver returns to Not Signed Up and signs up again for the next. You can switch the module on and configure it with no season at all, but a window opens only for a season whose configuration is confirmed — see steps 5 to 7 of [the core guide](configuring-the-core-bot.md#step-5--start-the-season) for the stages a season passes through.

**Who is allowed to run what.** Every command below also has to be run in the bot's usual command channel by someone with the usual bot role.

| Commands | You need |
|---|---|
| `/module enable signup` and `/module disable signup` | The **league admin role** |
| `/driver sack` | The **league admin role** |
| Everything else under `/signup`, including `/signup channel` | The **manager role** |
| `/signup start` (test mode only) | The **league admin role** |
| `/driver assign`, `/driver unassign`, `/driver reject`, `/driver move`, `/driver release`, `/driver reassign` | The **manager role** |

> **Both tiers are roles, and Discord's permissions are not one of them.** Someone holding Administrator but neither role is refused every command here, and so is anyone running one outside the interaction channel. Being the server owner does not get you past it — give yourself one of the two roles instead.
>
> The league admin role carries the manager role's tier within it, so a league admin needs only the one role. Note the asymmetry in the table above: unassigning a driver is a league manager's, because assigning them again puts it back; sacking one is a league admin's, because nothing does. Releasing a driver from one division is the deliberate exception — it is a league manager's, because it is part of running a lineup from week to week.

---

## Step 1 — Switch it on

```
/module enable signup
```

The signup module can be switched on or off only while no season is live, or while the season is in configuration. Confirming the season's configuration fixes it, on or off, until that season ends — so decide before then.

It answers at once that it is turning the signup module on, and updates that reply once it has. The first time, nothing is configured yet: the bot creates an empty configuration record. Run `/signup channel` next, which is step 2, then `/bot base-role` and `/bot driver-role` if either role is not set yet. The question settings are not written at this point at all — until you change one, the bot simply falls back to its defaults.

Switching it on again, after it was off, finds the channel you had and checks it before anything is saved. A channel deleted from the server is named, for `/signup channel` to replace. A channel another setting took while signup was off is cleared from the module and named, the same way. A channel on which the bot is missing something it needs — View Channel, Send Messages, Manage Channel or Manage Permissions, which a category hiding the channel from the bot can take away, or Mention @everyone, @here and All Roles where your base role does not allow anyone to mention it — keeps the module off: the reply names what is missing, and you give the bot it back (for the mention, you can instead let anyone mention the base role), delete the channel, or give it to another setting, then run `/module enable signup` again. Then the bot puts its permissions back on the channel, as `/signup channel` sets them, with your base role as it stands now; what you set on the channel by hand beside them stays. Only then does the module come on. If putting the permissions back fails part-way, what was put back is taken back and the module stays off: run `/module enable signup` again. If the save fails after, they are taken back too. If Discord will not take one back, the reply and the log channel say *"Permissions the bot put on the signup channel <#channel> were left there: run `/module enable signup` again, or remove them by hand."*

Turning the module off force-closes an open window and keeps your signup channel hidden as it was and takes Send Messages off the manager role and the league admin role there: `@everyone` is still denied View Channel, and the base role and the bot keep their permissions. The channel stays set. If Discord will not let the bot take Send Messages off those roles, the module is off all the same, and the reply and the log channel name the channel, for you to remove Send Messages there by hand. A signup channel already held for deletion, after its signup ended or the season did, is still deleted on time, with nothing posted.

> **Turning it off keeps more than you might expect.** Your channel, your time slots, your three question settings, and every signup drivers have already submitted all survive, and so do the league's two roles, which were never the module's. Only Send Messages comes off the manager role and the league admin role on the channel, and the bot's reply says so. Switch the module back on and you will find your old slots waiting, and the channel checked and set up again. While it is off the module answers for no channel, so another setting may take yours; switching on then clears it and asks for `/signup channel` again. A channel another setting takes keeps the permissions signup left on it, `@everyone` still denied View Channel included, until you change them by hand. Changing the base role while the module is off moves the kept channel's permissions to the new role, as when it is on, unless another setting has taken the channel, which it leaves alone.

---

## Step 2 — Give it a channel

```
/signup channel channel:#signups
```

The module does nothing at all until it has a channel, and the league's two roles beside it. The command asks for the manager role like the rest of `/signup` — naming a channel is configuring a module, not governing the bot.

**The channel** is where the Sign Up button gets posted. Setting it rewrites the channel's permissions: everyone loses sight of it, the base role can see it but cannot type in it, and holders of either league role can see and type. That is deliberate — the only thing a driver should be doing in there is pressing the button.

**Give the bot View Channel, Send Messages, Manage Channels and Manage Roles on it first** — on a channel, Discord calls the last two **Manage Channel** and **Manage Permissions** — and, where your base role does not allow anyone to mention it, **Mention @everyone, @here and All Roles**, so that the message opening signups can ping it. Without all of them on the new channel, or without the last two on the old signup channel it is to clear, the command is refused before anything changes, naming each permission missing. Where the league's server is not to hand the permissions cannot be judged and the command fails with nothing changed; run it again. The bot saves the new channel first, sets its permissions, and clears the old channel's last, so a refusal on the new channel never leaves the old one stripped. If Discord refuses something the bot could not foresee, the new channel stands as the signup channel and the reply and the log line name what could not be set, to put right by hand. If the bot cannot clear the old channel, the new channel stands and the reply and the log line name the old one: it stays locked until you put its permissions right by hand. Where signups are open, the bot also posts the **Driver Signups Are Open!** message with its Sign Up button in the new channel once its permissions are set, so drivers can sign up in it at once, and keeps the channel it was posted in, so that closing takes the button down from there; if that cannot be posted, the reply says so, and closing and opening signups again posts it. While a close's **Signups are now closed** notice is waiting on the queue, stopped included, no button is posted: the reply says so, and pressing Retry on the close's notice posts the closed notice in the new channel. The command is allowed while signups are open only once the old channel is gone from the server, so there is no old message left to take down. Where signups are closed, the bot posts the **Signups are now closed** notice in the new channel once its permissions are set, and only then takes it down from the old one, so the new channel is never empty; a replacement for a deleted channel gets it too, and where no close ever posted one, nothing is posted. If it cannot be posted, the reply says so and the notice stays in the old channel, for the next `/signup open` to take down, or, where that channel is gone from the server, says that no notice stands to take down; if it cannot be taken down from the old channel, the reply names it with its link, to delete by hand, and the log channel records the failure. If the signup channel is deleted from the server mid-season, `/signup channel` still replaces it, even once the season's configuration is confirmed and even while the queue is stopped; it is refused as usual while the stored channel is still there.

**The two roles are your league's, not this module's**, and are set in the [core guide](configuring-the-core-bot.md#step-1--tell-the-bot-who-is-in-charge). Here is what signups do with them. **The base role** is who the signups are for: it decides who can see the channel, and it is the role that gets pinged when you open the window. Change it and the bot moves the channel's permissions to the new role. **The driver role** is the reward: the bot grants it the moment you approve a driver, so it is the badge that says someone is through the door. That means the bot has to be able to grant it — its own role must sit above the driver role in your server's role list, and it needs **Manage Roles** — and `/bot driver-role` refuses one it cannot. If either role is later deleted from the server, you can replace it even mid-season; the core guide says how.

> **Use a channel of its own, and nothing else.** Setting the signup channel replaces every permission override on it, and moving the signup channel elsewhere strips the old one bare on the way out. Any permissions you had set up by hand go with them, with one exception: where the bot held **Mention @everyone, @here and All Roles** on the new channel, it keeps it, so granting it on the signup channel alone is enough for the ping.

> **The signup channel cannot be your bot command channel.** The bot refuses outright. They are doing opposite jobs — one is for drivers who may not type, the other is for admins who must.

**These three block a season.** While the signup module is on, `/season config-review` withholds its button until the channel and both roles are set, the channel is still on the server and the bot holds what it needs there (View Channel, Send Messages, Manage Channel and Manage Permissions, and Mention @everyone, @here and All Roles where the base role does not allow anyone to mention it), and names the ones that are missing, with, for the mention, the other way out of letting anyone mention the base role. `/season placements-review` withholds Approve for the same channel faults, and the approval refuses them again when it runs. Once the configuration is confirmed, a channel missing permissions is put right by giving the bot them; `/signup channel` replaces only a channel deleted from the server. If you are not going to use signups this season, turn the module off rather than leaving it half-configured.

---

## Step 3 — Decide what the wizard asks

Two settings, each a toggle with no parameters. Run the command and it flips.

| Command | What it sets | Starts as |
|---|---|---|
| `/signup time-type` | Whether lap times are called Time Trial or Short Qualification | Time Trial |
| `/signup time-image` | Whether a screenshot must be attached to each lap time | On |

Whether drivers are asked their nationality is not set here: it is the image module's nationality switch, `/images config nationality-toggle`, on by default and for every league whether or not the signup module is on. With it off the wizard starts at the platform, and with it on the wizard asks the nationality first. See [Configuring the image module](configuring-the-image-module.md). The time type is only a label — it changes what the questionnaire calls the lap times and nothing else, so pick whichever matches how you actually asked drivers to set them.

```
/signup config view
```

That reads all of it back — channel, both roles, whether the window is open, the two settings above, and the nationality switch. It is the only signup command that still works while the module is switched off, which makes it a good way to check what you had before you turn it back on, the channel included: it is still shown while the module is off, though the module is not holding it then.

> **Every driver of a season is asked the same questions.** These settings, like everything in steps 2 and 3, are fixed from the moment the season's configuration is confirmed until it ends; the time slots of step 4 are fixed a little later, when signups first open. The bot keeps a copy of both with the season — so a signup read back a season later still shows what it was asked under.

---

## Step 4 — Set the availability slots

```
/signup time-slot add day:Tuesday time:20:00
/signup time-slot list
/signup time-slot remove slot_id:2
```

A slot is a day of the week and a time. Add one for each race slot you might use, and drivers will pick the ones they can make. You can have up to 25, and you need at least one — the window will not open without.

Times go in as `20:00` or as `8:00pm`; both work. The list numbers them in day-and-time order, Monday first, and shows them like `#1 — Tuesday 20:00 UTC`.

**Every slot is UTC.** There is no timezone setting anywhere in the module, and the bot writes "UTC" after every time whatever you meant. If your league runs on local time, work out the UTC equivalent before you type it.

**The numbers move, and that is fine.** They are positions in the list, not permanent labels. Add a Monday morning slot and everything after it counts up by one; delete `#2` and the old `#3` becomes the new `#2`. What your drivers told you does not move with them — their availability is recorded against the slot itself, so editing the list never changes anyone's answer and the export always marks the times they actually chose. Remove a slot and put it back at the same day and time, and the drivers who chose it are on it again.

**The list is fixed once the season's signups first open.** Until then you can add and remove slots, even after the season's configuration is confirmed, so a slot you forgot can still go in before you run `/signup open`. From that first opening until the season ends the list stays as it is, while signups are closed too.

**Every other setting in this guide is fixed earlier, once the season's configuration is confirmed** — the channel, both roles, time type and time image, and turning the module on or off. The image module's nationality switch is fixed for the same span. They work while no season is active, or while the season is in configuration, and are refused from confirmation until that season ends: the season's signups are made under them. The one exception is a signup channel deleted from the server, which `/signup channel` replaces at any time. Get them right before you run `/season config-review`.

---

## Step 5 — Confirm the season's configuration

```
/season setup game_edition:25
/season config-review
```

The window opens for a season, so a season has to be started and its configuration confirmed first. That is core setup, covered in [the core guide](configuring-the-core-bot.md#step-6--confirm-the-configuration); what matters here is that confirming it fixes every setting in steps 1 to 3, the time slots staying open to change until step 6, and that the season then **waits for its signup window**.

---

## Step 6 — Open the window

```
/signup open
/signup open track_ids:1 3 12
/signup open track_ids:1 3 12 close_time:2026-09-01T20:00:00
```

Both parameters are optional.

**`track_ids`** is the list of circuits you want a lap time for. `/track list` shows the IDs. Give three tracks and every driver is asked for three times, one per track, and their total is what seeds them later. Give none and the lap time questions are skipped entirely.

**`close_time`** shuts the window automatically. It is UTC, in the format `2026-09-01T20:00:00`, and it must be in the future.

**The window belongs to a season.** You can open it once the season's configuration is confirmed and it is waiting for its signup window, or mid-season while it is ongoing with no placements left to confirm. Opening it moves the season on — to signups, or mid-season to ongoing, signups.

**The Sign Up button goes up before the "signups closed" notice comes down**, so the channel always shows one or the other, and the notice comes down from the channel it was posted in (a signup channel moved while signups are closed carries the notice to the new channel), and the window is recorded open only once the "signups are open" message is up: a post Discord refuses stops the queue with signups still closed. The bot needs **View Channel** and **Send Messages** in the signup channel to post it, and, where your base role does not allow anyone to mention it, **Mention @everyone, @here and All Roles** there so that the ping notifies; without them the command is refused, naming what is missing and, for the mention, both ways out (give the bot it, or let anyone mention the base role), signups stay closed and the closed notice stays where it is.

The bot checks things in order and stops at the first problem: the module must be configured, the window must not already be open, the season must be waiting or ongoing, all three of channel and roles must be set — with both roles still on the server and the driver role one the bot can grant, every fault among these named together — there must be at least one slot, the close time must parse and be in the future, and every track ID must exist.

> **A test-mode season opens its window as any other does**, but only fake drivers sign up in it: the Sign Up button refuses a real member while the server is in test mode, and a league admin starts a fake driver's signup with `/signup start`. Test mode is set in configuration and switched off when the season ends; see Step 10.

When it goes through, the bot posts a plain **Driver Signups Are Open!** message in your signup channel listing your slots, the tracks, the time type, whether a screenshot is needed, whether nationality is asked, and the auto-close time if you set one and it is still to come. It ends with your base role's mention and *click below to sign up!*, with the **Sign Up** button underneath, and the mention pings the role's holders: it is plain text because Discord notifies no mention inside an embed. A long list of slots and tracks can run past what one message holds, 2,000 characters, and then the message goes in as several, in order, with the mention and the button on the last. A close takes all of them down together. If Discord refuses one part after the others are up, the queue stops as for any post and the parts already up are taken down at once, and Retry posts the whole message again. Should Discord refuse to delete one of them too, Retry removes it first, and Discard names it for you to delete by hand.

> **A close time is not a commitment.** Set one here if you like, or leave `close_time` off and add it later with `/signup close-time add`. Either way you can move it with `/signup close-time modify` or clear it outright with `/signup close-time cancel` — Step 8 covers both. Mistyping the day or the year costs you one command, not your configuration.

> **No tracks means no seeding.** Open the window without `track_ids` and nobody submits a lap time, so every approved driver has no total to sort on and the queue falls back to the order they sent their signups in. That is fine if you never intended to rank by pace — just know that the seed numbers then mean nothing.

**Every signup is kept.** Each belongs to the season and the window it came through, with the tracks that window asked for and its close time, and nothing overwrites it — not a second window, and not the next season. A season deleted with `/season abort`, or cancelled with `/season cancel` before it is raced, takes its signups with it; a completed season, or one cancelled once it was raced, keeps them.

---

## Step 7 — Approve the drivers who come in

You do not have to do anything to keep the window running. Drivers press the button, the bot makes them a private channel called after their name, and it asks them up to nine questions, in this order.

| # | Question | Answered by | Skipped when |
|---|---|---|---|
| 1 | Nationality | Typing | The image module's nationality switch is off |
| 2 | Platform | Buttons — Steam, EA, Xbox, PlayStation | — |
| 3 | Platform ID | Typing | — |
| 4 | Availability | Picking time slots from one menu | — |
| 5 | Full-Time or Reserve, asked whether or not you run with reserves | Buttons | — |
| 6 | Up to three preferred teams, ranked | Buttons, one per team, each showing the team's full name, in alphabetical order | The driver chose Reserve |
| 7 | Preferred teammate | Picking a member, or a No Preference button | — |
| 8 | A lap time per track | Typing, plus a screenshot if required | You opened with no tracks |
| 9 | Notes, 50 characters | Typing, or a No Notes button | — |

The bot numbers the questions a driver is asked without a gap, so a driver who skips one sees lower numbers from there on than the table's. The team picks share one number, and so do the lap times. A question asked again for a correction shows no number.

Question 6 offers your team list, so **add your teams before you confirm the season's configuration** — the list is fixed from then until the season ends, and drivers would otherwise be given nothing to choose from. Teams are core setup — see [the core guide](configuring-the-core-bot.md#step-3--build-your-team-list).

**Lap times are written exactly.** A driver types each one as `1:23.456` — a dot and exactly three digits after it. `1:23:456` or `1:23.4` is refused and the time asked for again, so a seed is never built on a guess. It is the form your results pastes use too.

**Question 4 is a pick from one menu**, *Pick your time slots*, which lists your time slots by day and time in chronological order, without their numbers. The driver picks one or more, up to all of them, and the pick is taken as the menu closes: there is no Confirm button. A message typed at the question is refused, asking for a pick. A correction asks the same way, and under test mode you pick a fake driver's from the same menu.

**Question 7 is a pick from your server's members**, so you never have to match a typed name to a person. The driver picks with Discord's member picker, or presses **No Preference**. Only a member holding your base role can be picked, and never the driver themself: a pick of anyone else, or of somebody who has left, is refused privately, saying why, with one line in the log channel, and they pick again. What you read on the review panel and in `/signup unassigned list` is the member's display name and username as they stood, such as *Liam (liam44)*, which pings nobody and still reads after they leave. Both show it in code, as it is written. The driver cannot type while this question, or one answered by buttons or the availability menu, stands; a name typed all the same, as a server administrator can, is refused. A correction asks the same way. A fake driver is no member of the server, so under test mode you type its teammate.

**Typed answers cannot ping anybody.** A platform ID or note holding a role mention, `@everyone` or `@here` is refused and asked again. Emoji and formatting in those answers are kept. A fake driver's typed teammate is held to the same. The review panel notifies only the driver whose signup it is, whatever it quotes.

When a driver finishes, the bot posts a **Signup Review** panel in their channel summarising every answer, tells them to wait for an admin, and gives you three buttons. A reserve's preferred teams read *Not collected* there, as they are never asked for them; a full-time driver who chose none reads *No Preference*.

**Approve** grants the driver role, adds up their lap times, and moves them to Unassigned. The nationality they gave becomes theirs, replacing one they held, and one who gave none keeps the one they hold; the log's Approved line says where it changed. They are now in the queue for step 9.

**Request Changes** sends them back for one field. You type a reason, then pick which of the answers their signup asked they should redo, and only that question is asked again. When they answer, they come straight back to you. The one exception is **Driver Type**: a reserve who answers Full-Time Driver is asked for their preferred teams next, and comes back to you after them. A full-time driver corrected to reserve loses their preferred teams, and is asked for them again if corrected back; the same driver type given again asks nothing more and keeps them.

**Reject** ends it. They are told, with your reason, and are back to Not Signed Up.

Anyone holding the manager role or the league admin role can press these. A driver who is no league manager cannot — they can read the channel, so the buttons check who is pressing. Every refusal of a press, and each press that asks for a reason, is recorded in the log channel.

**Only the latest review panel acts.** A fresh panel is posted after a correction is submitted or its five minutes lapse, and the earlier panel's buttons come off. Where Discord would not take them off, a press on the earlier panel is refused and recorded, with *"This review panel has been replaced by a newer one below. Nothing was changed."*: use the buttons on the panel below it. An approval pressed there before the fresh panel landed, or a reason typed after it, is refused in the same words.

**Approve stands even where the driver role cannot be given** — a role missing, the driver gone from the server, Discord refusing. You are told in the reply, and the Approved line in the log says so; give the role by hand.

> **Your next message in that channel becomes the reason, and it must come within five minutes.** After pressing Reject or Request Changes, the very next thing you type there is taken as the reason and deleted. Do not press the button and then start chatting to the driver — say your piece first, then press. If no reason arrives in five minutes you are told that nothing was rejected (or that no changes were requested); the signup still awaits review, the lapse is recorded in the log channel, and you press the button again. **A restart drops the wait** without a record, so press again after one. A reason that arrives after the signup has moved on — you or another manager approved it, or the driver withdrew — is refused and the driver keeps their state. A reason that lapses after the signup moved on is reported as that, not as the signup still awaiting review.

> **You have five minutes to choose which field to correct.** Press Request Changes, type the reason, and a row of buttons appears, one for each field their signup asked: Nationality only where nationality was asked when they started, Lap Times only where the window has signup tracks, and Preferred Teams only for a full-time driver. Leave it too long and the driver goes back to waiting for approval as though nothing happened. Start again. Once you choose, or the five minutes lapse, that row of buttons comes off the message; where Discord refuses, one line in the log channel says so and the driver is still asked again.
>
> **You get pinged when that happens, in the driver's channel.** The bot names the driver, says the five minutes lapsed, and mentions you — so a window you walked away from comes back to you rather than going quiet. The driver reads that channel and will see the review has returned to you.
>
> **A restart sends them back too, whatever time was left.** If the bot restarts while the field buttons are up, the driver returns to waiting for approval immediately and you are pinged the same way, with the message saying the bot restarted. The five minutes cannot run while the bot is down, and you are no longer sat there choosing — so the window is closed rather than left open for a press that would never come. Press Request Changes again when you are ready.

**A signup stuck in progress is ended with `/signup cancel`.** A driver who stopped answering holds their place, and blocks placements while they are awaiting review or correcting, for up to 24 hours unless they withdraw. Run `/signup cancel user:@Driver` and give the reason in the form that opens, or leave it empty: the signup ends at once, the driver is Not Signed Up and may sign up again while signups are open, and their channel is told you cancelled it, with the reason, and deleted 24 hours later. It works on a driver filling in the wizard, awaiting review, awaiting a correction choice or re-entering a correction. Nothing is changed, and you are told why, for a driver with no signup under way, one already approved (turn an Unassigned driver down with `/driver reject`) or while a manager has pressed Reject or Request Changes and is still to type the reason; run it again once the reason is given or has lapsed. Approve, Reject, Request Changes, the choice of a field, a withdrawal and a cancellation are each recorded in the log channel and as an audit entry.

A driver who goes quiet for 24 hours at any question has their signup cancelled automatically, recorded in the log channel (also where a restart finds the time passed, for a signup still under way; one already ended is left alone), and their channel is tidied away 24 hours after that (a refused closing notice stops the queue first, as the note on the three endings below says). Every finished signup channel goes the same way, whether it ended in approval, rejection or a timeout. Where a season's end, or the finishing of a close a stop cut off, comes to tell a driver whose signup has ended and finds no signup channel left, the driver is passed over and named as such. A driver who leaves the server has their signup cancelled and their channel deleted as soon as the queue reaches it, and the bot notes it in the log channel; while the queue is stopped, the channel stands until it clears. A driver whose signup channel is deleted by hand while their signup is under way, or is gone when their review panel is due (they submitted, or a correction's five minutes lapsed), has their signup ended the same way, the log channel saying whether it was deleted, found deleted when the bot restarted, or gone at the panel: nothing is posted, the log channel names the driver and the channel, and they may press Sign Up again while signups are open. This ending cannot be discarded, and neither can the posting of a driver's review panel, the lapse and the choice of a correction, the timers that end a signup left unanswered, saving a submitted signup or ending one (the two exceptions are the first 24 hours set for a new signup, and the ending of a signup whose driver has left the server): an unsettled signup stops the season's placements being confirmed, so press Retry. If the stop notice says the league's server could not be found, or that the channel could not be looked for, press Retry once Discord answers; the stop is on the job posting the lapse's notice, which stops the league's queue, or on the job posting the review panel, which stops that driver's lane alone.

**Answers wait their turn on the queue.** A driver's typed answer is marked with ⏳ at once; the bot saves it and asks the next question, or gives its refusal, when its turn comes. A second message typed while the first waits is deleted at once, with a note that the earlier one is still waiting and this one was not taken. Every press of a wizard button, and every pick of time slots or of a teammate, is acknowledged to the driver privately as under way. Each driver's answers run on a lane of their own, so a post Discord refuses stops that driver alone, until it is tried again, by you or by the bot, or a league admin discards it. The stop notice names their channel and pings your admins unless another conversation's stop notice already stands; no other driver and no league job waits on it. What the driver hands the league, such as the signup sent to you for review, waits on the league's queue, and the driver sees only the ⏳ meanwhile. A driver's last answer still waiting when you close the window is overtaken by the close, which returns the driver as it returns the others. A review panel too long for one message is posted in parts, its Approve, Request Changes and Reject buttons on the last; a driver who withdraws while theirs is still waiting to be posted has it dropped. Creating and deleting a signup channel are jobs too: pressing Sign Up checks that the bot has the permission and room first and refuses the driver, naming the cause, where it has not.

There are no reminders. The bot never chases a driver who has not signed up, and never re-posts the button.

---

## Step 8 — Close the window

```
/signup close
```

If nobody is mid-signup it closes immediately. Otherwise you get a confirmation with **🔒 Close signups** and **Keep it** buttons. It lists the drivers still going, each with a link to their signup channel, in two groups, naming at most ten in each and counting the rest:

- **Drivers still filling in the form** are returned to Not Signed Up by the close, and would have to start again. If you want them in, follow their links and nudge them to finish before you close.
- **Drivers awaiting your approval or a correction** keep their place. You can still approve, reject or ask them for changes once the window has closed.

If only the second group is waiting, the confirmation says nobody will lose their signup. The confirmation closes in place, with no buttons, whichever way it ends: "✅ Confirmed. The outcome follows.", "↩️ Kept. Nothing was done from this confirmation." or "⏱️ This confirmation lapsed. Nothing was done from it. Run `/signup close` again if it is still needed." Neither says whether signups are open, which may have changed meanwhile. Only you, who ran the command, may answer it. After you confirm, the reply says how many drivers were returned to Not Signed Up. **Closing checks the window again**: if signups have since closed, were reopened, or had a close time still to come armed, it is refused and closes nothing — run `/signup close` again. Every step of the close is a job on the queue: if one fails, the queue stops with a notice in the log channel naming it, and nothing behind it runs until it is tried again, by you or by the bot, or a league admin discards it. A close the queue is carrying out is finished when the bot starts again. A job you discard is named in the reply and the log line: a driver not returned keeps their signup and channel as they were; a driver not told still has their channel locked and deleted a day later; if the window was not recorded closed, the reply says signups were not closed and to run the command again; that works at once even where the close you discarded was the automatic one, its close time having passed. Signups stay open meanwhile with no Sign Up button, since closing took it down first. A channel that could not be locked after its notice went out stays open to typing until it deletes itself a day on, or you delete it by hand sooner; one that could not be set for deletion is yours to delete by hand, and so is a Sign Up button that was not removed.

**If you set a close time, clear it first.** `/signup close` refuses while one is armed and still to come, names the time it is waiting for, and sends you here:

```
/signup close-time cancel
/signup close
```

Closing ahead of the time you set is two steps on purpose — the first is hard to do by accident. If you only want to move the deadline rather than close now, use `/signup close-time modify` with the new time and leave the window running. A close time that has already passed does not count: `/signup close` closes at once, `/signup close-time add` replaces it and `modify` is refused as nothing set. The bot still closes the window at that time, or at a start that finds it passed, so use `/signup close-time cancel` to keep signups open past it.

**If the season is ending, leave the window to it.** While the season's completion, cancellation or abort, or its wind-down once every division is done, is on the queue — waiting, running or stopped — `/signup close` is refused at once, before any confirmation, and so is a **🔒 Close signups** you press once it is. The refusal names the season's job: that change closes signups itself, so if it has stopped, press Retry or Discard on its notice in the log channel rather than closing by hand. A close time falling meanwhile closes nothing either, and no close moves the season on. A wind-down the bot asks when a division finishes, while another is still racing, does not count: it will be dropped, and your close goes ahead.

Closing deletes the Sign Up button from the channel it was posted in, even where you have moved the signup channel since, posts a **Signups are now closed** notice in the signup channel as it now stands, and tells anyone still filling in the questionnaire that it is over.

**Closing moves the season on**, whether you close it or its close time does. Before the season has started, it moves to placements, where you build divisions and place drivers. Mid-season, it moves to placements for the new drivers where anyone is still Unassigned, awaiting approval or mid-correction, and straight back to ongoing where nobody is.

> **A mid-season window ends with the season's last division.** Once every division is finished or cancelled there is no round left to place anyone into: the window is closed for you, and every driver still waiting — unplaced, unconfirmed, awaiting approval or mid-correction — is turned down and returns to Not Signed Up.

> **Closing is not a deadline for your own review.** Request Changes still works after the window has shut, so a driver you send back then behaves exactly as they would have before it — including the five-minute field window and the ping if you leave it.

> **The confirmation expires after five minutes.** Leave the dialog sitting and it closes in place, saying it lapsed, that nothing was done from it and to run the command again if it is still needed, with no buttons; the lapse is recorded in the log channel in the same terms. **Keep it** is recorded the same way, and so is a confirmation left open when the bot stops, at the next start.

> **A close the bot's stop cuts off is finished on the change queue.** If the bot stops part-way through a close, it carries on from the first step not done as it starts again: each driver it returned and had not yet told is told once and their channel closed. A driver who has signed up again since is left alone, and so is a season whose end or wind-down is in hand on the queue. A notice Discord refuses then stops the queue until it is retried or discarded, as any job does.

> **A close nobody runs is recorded too.** At its close time, after a restart that found the time passed, at a season's end and when every division is done, the log channel gets one line naming no member, with the drivers returned and any failed step.

A Sign Up button the close could not delete starts nothing: pressed after the window closed, it is refused as *Signups are closed*.

---

## Step 9 — Seed and place your drivers

```
/signup unassigned list
/signup unassigned export
```

Both read the season's signups: every driver still to be settled — Unassigned, awaiting approval, or correcting their signup — with what they entered this season. `list` shows the queue privately, to you alone: seed number, name, platform, driver type, lap total, availability, preferred teams and teammate, and any notes. `export` sends a CSV you can open in a spreadsheet, also privately — one row per driver, one column per time slot marked `X` where they said they were free, plus their three team preferences and platform details. Drivers still in review come last in both, marked *Awaiting approval* or *Correcting* in `list` in place of a seed, and with the seed left blank in the CSV.

Use `list` for a glance — checking one driver, or sanity-checking a division you have just filled — and the CSV for a full pass over the field. `list` names every slot a driver picked, so it answers "can this driver make Tuesday?" on its own; the CSV lays the whole field out as a grid, which is what you want when you are building divisions around the times rather than asking after one person.

> **The CSV is not quite everything `list` shows.** The preferred teammate and the notes are missing from it. If either matters to how you place people, read them off `list` — the export will not carry them.

Seeding adds up the lap times a driver submitted; the lowest total is seed 1. Drivers with no time recorded sort to the bottom, and ties go to whoever **submitted** first — the moment they sent the form in, not the moment you approved it.

> **A driver's total is worked out once, when you approve them, and never again.** There is no way to send an approved driver back for changes, and no command to re-time them. If someone's lap time is wrong, catch it on the review panel with **Request Changes** before you approve.

Then settle every one of them:

```
/driver assign user:@Alice division:1 team:ECH
/driver unassign user:@Alice division:1
/driver reject user:@Bob
```

`division` takes either the tier number or the division name; `team` takes the team's **shorthand**, which the command suggests as you type. These work only while the season is **in placements**, or mid-season while the drivers of a closed window are placed — the divisions have to exist first, and building them is core setup; see [Setting up the bot for your league](configuring-the-core-bot.md#step-8--build-the-season).

**Every signup must be settled before placements are confirmed.** Place each Unassigned driver with `/driver assign`, or turn them down with `/driver reject`, which returns them to Not Signed Up, takes the driver role back and withdraws the approval of their signup; the signup itself stays with the season. A signup still in review is settled from its review panel. An approved driver who has left the server cannot be placed: turn them down with `/driver reject account:<@ID>`, typing the ID that `/signup unassigned list` shows beside their name. The placements review says which have left. `/season placements-review` names anyone left, and withholds its button until nobody is.

A driver can hold one seat per division, and a team runs out of seats. The Reserve team is the exception: it has room for everyone, though it takes nobody while it has no role, which is how a league runs without reserves.

`/driver assign` is refused for a real driver while test mode is active — a real driver is never seated under test. A fake driver is created by `/test-mode roster add`, signs up, and is placed here once approved, and every `/driver` command acts on it, named by mention; see [Testing with test mode](test-mode.md).

**Nothing is granted or posted when you assign.** A placement stands outside the championship until placements are confirmed from `/season placements-review`: that is when every placed driver is granted their division and team roles, and every lineup is posted. Until then `/driver unassign` takes a placement back without trace, returning the driver to the queue. The driver role is not part of this — it is granted when you approve the signup.

**Once placements are confirmed, the lineup changes differently.** `/driver move` moves a driver to another team or division, `/driver release` takes them out of one division while they keep their others, and `/driver sack` removes them from the season. Each takes effect at once, roles and lineup included. Sacking deletes nobody: a sacked driver may sign up again in a later window.

The lineup channel is set per division with `/division lineup-channel` — see step 9 of the [core guide](configuring-the-core-bot.md). Confirming placements refuses a division without one, or whose lineup channel has since been deleted from the server — mid-season too, since the confirmation posts the lineup of every division a new driver joins.

---

## Step 10 — Try it without real drivers

You will want to see the wizard before your league does. Test mode lets you create fake drivers and walk the flow without waiting on anybody — see [Test mode](test-mode.md).

**While test mode is on, nobody real can sign up or be placed.** A league admin starts each fake driver's signup with `/signup start` and answers its wizard in its channel, any league admin being allowed to, and approves it as any signup. How a season is put in test mode and what ending it does are in [Test mode](test-mode.md).

The one thing you cannot fake is a real member pressing the button, so it is worth asking one other member to run a signup through end to end before you announce it, with test mode off.

---

## What your drivers see

**One announcement**, pinging the base role, listing the slots and tracks and what will be asked of them, with a **Sign Up** button underneath.

**A channel of their own** once they press it, made as soon as the change queue reaches it, named after them, visible to them and your admins and nobody else. Up to nine questions, one at a time, some answered by typing, some by pressing buttons, their availability by picking from a menu and their preferred teammate by picking a member. A red **Cancel Signup** button is on every question, and it is the only way they can back out or start again — there is no edit. A question they have answered, by a button, a menu or by typing, keeps only that button, so the other choices cannot be pressed again; if Discord will not take them down, the answer stands, one line in the log channel says so, and the next question is asked.

**A summary and a wait.** When they finish, everything they entered is read back to them with a note to wait for an admin to check it.

**One of three endings.** Approved, and they get the driver role and are told so. Sent back for one answer, with your reason (a reserve who answers Full-Time Driver is asked their preferred teams too). Or rejected, with your reason. In every case the channel disappears a day later. If Discord refuses the closing notice, that driver's lane alone stops, with Retry and Discard on the stop notice, and the channel is neither locked nor set for deletion until the notice is tried again, by you or by the bot, or a league admin discards it; discarding it leaves the channel locked and set for deletion without the notice, named in the log channel. Whichever way it ends, every button and menu the bot left in their channel comes off as the channel is locked: Cancel Signup on each question, the review panel and a correction's choices. Where Discord refuses some, one line in the log channel names the channel and the closing goes on; a press of one left is refused. A fresh review panel after a correction, or when its five minutes lapse, takes the earlier panel's buttons down the same way.

**A lineup post**, once placements are confirmed, in whichever channel that division uses.

**The same button next season.** When a season ends they return to Not Signed Up, lose the driver role, and sign up again for the next one.

They never see the queue, their seed, or anyone else's lap times.

---

## What you cannot change

Worth knowing so you do not go looking for the setting.

| What | Why not |
|---|---|
| The nine questions, their wording or their order | Fixed. The only choice you have is whether the nationality question appears at all, which the image module's nationality switch decides, and whether the lap time questions do |
| The platform list | Steam, EA, Xbox and PlayStation |
| Three preferred teams | Fixed at three, ranked |
| The 50-character limit on notes | Fixed |
| Slot times being UTC | There is no timezone setting anywhere in the module |
| The 24-hour silence limit, and the 24-hour wait before a channel is deleted | Fixed |
| The five-minute limit on picking a field to correct | Fixed |
| Reminders to drivers who have not signed up | There are none, and no way to re-post the button other than closing and opening again |
| Keeping drivers' lap time screenshots | The bot checks one is attached and never stores it. Save any you want to keep before the channel goes |
| Sending an approved driver back for corrections | There is no route back. Corrections happen before approval or not at all |
| Running two signup windows at once | One window is open at a time. A season may run several in turn — one before it starts and any number mid-season — and every signup from each is kept |
| Signing up once for every season | Drivers sign up for each season. When one ends, every driver returns to Not Signed Up |

---

## Checklist before a season

Worth running through before you confirm the season's configuration, which fixes everything on it but the slots.

- [ ] `/module enable signup` has been run
- [ ] Both privileged intents are on, Message Content especially
- [ ] The signup channel is a channel of its own, not one with permissions you care about
- [ ] The base role and the driver role are both set, and are two different roles — one is who may sign up, the other is who got through
- [ ] The bot's own role sits above the driver role in your server's role list, so it can grant it
- [ ] Your teams are added, so the preferred-team question has something to offer
- [ ] Every slot you might race in is on the list, in UTC, and you are happy with it — because the list is fixed once the season's signups first open
- [ ] You have decided about lap times, and have the track IDs to hand if you want them
- [ ] `/signup config view` shows what you expect
- [ ] `close_time` is the date you meant, if you are setting one — `/signup close-time modify` moves it later if not
- [ ] Once the window closes: each division has every channel it posts to, and every signup is settled before you confirm placements

---

## If something looks wrong

| What you see | Usually means |
|---|---|
| Every `/signup` command refused | You are outside the interaction channel, or you hold neither the manager role nor the league admin role. Discord's Administrator permission does not get you past either |
| `/signup open` refused | Something in the chain is missing — the channel, one of the roles, or any time slot at all — or the season is not waiting for a window: its configuration is unconfirmed, or it is mid-way through placements. The reply names it |
| `/signup open` refused, naming a role no longer on the server | That role was deleted. Replace it with `/bot base-role` or `/bot driver-role` — allowed mid-season for a deleted role — and the bot gives the new one to every driver |
| `/signup open` refused, saying the driver role sits above the bot's | Move the bot's own role above the driver role in your server's role list, then open again |
| `/signup open` refused, saying the bot needs View Channel and Send Messages | Discord would not let the bot post the Sign Up button. Grant those two in the signup channel and open again — signups are still closed, and the closed notice is still up |
| `/signup open` refused, saying the bot cannot ping the base role | Your base role does not allow anyone to mention it and the bot lacks Mention @everyone, @here and All Roles in the signup channel, so nobody would be told signups are open. Give the bot that permission there, or let anyone mention the base role, and open again |
| `/signup channel` refused, saying the bot is missing permissions it needs in the channel, or needs Manage Channel and Manage Permissions | Grant the bot the permissions named on that channel (View Channel, Send Messages, Manage Channel and Manage Permissions, and Mention @everyone, @here and All Roles where your base role does not allow anyone to mention it, the refusal then offering to let anyone mention the base role instead). The bot also needs Manage Channel and Manage Permissions on the old signup channel it is clearing. If the command failed because the server is not to hand, run it again. If the reply says the channel is saved but its permissions were not set, or that the old channel could not be cleared, put them right by hand |
| `/season config-review` offers no button | The signup module is on but missing its channel or a role, a role has been deleted, or the bot cannot grant the driver role. The review names which |
| `/season placements-review` offers no button, naming drivers | Those signups are unsettled. Place or reject each driver, or finish reviewing their signup |
| The preferred-team question offers nothing but "No Preference" | No teams have been added yet |
| `/signup close` refused, naming an auto-close time | You set a `close_time` that is still to come. Run `/signup close-time cancel`, then `/signup close` again — or `/signup close-time modify` if you only want to move the deadline |
| Drivers you expected to be dropped by a close are still there | Closing only drops drivers still filling the form in, as the confirmation said. Anyone waiting on you keeps their place — approve or reject them |
| `/signup time-slot add` or `remove` refused, naming a season | That season's signups have opened, so its time slots are fixed until it ends |
| Another signup setting refused, naming a season | That season's configuration is confirmed, so its signup settings are fixed until it ends |
| Your channel, time slots and settings came back after re-enabling the module | As intended: disabling keeps them, and takes only Send Messages off the manager role and the league admin role on the channel, which enabling puts back. If the reply says the channel is gone or was taken by another setting, set it again with `/signup channel` |
| `/module enable signup` refused, saying kept channels are missing permissions the bot needs | The signup channel lacks View Channel, Send Messages, Manage Channel or Manage Permissions for the bot, often through its category, or Mention @everyone, @here and All Roles where your base role does not allow anyone to mention it. Give the bot them there (for the mention, letting anyone mention the base role does as well), delete the channel, or give it to another setting, then enable again; signup stays off meanwhile |
| The reply or the log says permissions the bot put on the signup channel were left there | Discord would not let the bot take them back, or take Send Messages off the two league roles at switch-off. Run `/module enable signup` again, or remove them on that channel by hand |
| Pressing a correction choice says the correction request has ended | The five minutes lapsed, another choice was made, or the signup was approved or rejected meanwhile, or the button is left from an earlier request (use the newest row of buttons, if one stands). Nothing was changed. Check the driver's state: a driver back in approval needs Request Changes pressed again |
| A driver's signup is stuck and they will not answer or withdraw | Run `/signup cancel user:@Driver`. It is refused if a manager has pressed Reject or Request Changes and not yet typed the reason, if the driver is already approved, or has no signup under way; the reply says which |
| A driver went back to waiting for approval on their own | The five-minute field window lapsed, or the bot restarted while it was open. The ping in their channel says which. Press **Request Changes** again |
| Roles not granted after `/driver assign` | Placements are not confirmed yet. They are all granted when you confirm them from `/season placements-review` |
| A driver cannot sign up, saying they are already approved | They are still Unassigned or placed this season. They sign up again once the season ends |
| No lineup posted after an assignment | Lineups are posted when placements are confirmed, not when a driver is assigned |
| Seeds that look meaningless | The window was opened with no tracks, so there are no lap times to sort on |

---

## Commands

Every command is run in the bot's usual command channel, with the module on. `/signup config view` alone still answers while it is off.

| Command | Options | Who | What it does |
|---|---|---|---|
| `/signup channel` | `channel` | League manager | Sets the signup channel and who may see it. Can be changed only until the season's configuration is confirmed, unless the channel has been deleted |
| `/signup config view` | — | League manager | Shows the module's settings and the league's two roles, to you alone |
| `/signup time-type` | — | League manager | Switches what the lap times are called, between Time Trial and Short Qualification. Can be changed only until the season's configuration is confirmed |
| `/signup time-image` | — | League manager | Switches whether each lap time needs a screenshot. Can be changed only until the season's configuration is confirmed |
| `/signup time-slot add` | `day`, `time` | League manager | Adds a time slot, in UTC. `time` is written `20:00` or `8:00pm`. Can be used only until the season's signups first open |
| `/signup time-slot remove` | `slot_id` | League manager | Removes a time slot, by the number `/signup time-slot list` shows beside it. Can be used only until the season's signups first open |
| `/signup time-slot list` | — | League manager | Lists the time slots, numbered in day-and-time order |
| `/signup open` | `track_ids` (optional), `close_time` (optional) | League manager | Opens signups. `track_ids` are the circuits you want a lap time for, by their numbers, separated by spaces or commas. `close_time` closes signups by itself, and is written `2026-09-01T20:00:00`, in UTC unless it names a time zone |
| `/signup close` | — | League manager | Closes signups, asking first where anyone is part-way through |
| `/signup close-time add` | `close_time` | League manager | Sets a close time for signups already open, written as for `/signup open` |
| `/signup close-time modify` | `close_time` | League manager | Replaces a close time still to come |
| `/signup close-time cancel` | — | League manager | Clears the close time, so that signups stay open until you close them |
| `/signup cancel` | `user` | League manager | Ends a driver's signup that is under way, with a reason if you give one |
| `/signup unassigned list` | — | League manager | Shows every driver still to be settled, the approved ones first and fastest first, to you alone |
| `/signup unassigned export` | — | League manager | Sends you the same drivers as a CSV file |

With test mode on, `/signup start` signs a fake driver up: see [Testing with test mode](test-mode.md#synthetic-drivers). `/module enable signup` and `/module disable signup`, which switch the module on and off, are a league admin's: see [Step 1](#step-1--switch-it-on).
