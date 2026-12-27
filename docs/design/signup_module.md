# Signup — why the code is shaped as it is

This file says how the signup module's code is laid out and why: its tables, what a signup belongs
to and the states its wizard passes through, its services, cogs and command group, its changes on
the queue and the two lanes they run on, its timers and start-up, what it posts, how it meets core,
how it fails, and the constraints a later reader might tune away. Every path is under
`src/leaguebot/` unless it says otherwise.

It cites rules rather than restating them. What binds every module is `architecture.md`'s, cited by
its section heading; core's side of a seam is `core.md`'s; what a league sees is the signup
specification's (`docs/wip-specs/signup_module_specification.md`), cited by its rules' IDs,
and the core specification's where a rule is core's. A constraint on one function lives in that
function's docstring, pinned by its test, and is named here only where the shape depends on it.
Where this file and the code disagree about what the code does, the code wins, and the file is
corrected at close-out.

---

## The database

Answers to `architecture.md`, "The database".

### Signup's tables

Signup owns seven tables (`TABLE_OWNER` in `tests/repository/test_architecture_rules.py`), all
declared in `framework/db/migrations/001_baseline.sql`. Every one of them is written, as the bot
runs, on a connection the change queue or a core hook hands in.

| Table | One row is | Held to it by |
|---|---|---|
| `signup_module_config` | the module's configuration: the signup channel, whether the window is open, the Sign Up button's message, every part of the information message and the channel they were posted in, the open window's tracks and close time, and the closed notice's message and its channel | `CHECK (id = 1)` |
| `signup_module_settings` | the two question settings (time type, time image) | `CHECK (id = 1)`; the settings are `NOT NULL` with column defaults |
| `signup_availability_slots` | one time slot a driver may give as available, by day and time | `UNIQUE (day_of_week, time_hhmm)` |
| `signup_windows` | one opening of the window for a season: its tracks, its close time, when it opened and when it closed | `idx_signup_windows_one_open`, a partial unique index on the season where `closed_at IS NULL`: a season has one open window at a time |
| `signup_wizard_records` | one account's wizard: its state, its signup channel, the configuration it started against (`config_snapshot_json`), its draft answers, its last activity, when correction choices were offered (`correction_offered_at`), the message carrying them (`correction_choices_message_id`), the message carrying its latest review panel's buttons (`review_panel_message_id`) and when the hold on its channel runs out (`held_until`) | `discord_user_id UNIQUE` |
| `signup_records` | one completed signup: its season, the window it came through, the account it was made from, its answers, its lap sum (`total_lap_ms`) and whether it is approved | keyed by its id; indexed by account and by season |
| `season_signup_config` | the season's signup configuration: the two settings it was confirmed with, stamped `captured_at`, and its slots as its signups first opened (`slots_json`, empty until then) | keyed by the season |

**The configuration row and the settings row are apart.** The configuration holds the channel and
the window's state, which a close and an opening write, and the settings hold what a manager chose,
which no window touches. The switch-off keeps both ("What disabling keeps", below), and the closed
notice has one record, the configuration's `signup_closed_message_id` with
`signup_closed_message_channel_id` beside it, which the switch-off leaves. The button's record has
the same two, `signup_button_message_id` and `signup_button_message_channel_id`, and beside them
`signup_button_message_ids`, every part of the information message, one or many, in the order posted
(the button's id is the last part's). Each channel is kept as `architecture.md` ("Posting to
Discord", "Every post keeps three things") has it; where none was recorded the present channel is
taken (`standing_posts.posted_in`).

**One open window to a season is the schema's rule**, not a service's: a close time and a close are
written to "the window whose `closed_at` is null", which is only one row because the index refuses a
second (the index's comment; `test_a_second_open_window_is_refused`). The switch-off stamps the open
window closed in its save for the same reason, or the next opening would make a second one
(`signup_off_change`'s `switch_off`).

**The preferred teammate is kept as text.** `preferred_teammate`, in the draft answers and in
`signup_records`, holds what the league reads: a picked member's display name and username as they
stood, "Liam (liam44)", or what was typed for a fake driver. It holds no code marks: `as_written`
adds them where the review panel, the unassigned list and the log line show it. *Rejected:* a mention
or the member's account id, which may read as a bare number once the member has left; and the display
name alone, which two members can share.

### Signup's own column on core's tables

`server_configs.signup_module_enabled`, the module's switch (`OWN_COLUMNS`), as `architecture.md`'s
"Each table is read and written by its owner alone" lets signup and weather keep theirs; `core.md`,
"The modules' own columns on core's tables", says how core keeps off it. One function reads it,
`signup_module_service.signup_enabled_on`, the switch reader signup registers with `ModuleService`
(`register_switch`) and the one read `READS_OF_OWN_COLUMNS` allows. It is written by the switch-on
(`module_switch_settings`) and the switch-off (`signup_off_change`), and nothing else.

The league's base role and driver role are core's (`server_configs.base_role_id`,
`driver_role_id`), read by signup through core's configuration service and never written by it.

### What a signup belongs to

**A signup belongs to an account, a season and a window,** never to a driver profile:
`signup_records` holds `discord_user_id`, `season_id` and `window_id`, and no column names a
profile. The signup that stands for a driver is chosen across every account core holds for them
(`driver_signup_on`, through core's `accounts_of_profile`), in `SIGNUP_PRECEDENCE_SQL`'s order, as
the specification has it [SGN-DAT-011, SGN-DAT-015]. The review, a correction and an approval act instead on
the latest signup of one account (`get_record`, `get_record_on`, `mark_approved_on`,
`set_total_lap_ms_on`); `driver_signup_on`'s docstring says the two choices differ on purpose. An
approval also makes the signup's nationality the driver's, the one writer of that copy outside core
(`core.md`, "The driver profile and its accounts"); the specification says what
that approval does with the answer [SGN-REV-019, SGN-REV-020].
Records are inserted, never overwritten, save that a correction updates the one it was asked of
(`save_record_on`; `SignupRecord`'s docstring).

**A signup outlives the driver who made it, and the account it is kept under may be taken again.**
A signup is kept by account and is never deleted with its driver, only when its season is deleted,
an abort or a cancel before the season is raced included. No path in the bot deletes a fake driver
who has signed up: core's roster refuses to remove one, and no way out of test mode deletes a fake
driver. A database the bot did not write under that refusal may still carry a signup under an
account no driver holds, though, and a new fake driver given that account would show it. Signup
therefore says, on request, which accounts hold any signup record (`signed_up_on`), which core asks
so as to give no such account to a new fake driver and to keep a fake driver who holds one (core
specification, "Fake drivers and rosters"; "The hooks signup signs up to", below). *Rejected:*
deleting the signups with the driver, since the core specification keeps a deleted driver's signups
with the season.

Because no table of signup's refers to `driver_profiles`, a driver deleted or merged leaves signup
with nothing to delete or re-point, and signup signs up to neither `profiles_deleted` nor
`profiles_merged`. A change of a driver's current account moves only the held channel's wizard row
("How modules and core fit together", below).

### The wizard's states

Two state machines carry a signup, and each has one owner. **The driver's status is core's**
(`DriverState`: Pending Signup Completion, Pending Admin Approval, Awaiting Correction Parameter,
Pending Driver Correction, and the states either side), moved only through core's state machine
(`DriverService.transition_on`, and `write_transition`, which a close's `return_drivers` uses),
which refuses a move it does not allow (`InvalidDriverTransition`, caught
by name and read as the driver having moved on). **The wizard's state is signup's**
(`WizardState`): `UNENGAGED`, or one of the nine `COLLECTING_*` steps the wizard asks in turn.

| Driver's status | Wizard row |
|---|---|
| Pending Signup Completion | a `COLLECTING_*` state, the 24 hours counted from `last_activity_at` |
| Pending Admin Approval | `UNENGAGED`, the review panel standing in the channel |
| Awaiting Correction Parameter | `UNENGAGED`; once the choices are posted, `correction_offered_at` their moment and `correction_choices_message_id` their message, both empty until then |
| Pending Driver Correction | the `COLLECTING_*` state of the answer being re-collected, or of the preferred teams where a reserve has just been corrected to full-time |
| any, once the signup has ended | `UNENGAGED`, the row kept while its channel is held, `held_until` the end of the hold |

The wizard is `UNENGAGED` while it waits on a manager, so a restart's sweep never expires a signup
in review (`end_wizard_on`'s docstring), and the driver's status, not the wizard, is what tells a
driver awaiting a correction choice (`recover_correction_timeouts`' docstring). A row's next save as
a wizard clears `held_until` (`save_wizard_row_on`), so a signup that begins again is no longer held.
A row that names a channel is deleted only with that channel, a pack excepted: by the record of
the job that deletes the channel (`channel_delete_change`, `member_left_change`,
`DELETE_REPLACED_CHANNEL`), so the row names a channel only while the channel may stand. Two
deletions name no channel: a departing member's `leave` deletes a row that holds none, and
`driver_account_changed_on` deletes the new account's abandoned draft, which the re-keyed row
would otherwise collide with.

**Which questions a driver is asked is judged in one place.** `wizard_service.is_asked` judges it
from the frozen configuration (below) and the answers so far, over the order `QUESTION_ORDER` holds.
The first question is chosen by it, the wizard moves on by it, a correction's choices are offered by
it and each question is numbered by it, as the specification has the numbering [SGN-WIZ-047]. No
number is stored: `step_number` counts it from the earlier answers as the question is posted. A
correction is told by its draft's `_is_correction` mark, set as the choice is made, and
`question_heading` then gives the question's name alone.

A correction goes by the same judgement three times, so that it follows what a reserve is and is not
asked, as the specification has it [SGN-REV-034, SGN-REV-042]. Its choices are judged with the driver type of
the signup under review (with no answers where no signup is on record). After the answer, `_next`
moves to a later question only where it is asked under the new answers and was not under the draft as
it stood: in practice the preferred teams of a reserve corrected to full-time. For that comparison
the choice of Driver Type takes the signup's present one into the draft. As the correction is
submitted, a signup whose driver is not asked preferred teams keeps none. *Rejected:* naming Driver
Type and the teams in the correction's own move, which would be a second judgement of who is asked
what; and ending the correction at the one answer, which leaves a full-time signup whose teams were
never asked.

**The teammate question has two forms,** as the specification has it [SGN-WIZ-037, SGN-TST-007]. A real driver
picks a member on Discord's member menu (`PickTeammateView`), and a fake driver's teammate is typed
(`NoPreferenceTeammateView`), as the core specification's "Fake drivers and rosters" has it, a fake
driver being no member of the server. Both carry No Preference and Cancel Signup. `build_step_view`,
`_prompt_for_state` and `judge_answer` are told whether the driver is a fake driver and choose the
view, the wording and whether typing answers. The teammate step is one of `_BUTTON_ONLY_STATES`,
which only moves a member's typing, so the league admin answering for a fake driver still types.
*Rejected:* typing for a real driver, with the name matched to a member, which still leaves a
misspelt or ambiguous name; the menu for a fake driver's wizard, which could only name a member of
the server; and a select the bot fills with the base role's holders, which Discord caps at 25
options. Discord's member menu cannot be limited to a role, so the pick is judged instead.

**The availability question is one menu,** as the specification has it [SGN-WIZ-029], so the
wizard neither shows nor takes a slot's display ordinal. `PickAvailabilityView` takes its options
from the wizard's frozen copy (below), one form serving a real driver and a fake one, and the pick
is taken as the menu closes, with no Confirm step. The step is one of `_BUTTON_ONLY_STATES`, and
`judge_answer` refuses anything typed at it. *Rejected:* a button per slot, since a message carries
25 buttons at most, Cancel Signup among them, against 25 slots; typed slot numbers, which leave a
driver to match numbers to times and can name a slot that is not there; and a Confirm button, a
second press for what closing the menu already says.

**The wizard asks against a frozen copy of the configuration.** `config_snapshot_json` is taken as
the wizard starts and holds the settings, the slots by their durable identity, the window's tracks
and the teams' names and shorthands; the wizard judges every answer against it, so a setting changed
mid-signup changes nothing for a driver part-way through. Whether the wizard asks a nationality is
not signup's setting: the copy carries the answer of core's reader at the start
(`read_nationality_collected`, which asks the image module's nationality switch, test mode or not),
a correction reading the same copy. A slot's display ordinal is
never stored (`_snapshot_to_dict`'s docstring; `AvailabilitySlot`'s docstring, pinned by
`test_no_display_ordinal_is_ever_stored`).

### Who writes each table

| Table | Written by | What it writes |
|---|---|---|
| `signup_module_config` | `module_switch_settings` | a bare row, inserted only where none stands; the kept channel another setting took, cleared (`clear_signup_channel_on`) |
| | `channel_setting` | the channel; the Sign Up button's id, and every part's, where `/signup channel` posts the information message; the closed notice's id and channel where it carries the notice across |
| | `signup_module_service` (`set_window_open_on`, `set_window_closed_on`, `set_close_at_on`) | the window opened, closed and its close time, for `window_changes`, `closing_steps` and `close_time_settings` |
| | `signup_module_service` (`switch_off_on`, `bot_packed_on`) | the window's state cleared by the switch-off, the row and its channel kept; the ids of Discord objects cleared by a pack |
| `signup_module_settings` | `signup_settings` | the two settings |
| `signup_availability_slots` | `signup_settings` | a slot added or removed |
| `signup_windows` | `signup_module_service` | a window opened, its close time, its closing; a season's windows deleted |
| | `signup_off_change` (`switch_off`) | the open window stamped closed |
| `signup_wizard_records` | `signup_module_service`, for `wizard_changes`, `wizard_answers` and `review_changes` | the row created and saved, ended, deleted, `correction_offered_at` with `correction_choices_message_id` (`set_correction_choices_on`: written in the record of `post_choices`, cleared by `request_changes`, the choice, the lapse and a signup taking the row over in a new channel, `save_wizard_row_on`), `review_panel_message_id` (written by `post_panel` in its job's own save) |
| | `closing_steps` (`hold_until_on`) | `held_until`, in the record of the job that arms the deletion |
| | `signup_module_service` (`driver_account_changed_on`, `bot_packed_on`), `closing_steps.drivers_returned_on` and `window_changes`' `return_drivers` | the row re-keyed to a new account and the new account's abandoned draft deleted; every row deleted by a pack; a returned driver's wizard ended |
| | `held_channel_moves` (`DELETE_REPLACED_CHANNEL`) | the replaced account's row, deleted with its channel |
| `signup_records` | `signup_module_service`, for `wizard_answers` and `review_changes` | a signup saved or corrected, approved, its lap sum |
| | `fake_signups`, for core's `core.test_roster_sign_up_bulk` save | a fake driver's signup saved and approved |
| | `signup_module_service` (`driver_turned_down_on`, `season_deleted_on`) | the approval withdrawn; a season's records deleted |
| `season_signup_config` | `signup_module_service` (`configuration_confirmed_on`, `set_window_open_on`, `season_deleted_on`) | the season's copy, written or replaced; its slots, at the season's first window; deleted with the season |

Most writers are `SignupModuleService`'s `*_on` methods, each committing nothing, called by the
topic file whose change saves; a setting writes its own row in its `Setting`'s save. Every time a
writer stores is handed in, from the queue's clock (`now=lambda: bot.change_queue.now()` in
`wiring.py`): no writer reads a clock of its own and no column defaults to one, as
`architecture.md`'s "The time is always passed in" asks (`test_no_service_reads_the_wall_clock`,
`test_no_statement_reads_sqlites_clock`, `test_no_column_defaults_to_sqlites_clock`).

### The copies kept as history

`season_signup_config` and the tracks and close time on each `signup_windows` row are copies the
specification requires kept with the season, so that a signup kept stays readable [SGN-DAT-005, SGN-DAT-017];
`signup_windows.opened_at` and `signup_records.window_id` are kept for its rule that
a signup belongs to the window it came through [SGN-DAT-001]. No code of the bot reads them back
(`get_season_config` and `get_windows` are called by tests alone, and nothing outside the record's
own reader reads `window_id`): they are the stated exception of `architecture.md`'s "A column
nothing reads is removed, not kept". The season's copy is taken at the two moments its parts become
fixed. Its settings are kept in the configuration's confirmation, on its save, while signup is on
(`configuration_confirmed_on`, through core's `configuration_confirmed` hook); its time slots, which
may change until signups first open [SGN-SET-059], in the save that records the season's first
window (`set_window_open_on`; `test_the_season_config_snapshot_holds_settings_and_slots`,
`test_a_later_window_leaves_the_slots_the_first_kept`). The confirmation keeps no slots, so that
they have one writer and a season never shows slots no signup was made under. Each window's copy is
taken as it opens and as its close time is set. Whether the season asked a nationality is not in
the season's copy: the image module keeps that, in its own season record, written whatever
signup's switch (`image_module.md`, "The database").

The wizard's `config_snapshot_json` is not history: the wizard reads it for every answer (above).

### What disabling keeps

The switch-off's save (`signup_off_change`'s `switch_off`) calls `switch_off_on`, which clears only
the window's state, the row reading the window closed with no Sign Up button and no close time, and
stamps the open window's record closed. The configuration row is kept with its channel, as the
specification requires [SGN-MOD-019], as the modules that keep their
channels do: a channel can be deleted or given another job while the module is off, and the
switch-on checks it (below). The window's state is cleared because a switch-off whose close job was
discarded never ran the close, and a kept row reading an open window would bring signup back on with
one (`switch_off_on`'s docstring;
`test_a_discarded_return_of_the_drivers_says_the_button_was_left_standing`). The slots and the two
settings sit in tables no key joins to the row, and stand again when the module is switched back on
(`test_time_slots_and_settings_stand_again_after_a_re_enable`). The closed notice's place is the
configuration's own, kept with it, so the first opening after a switch-on still takes the notice
down (`test_the_closed_notice_is_kept_in_view_across_switching_signup_off_and_on`). The signups, the
windows, the seasons' copies and the wizard rows of held channels are kept too; the league's two
roles are core's and stand (`test_disabling_signup_keeps_both_roles`).

**What it narrows is the manager role's and the league admin role's overwrite**, by a job of
its own after the save (`narrow_overwrites`), so that a switch-off that is refused or discarded
leaves the channel as the module needs it. What it leaves on the channel is the signup
specification's [SGN-MOD-020, SGN-MOD-021]. `signup_channel_narrowed` holds the
set, beside `signup_channel_overwrites` and reading the same roles, as the switch-off of a module
sits next to the setup it undoes (architecture.md, "Each module turns itself on and off"). The
design point is what it does not touch: everyone's deny, the bot's own overwrite and the base
role's stand, so the bot keeps its view through the switch-off, which the switch-on needs (below;
`test_the_switch_off_leaves_the_channel_hidden_and_stops_the_league_roles_posting`). A permission
Discord refuses to change is stepped over and told, because a stale overwrite is put right by hand
where a half-off module is not.

**The switch-on checks the channel, records, puts the permissions back and saves**, in three steps
before its save (`module_switch_settings`): the check core makes of a kept channel
(`kept_channels_check`), which finds one another setting took, for the save to clear, and refuses
one the bot cannot use; `record_permissions`, which reads each target's overwrite as it stands,
against the base role as it stands now; and `restore_permissions`, which sets the merged overwrite
of each, declaring `take_back_permissions` as its undo. **The record puts the bot's own target
first**, so that its view of the channel stands before everyone's deny lands, and the take-back
walks the targets in reverse, taking everyone's deny back before the bot's view. Discord hides a
channel from a bot that is denied by `@everyone` and allowed nothing itself, and every later call
then fails with a refusal. The order helps only while the bot can still see the channel when the
switch-on starts, which the kept-channel check ensures: a channel that already hides it is refused
there, naming View Channel as missing. *Rejected:* one `channel.edit(overwrites=...)` for the whole
restore, which would rework the record, restore and take-back design above and the guarantees it
gives a stop and a restart. The record is a step of its own, marked done before anything is set, so
a restore run again after a stop reads the first record and a take-back restores what stood before
the first attempt, not what the stop left. The permissions are merged with what the league set by
hand, which stands, and a take-back restores the exact recorded overwrite. The check is
`kept_channels_check`'s own and `channel_needs` states what it holds the channel to, once, as the
signup specification gives it [SGN-SET-014], and `/signup channel`'s check holds its new
channel to all of it: `/signup open` reads the posting part and the ping (`POSTING_NEEDS`,
`ping_needs`), and `OVERWRITE_NEEDS` holds the rest, which setting who may see the channel needs.
*Rejected:* an `After` step, which would leave the module on while they are unset, where nothing may
be half-set (Constitution X, rule 2; `Before.undo` in `setting_change`). Tests:
`test_signup_switched_off_and_on_again_comes_back_on_with_the_bot_still_seeing_its_channel`,
`test_a_restore_discord_refuses_part_way_leaves_signup_off_and_takes_back_what_it_set`,
`test_a_save_that_faults_after_the_restore_takes_the_permissions_back`,
`test_a_restore_run_again_after_a_stop_takes_back_to_the_first_record`.

The switch-on writes a bare configuration row **only where none stands**, so a row that survived is
kept rather than blanked (`module_switch_settings`' docstring;
`test_re_enabling_signup_keeps_a_standing_row`). **Signup answers `channel_uses_read` only while it
is on**, as weather's does, so that another setting may take its channel meanwhile and the switch-on
clears it (`channel_uses`' docstring). **A base role changed while the module is off moves the kept
channel's overwrite as it does while on** [SGN-SET-013], because the switch-off leaves the base
role's overwrite standing and the old role would otherwise see the channel for good. While off the
move asks `channel_uses_read`, handed in by the wiring, who holds the kept channel, and skips one it
names, the module answering for none of its channels then
(`test_a_base_role_changed_while_signup_is_off_moves_the_kept_channel_s_base_role_permissions`,
`test_a_base_role_changed_while_signup_is_off_leaves_a_kept_channel_another_setting_took_alone`).

### Links, and what stops a delete

No link of signup's stops a delete. `signup_records`, `signup_windows` and `season_signup_config`
refer to `seasons` with no delete action, and signup deletes its own rows of a season in the
delete's save, through core's `season_deleted` hook (`season_deleted_on`, records before the windows
they point at; `core.md`, "Each module deletes its own rows"). Inside signup the one action is
`signup_records.window_id`'s `ON DELETE SET NULL`. A pack clears the wizard rows and the ids of
Discord objects through `bot_packed` (`bot_packed_on`), leaving the module on with nothing
configured.

### What a restart loses

One thing is lost outright. It is held in memory under `architecture.md`'s rule on a
confirmation's lapse ("Timed work and restarts"), a timer in memory and no change on the queue: **a
manager's pending reason** after Reject or Request Changes, awaiting the message they type
(`_PENDING_REASONS` in `signup_views.py`, with its five-minute lapse an asyncio task kept in the
entry), which `/signup cancel` also reads (`reason_pending_for`) to refuse a driver a manager is
typing a reason about, as the specification has it [SGN-END-022, SGN-END-023]. That refusal reads memory,
so it is made at the ask and at the form's submit and never in the change's check, which reads
only the database and the queue. A restart drops the pending reason unrecorded;
`clear_pending_reasons` drops every entry and cancels every lapse on `/bot pack` and
`/bot factory-reset` (`in_memory_state_cleared`;
`test_a_reset_cancels_every_pending_lapse_and_none_fires_after`).

`/signup close`'s confirmation (`ConfirmCloseView`, five minutes) is an `AskOnConfirmView`, so it is not
lost: a stop that leaves it open is recorded as lapsed at the next start (`framework.md`, "Posting to
Discord"). What it records is the signup specification's [SGN-WIN-066].

Everything else is a row or a queue record: the wizard's answers, its timers' moments
(`last_activity_at`, `correction_offered_at`, `held_until`) and the close time, from which the
start-up steps find what a restart left to do. *Rejected:* keeping the draft answers in memory
until the last answer, which a restart would lose (`wizard_answers`' module docstring). Every
lapse that moves a driver's status is a one-off timer asking a change ("Timed work and restarts",
below).

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out". Signup's code sits in `signup/cogs/`,
`signup/services/` and `signup/models/`, beside `signup/wiring.py`.

### Services, by topic

The services sit flat in `signup/services/`, each file a topic. The table groups them.

| Topic | Files | Holds |
|---|---|---|
| The service | `signup_module_service` | `SignupModuleService`, the reads and the `*_on` writers of every table, and signup's subscribers to core's hooks (the confirmation's copy, a driver's names, the turn-down, the account change, the season's delete, the pack, the review's section, `signed_up_on`, which says which accounts hold any signup, and `held_messages`, the messages it holds for the test-mode purge) |
| Settings | `signup_settings`, `channel_setting`, `close_time_settings`, `module_switch_settings` | the four `/signup` settings that are not the channel or the close time, `open_to_change`, the refusal the two toggles share with the channel, and `slots_open_to_change`, the two slot commands'; `/signup channel`; the close-time group; the switch-on |
| The helper's signup | `fake_signups` | signup's two subscribers for `/test-mode roster sign-up-bulk`: the faults that stand in its way, and each fake driver's signup, recorded and approved |
| The switch-off | `signup_off_change` | `module.off:signup` |
| The window | `window_changes`, `window_close`, `information_post` | `signup.open` and `signup.close`, and the window's close at a season's end; the close timer, its handler and its catch-up; the one post of the information message |
| The wizard | `wizard_changes`, `wizard_answers`, `wizard_service`, `driver_naming` | the start, the end, a held channel's deletion and a member leaving; the answers, the submission and the review panel; `WizardService`, the channel's making and lock, the prompts and the review panel's text, the order of the questions, which of them a driver is asked (`is_asked`) and how each is numbered; how a signup names its driver wherever it names one (log lines, posts, job descriptions, refusals), a fake driver by its test name |
| The review | `review_changes` | Approve, Request Changes, the correction choices and their lapse |
| A channel's closing | `closing_steps` | the jobs that close a driver's channel (notice, lock, deletion armed), `signup.closing`, the timers' names and asks, the window's closing jobs, and the start-up catch-ups of the wizards and of the held channels |
| Posting | `signup_posting`, `signup_views` | the one place signup posts, and takes its buttons down (below); every view and button signup posts, with the pending reasons, and the ids that name them |
| Seams with core | `signup_prerequisites`, `held_channel_moves`, `channel_uses`, `fingerprint_areas` | what a season's confirmation and configuration lack; the held channel's move to a new account; the channels signup holds; signup's area of a season's fingerprint |

**Two service classes, the rest functions.** `SignupModuleService` carries the database path and the
reads and writes of the module's own rows; `WizardService` carries the signup service, for finding a
wizard by its channel; the channel's making and the wizard's words are static methods of it, which
use nothing it carries. `LeagueBot` holds the two as `signup_module_service` and `wizard_service`.
Every change type is a factory the builder calls with what it needs, the services mostly handed as
getters read when the change runs (the comments in `register_change_types` say why).

**The views live among the services** (`signup_views.py`), beside the jobs that post them, so a
signup job imports no cog (its module docstring). The entry point registers each as a persistent
view, so its buttons and menu answer after a restart. The fake driver's teammate view is not
registered apart: `PickTeammateView` extends it, carrying its two buttons under their ids, so one
registration serves both forms (its docstring). The availability view is registered with no slots:
a pick carries the ids of what was ticked, so one registration answers any league's menu posted
before a restart (`PickAvailabilityView`'s docstring).

### The cogs

`/signup` is two groups, each in a cog of its own: the member's in `SignupCog`
(`signup/cogs/signup_cog.py`), the test-mode one in `SignupTestCog`
(`signup/cogs/signup_test_cog.py`). `SignupCog` holds `channel`, `time-type`,
`time-image`, `open`, `close` and `cancel` on the group, and the subgroups `config` (`view` alone,
`test_the_signup_config_group_holds_only_view`), `time-slot`, `close-time` and `unassigned`. A
command that changes something parses its own input (the close time, through `_parse_close_time`,
one parser for `/signup open` and `/signup close-time`) and asks one change. A setting command holds
no rule of its own; `/signup open` and `/signup close` also refuse at the ask (no configuration;
signups not open, a season's end in hand, a close time armed and still to come), and `close`
chooses between asking at once and `ConfirmCloseView`, the change's check judging again when its
turn comes. `cancel` is the same shape: it reads the driver's state through the driver service on
the bot (the cog runs no SQL), refuses at the ask through `cancellation_refusal`, a pure reader of
that state, and opens `CancelSignupModal`, a `LeagueModal` with one optional reason; its submit
reads the state again and asks `signup.end` with `CANCELLED`, the change's check judging a third
time when its turn comes. Six command bodies run `module_gate` (`signup_commands.py`) after the
cog's tier guard: `time-slot list`, `open`, `close`, `cancel`, `unassigned list` and `unassigned
export`. The setting commands go straight to the queue and leave the module-on refusal to their
change's check: `open_to_change` for the two toggles and `/signup channel`, `slots_open_to_change`
for the two slot commands, and the close-time group's own check for its three.

**Each command's body is a function of the bot** (`signup/cogs/signup_commands.py`), the cogs
declaring a command, with its tier and guard, and calling the function, so that the member group and
the test-mode group do one thing in each command and differ only in how the driver is named. The
test-mode group is the member group's commands at the same tiers, with `cancel` taking its driver as
text through core's `driver_reference`, as the test-mode `/driver` does, and `start`, which the
member group has not, asking `signup.start` for a fake driver as the press does for a member (the
core specification, "Fake drivers and rosters"). Both groups' commands parse, refuse and ask through
those bodies, `start` excepted: the member group has no command for it to share, so its refusal of a
real driver and its ask sit in the test-mode cog. The signup module owns the group, so core's swap
names neither: it is handed the member and test-mode groups as a pair. *Rejected:* the test-mode
group subclassing `SignupCog`, which would inherit the member group into its own app commands, as
the same rejection for `/driver` puts it (`core.md`); and `start` as a `/test-mode` command: it sits
in the module's group, as `architecture.md` puts a module's test-mode tools.

**One function judges who may answer a wizard**, `may_answer` (`signup_views.py`), by the core
specification's rule ("Fake drivers and rosters") and the signup specification's [SGN-WIZ-059, SGN-TST-006].
Every button and menu of the wizard and every typed answer calls it, so that the rule is written
once and they cannot differ. It is handed what it reads rather than looking a service up: the
listener passes the bot's config and driver services, and `WizardStepView` is handed them with the
signup service and the change queue and passes them on, the views registered at start-up being
handed the same. A typed answer is keyed to the wizard's owner, the fake driver, so the signup holds
it as the driver's own.

The cog holds three listeners. `on_message` hands a message typed in a driver's channel to
`take_typed_answer`, once `may_answer` has admitted the author, which asks the driver's own
`signup.answer` turn, keyed to the driver, as whoever typed it, after turning away a message typed
while an earlier answer waits and passing over one where the wizard asks nothing. The other two ask
as the bot and leave the judgement to the change's check: `on_guild_channel_delete` asks a signup's
ending where a wizard names the channel deleted; `on_member_remove` asks `signup.member_left` for
every member who leaves. Each ignores a server not the league's.

`AdminReviewCog` (`admin_review_cog.py`) holds one listener, which hands a message that may be a
manager's reason to `take_reason`.

### The wiring and the models

`signup/wiring.py` is signup's part of the builder (`architecture.md`, "How the code is laid
out"): `register_switch`, `sign_up` (the hooks signup alone joins), one `sign_up_to_*` for each hook
several modules join, `register_change_types` (which registers the three timers of a signup too),
`register_scheduler_callbacks` (the close timer), `cancel_wizard_timers` and `start_up_steps`. It
holds no rule and no database code: each start-up step stands for a function of the services.

`signup/models/signup_module.py` holds plain data: `WizardState`, the configuration, the settings, a
slot, the configuration snapshot, a signup record and a wizard record; beside `TimeType` it holds
`time_type_label`, the words a league reads for a time type. `signup/models/switch.py`
holds `SWITCH_KEY`, the key signup's switch is read by.

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out"; the specification says what a league
is told.

### The changes signup asks

| Kind | Lane | Asked by |
|---|---|---|
| `signup.setting.time_type`, `.time_image`, `.time_slot_add`, `.time_slot_remove`, `signup.setting.channel` | league | the commands |
| `signup.close_time.add`, `.cancel`, `.modify` | league | the close-time group |
| `module.on:signup`, `module.off:signup` | league | `/module enable` and `/module disable` |
| `signup.open`, `signup.close` | league | `/signup open`; `/signup close` and its confirmation, the close timer, the restart |
| `signup.close_timer.arm` | league | the restart, for a close time still ahead |
| `signup.start`, `signup.end`, `signup.submit` | league | Sign Up, and `/signup start` for a fake driver; Cancel Signup, a Reject reason, a manager's `/signup cancel`, the 24 hours, a channel found gone; the last answer |
| `signup.approve`, `signup.request_changes`, `signup.correction.choose`, `signup.correction.lapse` | league | the review's buttons; the five minutes' timer and the restart |
| `signup.member_left` | league | the member-remove listener |
| `signup.answer`, `signup.panel`, `signup.choices`, `signup.recollect`, `signup.closing`, `signup.reason.delete`, `signup.channel.delete` | the driver's, `channel:<id>` | a typed answer, or a wizard button or menu; asked back by the league's changes; the held channel's 24 hours |

Signup also contributes jobs to changes core owns, through the hooks of a season's end and a
driver's account changed (below).

### The two lanes

**Every change of a driver's status is the league's**, as the core specification's "How a change is
carried out" has it: a press outside a conversation is a command's, and so is a timer's change.
**The driver's own lane, `channel:<id>`, carries the conversation:** the answers, and what a league
change asks back of it to post in the driver's channel. So `signup.submit` saves the signup on the
league lane and asks `signup.panel` back on the driver's; an approval, a withdrawal and a Reject ask
`signup.closing` back, as does a manager's cancellation (`closing_steps`' module docstring), while
an expiry runs the notice, the lock and the deletion's arming itself on the league lane and an
ending for a channel gone asks nothing; `signup.request_changes` asks `signup.choices`, and the
choice asks `signup.recollect`. A refusal Discord gives there stops that driver's lane alone, and
the league's change is done
(`test_a_closing_notice_asked_back_runs_on_the_driver_s_lane_and_a_refusal_stops_only_it`,
`test_the_last_answer_hands_the_submission_to_the_league_and_the_panel_comes_back_on_the_lane`).
*Rejected:* one change for the whole signup, which would hold a driver's lane until the league had
approved them (`wizard_answers`' module docstring).

**A correction's lapse hands its review panel to the driver's own lane.** The lapse is a timer's
change and the league's; its `post_panel` asks `signup.panel` of the driver's lane carrying the
lapse, whose job posts the panel and writes the lapse's record once it stands, so a refused panel
stops that driver's signup and no league change waits on it (`lapse_change`'s and `panel_change`'s
docstrings).

**A driver's-lane change declares what it writes** (`ChangeType.writes`), as `architecture.md`'s "A
conversation's lane writes only its own conversation's tables" has it: `signup_wizard_records`
alone for an answer, the choices, a closing and a held channel's deletion, nothing for the panel,
the recollection and a reason's take-down. The signup record and the driver's status are written by
the league changes that ask them back.

**An answer is judged on its turn, and counts from when it was typed.** The rule is the
specification's [SGN-WIZ-053, SGN-END-011]; its consequence in the code is that the `judge` job reads the wizard
as it stands when the turn comes, and only the 24 hours count from the moment of typing: an expiry
is not due while an answer typed inside them waits on the lane (`end_change`'s check;
`wizard_answers`' module docstring). A message typed while an earlier answer waits is turned away
(`typed_turns`). `judge_answer` and `judge_button` are pure: they read the wizard and the answer and
give what to keep or the refusal (`wizard_answers`' `Refused`, a result and no exception). A picked
teammate is judged against the server too, so `judge_button` is handed what the member is
(`PickedMember`) by the one reader beside it, `_picked_member`, which the change's check and the
`judge` job both call, each as it runs. A member the cache lacks is fetched, and only Discord's
not-found reads as a member who has left: any other failure is a fault, not a refusal of the pick. A
picked availability is judged against the wizard's frozen slots alone, nothing asked of the server,
and the queue knows a repeat of it whatever order the slots were ticked in (`_answer_key`'s
docstring). A correction choice is judged against the press's time, carried in its payload, against
the wizard's `correction_offered_at` (`review_changes`' module docstring;
`test_a_choice_pressed_in_time_counts_though_it_runs_after`), and against the message the row records
as carrying the choices, `correction_choices_message_id`: a press where no choices stand, or, where
both ids are known, on another message's choices, is of a request that has ended (`choose_change`'s
docstring). It is checked at the press and again as the change comes up, so a stale press is never
queued and cannot hold off the lapse. A press on new choices before their record saves is refused
too, which is accepted as momentary.

### Saves are all or nothing

Each saving job writes what its step changes and its audit and lines in one save, on the
connection the queue hands it, and a job that posts records its id in the save that marks it done.
A person's decision on a signup writes its audit entry in the save that moves the driver, the prior
state read in that save and the driver named in the entry's values, as the audit table has no
subject column. Three of the shape's consequences:

- **The window is open only once its message is up:** `post_info`'s record opens it, and
  `post_closed`'s record closes it and moves the season on (`window_changes`' module docstring), so
  no window is recorded open with no button or closed with its season left behind.
- **A driver's channel is named only once it is certain to stand:** `create_channel`'s record saves
  the wizard row, and a try that created a channel and failed to save keeps its id for the next try
  to delete (`wizard_changes`' module docstring).
- **The submission is one save:** the signup saved, the driver moved to Pending Admin Approval and
  the wizard parked together, the driver's name read first by a job of its own, since a save waits
  on no second connection.

### Settings are `Setting` changes

The four settings, the channel and the switch-on are each a `Setting`
(`framework/services/queue/setting_change.py`); the close-time group's three are too, under kinds
that do not carry `.setting.`, since a close time repairs nothing and is not among the settings that
overtake a stopped lane (`close_time_settings`' docstring). The refusals are the check's, in the
command's order and words, made at the ask and again as the change starts. `open_to_change` holds
the two refusals the toggles and the channel share (the module on, the configuration not fixed by a
confirmed season). The slot commands ask `slots_open_to_change` instead, which fixes the slots only
once the season has a window on record, open or closed [SGN-SET-059]: a configuration may be
confirmed with no slot and signups cannot open without one, so slots fixed at the confirmation
would leave such a season no way on. The window's record is the fact read, not the season's stage,
since a stage does not say whether signups ever opened. The slot settings and the opening run one
after the other on the league's lane, so no slot moves under an opening
(`test_a_slot_removal_asked_behind_an_opening_is_refused_at_its_turn`). The close-time group's check
reads the switch itself and judges no fixed configuration, and the switch-on refuses where the
module is already on. **The close-time group judges the stored time against the queue's clock** (`close_time_ahead`, the clock passed to
`close_time_settings`, never the wall's); what a time already passed means for each command is
the specification's [SGN-WIN-039, SGN-WIN-040]. **A slot is removed by its identity,
not its rank**, the command resolving the rank to a day and time at the ask
(`test_removing_slot_n_twice_removes_one_slot`).

**`/signup channel` is a setting whose check judges both channels before the save.** It refuses,
before anything is saved, where the bot lacks anything it needs of the new channel (`channel_needs`,
the ping of the base role among them, judged through `unusable_refusal` in the words every channel
check gives) or Manage Channel or Manage Permissions on the old one it is to clear, so a move
Discord would refuse for the old channel never strips it of what it holds; the check, not the
command, judges it, since a change ahead on the queue may have taken the channel since the command
asked. Where the league's server is not to hand it fails, saving nothing, rather than standing aside
as every other channel setting does: the change sets the channel's permissions, which it cannot do
without the server. After the save, one step (`SET_PERMISSIONS`) sets the new channel's overwrites
first and clears the old one's last. It replaces the new channel's overwrites whole, so the bot's
own carries Mention @everyone, @here and All Roles where the bot held it there just before
(`signup_channel_overwrites`): the check may have passed the ping on that grant, and the switch-on,
which merges each overwrite with what stands, needs no such reading. Only a refusal the check could
not foresee (`discord.HTTPException`, caught by name) leaves the channel saved with the fault named
in the reply and beside the line; the old channel is cleared all the same, being no longer the
signup channel. It is a repair setting (`repairs_the_bot`): where the stored channel is no longer on
the server it is allowed though a confirmed season has fixed the configuration, and runs while the
lane is stopped. Where a window is open, a second step (`POST_INFORMATION`) posts the information
message with its Sign Up button in the new channel and keeps its ids, and the channel it was posted
in, as the window's, so drivers can sign up there at once, unless a close's notice is still to be
posted (`job_waiting` on `POST_CLOSED`, stopped included), when no button goes up and the step says
so in its result (`HELD_BACK`), as the specification has it [SGN-SET-033]; the old
message is not taken down, since a move while a window is open is allowed only once the old channel
is gone from the server, and the message with it; a fault in it leaves the channel saved and the
reply says what was not posted, the parts already up taken down first (`standing_posts.remove_kept`)
so that a half-posted message is never left to answer for the window, and where Discord refuses that
too the reply names the parts left standing (`_post_information`'s docstring, `channel_setting`).
Where signups are closed and a closed notice stands in another channel, two more steps follow:
`CARRY_CLOSED` posts it in the new channel, keeping the new message and channel as the notice's
record, and `DELETE_CARRIED_CLOSED` takes the old one down through the standing-post handler, a
message or channel already gone counting as done. A failure of either step, refused or not, is named
once in the reply and recorded as a failure line, the channel staying saved and the lane going on: a
refused post leaves the old notice standing for the next opening (none, where its channel is gone),
and a refused delete names the old message with its link (`channel_setting`'s module docstring;
[SGN-SET-021, SGN-SET-024, SGN-SET-034]). Pinned by
`test_signup_channel_refuses_a_channel_lacking_what_the_bot_needs_before_anything_is_edited`,
`test_moving_the_signup_channel_sets_the_new_before_clearing_the_old`,
`test_an_unforeseen_refusal_keeps_the_channel_and_names_the_fault`,
`test_a_signup_channel_deleted_mid_season_is_replaced`,
`test_a_signup_channel_replaced_while_signups_are_open_carries_the_sign_up_button`,
`test_a_move_while_signups_are_closed_carries_the_closed_notice_across`,
`test_a_closed_notice_that_cannot_be_carried_stays_where_it_was`,
`test_a_refused_carry_from_a_deleted_signup_channel_says_no_notice_stands` and
`test_a_closed_notice_carry_or_take_down_that_fails_without_a_refusal_is_named_in_the_reply`.

**The switch-on and the switch-off read the season's stage again as they start**, so one asked
before a season's configuration is confirmed and run after it is refused in the words the ask
gives (`configuration_fixed_refusal`;
`test_a_signup_switch_asked_before_the_configuration_is_confirmed_and_run_after_is_refused`). The
switch-off is a change of its own, not a `Setting`: where the window is open it runs a close's jobs
first, then `switch_off`'s save, then `narrow_overwrites`, so the channel keeps what the module needs
until the module has gone (`signup_off_change`'s docstring;
`test_disabling_signup_closes_the_window_and_switches_the_module_off_as_jobs`).

### Timers are disarmed in a job after the save

A save that makes a timer's work no longer due never disarms it itself; the change plans a
`disarm_timers` job after it (`closing_steps.disarming`), as `architecture.md`'s "Timed work and
restarts" has it. Where the save asks a closing on the driver's lane, which arms the channel's
deletion, the league lane's disarm keeps that one timer (`keep_deletion`, through
`cancel_wizard_timers(bot, deletion=False)`), since it may run after the closing
(`test_the_closing_s_deletion_survives_the_disarm_whichever_lane_runs_first`). Likewise a timer is
armed by a job of its own after the save that made it due: the five minutes from the moment the
choices' record saved `correction_offered_at`, the 24 hours from the moment their job runs.

### The steps that cannot be discarded

A job whose dropping would leave a signup unsettled, which refuses the season's placements, is
refused its Discard and moved only by a Retry (`Step.undiscardable`, each with a reader saying what
the drop would leave):

| Job | Change | Dropped, it would leave | Pinned by |
|---|---|---|---|
| `end` | `signup.end` | a driver mid-correction never ended, or one awaiting review left so, with the season's placements unconfirmable | `test_ending_a_signup_cannot_be_discarded`, `test_ending_a_signup_awaiting_review_cannot_be_discarded` |
| `arm_inactivity` | `signup.answer` | a signup that never times out | `test_rearming_the_24_hours_cannot_be_discarded` |
| `commit` | `signup.submit` | a signup never submitted | `test_a_correction_s_commit_cannot_be_discarded` |
| `post_panel` | `signup.panel` | a driver awaiting approval with no panel | `test_the_review_panel_s_post_cannot_be_discarded` |
| `arm_lapse` | `signup.choices` | a correction request nothing ends | `test_arming_the_five_minutes_cannot_be_discarded` |
| `choose`, `arm_inactivity` | `signup.correction.choose` | a choice nobody can make, or a correction that never times out | `test_the_choice_and_its_24_hours_cannot_be_discarded` |
| `lapse`, `post_panel` | `signup.correction.lapse` | a correction nobody can choose, or no panel | `test_the_lapse_itself_cannot_be_discarded`, `test_a_lapse_s_panel_cannot_be_discarded_and_a_retry_records_the_lapse` |

**What they post is bounded by construction,** as `architecture.md`'s "Posting to Discord" asks of
a job that cannot be discarded. The review panel runs as long as the driver's answers do, so
`post_review_panel` divides it through `chunk_message` into messages Discord takes, the buttons on
the last; a try Discord refuses part-way keeps the ids of the parts sent, for the next try to remove
before it posts again (`test_the_worst_case_panel_is_posted_in_parts`,
`test_a_divided_panel_retried_posts_its_earlier_parts_once`). A panel no longer owed removes those
parts on a best effort and completes, so the undiscardable job never sticks
(`test_a_dropped_panel_whose_parts_discord_will_not_remove_still_clears`). A refusal quotes at most
`_QUOTED_AT_MOST` characters of what the driver typed
(`test_a_long_wrong_answer_is_refused_in_one_message`).

A job that may be discarded is named in the reply and the line where it is: a refused role at
approval is named and never a stop
(`test_a_role_that_cannot_be_granted_is_named_and_does_not_stop_the_queue`).

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts".

### The four timers

Each is a one-off timer armed through `SchedulerService.arm_once`, its callback registered by the
wiring, and each callback asks a change of the queue, as the bot, which reads the row again.

| Timer | Keyed by | Armed by | Its change reads | Missed while down |
|---|---|---|---|---|
| `signup.close_timer` | one key, `"window"` | `signup.open`'s `arm_close`, the close-time group, `signup.close_timer.arm` | the handler reads the stored close time against the queue's clock before it asks (`close_when_due`); `signup.close` then reads the window | the close is asked at start, or the timer armed again for a time still ahead (`recover_missed_close`) |
| `signup_inactivity` | the account | the start, each answer, a correction's choice | `last_activity_at` plus 24 hours, and an answer typed in time still waiting (`end_change`'s check) | the expiry is asked at start (`recover_wizards`) |
| `correction_lapse` | the account | `signup.choices`' `arm_lapse`, five minutes from `correction_offered_at` | the driver still Awaiting Correction Parameter, no choice pressed in time waiting (`lapse_change`'s check) | the lapse is asked at start for every driver awaiting a choice, as the specification has a restart do [SGN-RST-004] (`recover_correction_timeouts`) |
| `signup_channel_delete` | the account | a closing's `arm_deletion`, or its `close_signup` at a season's end; the held channel's move | the wizard still naming the channel, `held_until` passed (`channel_delete_change`'s check) | the deletion is asked at start for each hold past its end (`recover_held_channels`) |

A timer that fires early, or after its work changed, finds it not due and is dropped, so the row,
not the timer, says when work is due (`test_a_close_time_cancelled_does_not_close_signups`).

### The switch, and its stated exception

A timer's change finds no work due while signup is off. The expiry's check (`signup.end` for the
reason `expired`), the lapse's and `signup.close_timer.arm`'s each read the switch; the lapse's read
is pinned by `test_the_timeout_does_nothing_while_the_signup_module_is_disabled` and the expiry's by
`test_expiry_is_not_due_while_signup_is_off`. The close timer's handler and its start-up step read
the switch before asking anything, and `signup.close` finds no window once
the switch-off has cleared the window's state.

**A held signup channel is still deleted on time after signup is switched off**, the stated
exception `architecture.md`'s "Timed work and restarts" names: the channel's driver has left the
wizard, its deletion was announced while the module was on, and nothing could arm it again later.
`signup.channel.delete`'s check reads no switch (`channel_delete_change`'s docstring), and the
switch-off disarms only the timers of wizards still engaged (`signup_off_change`'s docstring). Pinned
by `test_a_held_channel_is_deleted_while_signup_is_off` and
`test_switching_signup_off_keeps_a_held_channel_s_deletion`.

Start-up honours the same exception: the "held signup channels" step is marked `runs_while_off`, so
the sweep runs it whatever signup's switch says, and the wizards' catch-up, which ends, expires and
releases, is not so marked (`recover_held_channels`' docstring). Pinned by
`test_a_held_channel_due_while_signup_is_off_is_deleted_on_start` and
`test_a_restart_while_signup_is_off_ends_releases_and_expires_no_signup`.

### The three start-up steps

Signup's turn of the start-up sweep is three steps named in `wiring.start_up_steps`, the first two
run only while signup is on and the third whatever its switch says (`core.md`, "Start-up"), in this
order:

1. **signup close timer** (`window_close.recover_missed_close`): a close time passed while the bot
   was down asks the close; one still ahead asks the timer's arming, so an arming a Discard dropped
   is made good;
2. **wizards** (`closing_steps.recover_wizards`): a signup whose channel was deleted while the bot
   was down is ended first (`recover_gone_channels`), each driver awaiting a correction choice has
   its lapse asked (`recover_correction_timeouts`), and each signup left unanswered for 24 hours
   has its expiry asked, every moment judged against the queue's clock;
3. **held signup channels** (`closing_steps.recover_held_channels`), marked `runs_while_off`: each
   hold past its `held_until` has its deletion asked, signup on or off.

Each asks the queue as the bot and posts nothing; the change's check drops what the driver has
since moved on from. They arm nothing themselves (the close timer's arming is a change they ask): a
deadline still ahead is a timer the scheduler's store keeps through the restart (`recover_wizards`'
docstring). Pinned by `test_a_close_time_missed_while_down_closes_on_start`,
`test_a_close_time_still_ahead_is_armed_on_start`,
`test_a_held_channel_due_while_down_is_deleted_on_start`,
`test_a_held_channel_due_while_signup_is_off_is_deleted_on_start`,
`test_a_restart_asks_the_expiry_of_each_lapsed_signup`,
`test_a_restart_ends_a_signup_whose_channel_was_deleted_while_the_bot_was_down` and
`test_a_restart_asks_the_lapse_of_each_driver_awaiting_a_choice`.

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord". Every message signup posts as a job, every
button it takes off a message it posted in a driver's signup channel, and every driver's channel it
deletes, goes through `signup_posting.py`, the one place it does so, which hands it to the
framework's handler for its kind and turns Discord's refusal of a post or a deletion into
`StepFailedOnDiscord` with the reason its caller gives; a refusal to read the channel or take
buttons down is handed back to the job (below). A message taken down is taken down by the framework's
`standing_posts.delete_replaced_step` (the closed notice, a manager's reason) or, for the
information message and its Sign Up button, by signup's own `delete_button` step, which calls
`delete_standing_parts`;
a driver's channel is created by `WizardService._create_wizard_channel`, in the `create_channel`
job.

| Post | Kind | Channel | Handler | Found again by |
|---|---|---|---|---|
| the information message with its Sign Up button | standing post | the signup channel | `post_standing_parts`, plain text pinging the base role, in as many messages as it needs, the button on the last | `signup_module_config.signup_button_message_ids` (every part) and `signup_button_message_id` (the button's), with the channel, which also name the window a close was asked about; taken down together by `delete_standing_parts` |
| the "signups are closed" notice | standing post | the signup channel | `post_standing_message`, no mentions, by a close and by `/signup channel` (`CARRY_CLOSED`) | `signup_module_config.signup_closed_message_id` and its channel, which a switch-off keeps |
| the welcome, the questions, the refusals, the review panel, the choices, the closing notice | bot-owned channel | the driver's signup channel | `post` (`post_in_owned_channel`), naming who each may mention | the channel itself; a divided panel's parts are kept by the job for a retry, the message carrying the latest panel's buttons by `signup_wizard_records.review_panel_message_id`, and the latest correction choices by `correction_choices_message_id` |
| the driver's signup channel | bot-owned channel | in the signup channel's category | made by `WizardService`; deleted whole by `delete_channel` (`delete_owned_channel`) | `signup_wizard_records.signup_channel_id` |

**A signup's buttons and menus are taken down by edits, in four jobs, and none of them stops its
lane where Discord refuses.** `signup_views` names the ids in one place: the first question's Cancel
Signup id (`WITHDRAW_ID`) and what every other question's buttons and menus begin with
(`QUESTION_PREFIXES`, from which each question builds their ids), the review panel's three
(`REVIEW_IDS`) and what the correction choices begin with (`CORRECTION_PREFIX`), with
`is_signup_channel_button` and `is_review_button` saying which a closing and a fresh panel take
down. `take_answer_buttons`, a job of `signup.answer` after the answer is saved, leaves an answered
question only its Cancel Signup, by the id of the message the press or pick came from
(`replace_view`); a typed teammate or notes answer carries no such id, so the channel is read back
for that question's answer button (`take_buttons_down`). `take_choices_down`, a job of
`signup.recollect`, takes a chosen correction's field buttons off by the id the press carried.
`post_panel`, where it replaces an earlier panel, reads the channel back and takes the earlier
panel's buttons and any unchosen choices down before it posts the fresh one, and `close_signup` does
the same for every signup button once it has locked the channel. Each takes down through a helper
that catches `discord.HTTPException` by name and hands back what Discord refused or found gone
instead of raising; the job turns that into its lines under Signup in the log channel and goes on
with the answer, the fresh panel, the next question, the prompt to re-submit or the lock and
deletion, as the specification has it [SGN-WIZ-061]. The reading back is the exception to
`architecture.md`'s rule against scanning a channel, and the lane going on past a refusal its
exception to "A job that fails stops its lane"; both, and their reasons, are there.

**The latest review panel is known by an id the row keeps, not by reading the channel.** Which
presses on a replaced panel are refused is the specification's [SGN-REV-014, SGN-REV-016]. `post_panel` records
the message carrying the fresh panel's buttons in `signup_wizard_records.review_panel_message_id`, in
the save that marks its job done, and the button (`AdminReviewView`) and the check of each of the
three changes compare the pressed message's id with it (`panel_superseded`). The kept id serves to
tell a press apart, not to take buttons down: a fresh panel still reads the channel back for those
(`post_panel`), because earlier panels and earlier correction choices whose buttons stayed through a
refusal by Discord keep no id. The latest choices' id is kept for the same purpose, to tell a press
apart and not to find buttons. Each id belongs to the channel it was posted in: a signup that takes
the row over in a new channel (`save_wizard_row_on`) clears it, the choices' time with theirs. For
the panel, the pressed message's channel is also compared with the row's `signup_channel_id`, as a
second ground, so that a panel in the old channel is told apart while the new panel is not yet
recorded. The two grounds are judged apart and each stands only where both its sides are known: the
message ground needs a recorded id and a pressed message's id, the channel ground a recorded channel
and a pressed channel. A row with no id is therefore still judged on the channel, which is the very
case of a row just taken over; a press carrying no id for a side is not judged on that side.

**The information message is plain text, divided where it is long.** Discord notifies no one for a
mention inside an embed, so the message is text, as the signup specification
has it [SGN-WIN-027], and the signup channel needs no Embed Links (`POSTING_NEEDS` is View Channel
and Send Messages). Plain text holds 2,000 characters a message, which a league with many slots
outruns, so `post_standing_parts` divides it between its blocks (`chunk_message` with `records`) and
puts the Sign Up button on the last part, where a driver's eye ends. A part Discord refuses after
others went up raises `StepFailedOnDiscord` with their ids in its `result`, which the job keeps, so
the next try takes them down through `remove_kept` before it posts again; the specification's rule
for a discard follows from the same kept result. Every close plans one `delete_button` job, which
takes every part down from the channel they were posted in (`delete_standing_parts`, one bulk
request where Discord allows). *Rejected:* the embed with only the ping moved to a line of message
text above it, which holds a longer text in one message but keeps the Embed Links need. Whether the
bot can ping the role is a need of its own beside the posting needs (`ping_needs`, in
`channel_uses`), so that the commands and checks the specification names [SGN-SET-019]
refuse a role that would be shown and not pinged. The need carries the second way out every refusal
for it offers, `/signup open`'s included, so that core words only what it is handed and the way out
is worded once; where another permission is missing beside it, the refusal offers it for its own
permission alone (`other_ways_out`), since it answers nothing else.

**The information message and the closed notice are the window's two standing posts**, and the
channel always shows one or the other: an opening takes the notice down only once its message is up
(`delete_closed`), from the channel the notice was posted in, and a close takes the button down
before it posts the notice, from the channel the button was posted in
(`planned_by_a_member_s_close`'s docstring), the notice going up in the signup channel as it stands when the post runs, read in the
step and not frozen when the close is planned (`window_close_steps`' docstring), as the
specification has it [SGN-WIN-050]. A notice standing in another channel when
`/signup channel` moves the signup channel while signups are closed is carried in the opening's
order: posted anew in the new channel (`CARRY_CLOSED`), then taken down from the old one in a step
of its own (`DELETE_CARRIED_CLOSED`), so that, once the copy is up, the channel is never empty. An
opening takes down the notice `post_info` found held as it ran, not the one its plan read when it
was asked, since a carry may have moved it between. One function posts the information message,
`information_post.post_information`, for `signup.open` and for `/signup channel`, so a window moved
to a new channel shows what an opened one does. It reads the close time through `close_time_ahead`
on the queue's clock, so a time already passed is shown as none.

**A driver's channel is a bot-owned channel**, handled as `architecture.md`'s table of the kinds of
post ("Posting to Discord") has one. The review panel notifies the driver whose signup it is and
nobody else, a fake driver's panel nobody, since what it quotes may read as a mention
(`test_the_review_panel_notifies_no_group`,
`test_a_fake_driver_s_review_panel_notifies_nobody`).

**A departure is a line, not a post:** `signup.member_left` writes it in its `leave` save, naming a
placed driver from their signup for the live season, as the specification asks [SGN-DAT-014].

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### The hooks signup signs up to

Signup declares no hook of its own. Core declares them and signup subscribes in `wiring.py`; where
several modules join a hook the entry point calls the function in its order.

| Hook | Signup's function | What signup does |
|---|---|---|
| `starting` | `wiring.start_up_steps` | its three start-up steps (above) |
| `base_role_changed` | `SignupModuleService.move_base_role_overwrite` | carries the signup channel's overwrite to the new base role, while the module is off as well where a kept channel stands that no other setting holds |
| `configuration_confirmed` | `configuration_confirmed_on` | the season's copy of the settings, in the confirmation's save |
| `confirmation_refused`, `configuration_faults_read` | `signup_prerequisites.confirmation_refusals`, `configuration_faults` | what a season's placements review, approval and configuration lack while signup is on |
| `review_sections_read` | `review_section` | signup's section of a season review |
| `driver_names_read` | `driver_names` | each driver's signup to the season asked about, else their latest, as name and username: the nationality is the driver's, which core reads from the profile |
| `driver_turned_down` | `driver_turned_down_on` | the approval of the driver's signup withdrawn |
| `driver_account_changed`, `driver_account_changed_steps` | `driver_account_changed_on`, `held_channel_moves.held_channel_steps` | the held channel's wizard row re-keyed in the save; its timer and permissions moved after it |
| `season_end_closes`, `drivers_returned`, `driver_returned_jobs`, `season_end_steps` | `closing_steps`, `window_changes.season_end_steps` | the window closed at a season's end, each returned driver's wizard ended, told and their channel closed |
| `season_deleted`, `bot_packed` | `season_deleted_on`, `bot_packed_on` | see "The database" |
| `channel_uses_read`, `setting_channels_read` | `channel_uses` | the channels signup holds: `channel_uses` only while it is on, `setting_channels` whatever its switch |
| `held_messages_read` | `signup_module_service.held_messages` | the ids of every part of the information message, the closed message, the review panels and the correction choices it holds, in any season and whatever the switch, which the test-mode purge leaves |
| `fingerprint_areas_read` | `fingerprint_areas.fingerprint_areas` | its channel, window, settings and slots in the season's fingerprint, whatever its switch |
| `in_memory_state_cleared` | `signup_views.clear_pending_reasons` | drops the pending reasons |
| `fake_signups_ready_read` | `fake_signups.fake_signups_faults_on` | the faults that stand in the way of signing fake drivers up, as values, whatever the switch says: the module off, or else unconfigured, or else signups not open and no availability slot |
| `signed_up_read` | `signup_module_service.signed_up_on` | which of the accounts asked hold any signup record, in any season, approved or rejected, and whatever the switch says; a wizard begun and abandoned leaves none |
| `fake_signups_approved` | `fake_signups.fake_signups_approved_on` | the signup each fake driver would have made, recorded with default answers to the open window and approved, the driver moved through Pending Signup Completion and Pending Admin Approval to Unassigned by core's `transition_on`, and the nationality it gave made the driver's, and the audit records handed back |

Signup's switch is the keyed hook `ModuleService.register_switch` under `"signup"`. Three of the
subscribers that write in a save core calls them in whatever the switches say read signup's switch
themselves and do nothing while it is off: the confirmation's copy (`configuration_confirmed_on`),
the turn-down (`driver_turned_down_on`) and the account change (`driver_account_changed_on`;
`test_a_held_channel_stays_while_the_signup_module_is_off`). A season's end returning its drivers
(`drivers_returned_on`), the season's delete and the pack write whatever the switch says, reading
none. The names a signup gives, the channels, the fingerprint and the accounts that hold a signup
(`signed_up_on`, a signup being kept whatever the switch says) and the messages it holds
(`held_messages`, a post held whatever the switch says) read none either, as their
docstrings say (`driver_names`, `channel_uses`, `fingerprint_areas`): a signup kept still names its
driver, and rows and channels held are held off or on.

**The helper's signup is a record and three moves, never the wizard.** `/test-mode roster
sign-up-bulk` is core's command, and core creates the drivers it does not already hold; a kept
fake driver at Not Signed Up is signed up where it stands. Signup's subscribers read on the
connection the save holds (`slots_on`, `config_on`, `window_state_on`), as the save judged them,
write the signup's own tables through `save_record_on` and `mark_approved_on`, and move the driver
only through core's `transition_on`, so that no other path writes a driver's state. The one other
write to core's driver is the nationality, which `mark_approved_on` makes through core's
`set_nationality_on` on the same connection. No channel,
wizard row, panel, role, post or timer is made [SGN-TST-023].
The approval subscriber **raises** where the module is off or no window is open: core has refused
the command before its first write on those faults, so that state in the save is a bug or a race,
and the queue's own failure path (the stopped lane) is there for it, rather than a quiet success or
a refusal after drivers were created (`fake_signups`' docstring). The readiness subscriber answers
whatever the switch says, and names the switch alone while it is off, the command being refused
while the module is off (core specification, "Fake drivers and rosters").

### Core holds no rule of signup's

**Core reads what signup lacks for a season only through the two hooks signup signs up to**
(`signup_prerequisites`): `confirmation_refusals` refuses a season's approval and withholds the
placements review's Approve button on the signup channel [SGN-MOD-032], and `configuration_faults`
names every fault of signup's part of the configuration (the channel, the league's two roles, judged
on the server). Both judge the channel against `channel_needs`, stated once, through
`judged_presence`, so a channel the server could not be asked about is not refused, and with no
server handed only whether it is set is judged. The wording is each reader's own:
`configuration_faults` lays the channel's line in core's shared `channel_fault` (which also words a
channel of no division), while `confirmation_refusals` words the review's and the approval's lines
itself, since after the configuration is confirmed an unusable channel's line must say to give the
bot the permissions and never offer `/signup channel`, which `channel_fault` always offers. Both
read signup's switch and hand nothing while it is off, and neither catches a fault in reading, which
reaches the caller's own failure path. The placements review and the approval judge the channel
alone, since confirming the configuration already judged the roles and fixed them
(`signup_prerequisites`' module docstring). Core's season checks neither import signup (the
`core-uses-no-module` contract) nor name its tables (`TABLE_OWNER` in
`tests/repository/test_architecture_rules.py`). Pinned by
`test_the_signup_module_lacks_only_its_channel_while_it_is_on` and
`test_the_builder_signs_signup_up_to_a_confirmation_refused_after_results`.

### What signup reads of core

A driver's status and profile through `DriverService`, the accounts a driver holds through
`accounts_of_profile`, drivers by state through `drivers_in_states`, the live season's stage through
`live_season_stage_on`, the league's roles and tiers through `ConfigService`, and the track registry
through `track_service`. The base role is also what decides who may be picked as a preferred
teammate, as the specification has it [SGN-WIZ-038], read as the pick is judged, the member
themself being asked of the league's server (`league_guild`). A league manager's tier at the
review's buttons is `_may_review_signup`'s one question of core's `is_league_manager` ("Errors and
failures", below).

### The dependency table and the image module

Signup needs no other module (`NEEDS`, `core.md`, "The dependency table") and uses none: the
`signup-uses-no-other-module-but-image` contract allows the image module, and signup imports nothing
of it. Core names a driver from their signup through the `driver_names_read` hook above. Core's own
reader (`core/services/drivers/driver_names.py`, not signup's `driver_names` subscriber) merges the
answer with the profile and test-mode fields it holds. The builder hands the hook to image, results
and attendance, and each asks the reader with it, so that none reads a signup record.

Whether a nationality is asked is the image module's switch, which signup reaches through core's
`read_nationality_collected` and the drawing it is handed, never by importing image. The signup
wiring hands the bot's drawing to the services that ask (the wizard's start, the information post
and its callers, the review section's partial), and the config view, a cog, reads it off the bot,
so that no signup service looks the drawing up on the bot. *Rejected:* a setting of signup's own
beside the image switch, since a league without signup would be counted as collecting a nationality
nobody asks for, and two switches would disagree.

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures".

| Starting point | Signup's part |
|---|---|
| A command, button or form | the base classes and `report_failure`; a refusal is `refuse`, one reply and one line |
| A change | its check refuses a member's request and drops the bot's where the work is no longer due; a job that fails stops its lane, with Retry and Discard |
| A timed job | the scheduler's job runner: each callback asks its change |
| A start-up step | the sweep's containment (`framework.md`, "Start-up"); inside `recover_gone_channels` and `recover_correction_timeouts`, one driver's ask failing stops none of the others, while `recover_held_channels`' loop over the holds and `recover_wizards`' over the expiries catch nothing |

**Refusals are raised and caught by name.** A setting's save raises the framework's `Refused` where
what its check judged has gone (`NOT_CONFIGURED`, a slot no longer there); a driver's transition the
state machine refuses is `InvalidDriverTransition`, caught by name and read as the driver having
moved on (`test_the_state_machine_s_refusal_is_read_as_the_driver_having_moved_on`); a Discord
refusal is caught as `discord.HTTPException` (or `discord.NotFound` where a channel already gone is
nothing to do) and turned into `StepFailedOnDiscord` for the queue to stop on, or named where the
job's rule says so.

**`_may_review_signup` has no catch-all.** The review panel stands in the driver's own channel, so
the tier check is all that keeps a driver from approving themselves; a fault reading the
configuration reaches the press's handler, `LeagueView.on_error`, which tells the member and records
the failure, and grants nothing. Read as a refusal, the fault would hide behind "Insufficient
permissions"; read as a grant, anyone could act on a review (its docstring;
`test_a_signup_review_refuses_when_the_config_cannot_be_read`).

**The catch-alls** sit in the places `architecture.md` allows: the press that asks a manager's
reason as a change hands any fault to `report_failure` itself (`signup_views`, place 1); the
wizards' start-up catch-up asks each driver's ending and lapse in a loop that one failure never
stops (`recover_gone_channels`, `recover_correction_timeouts`, place 2). The switch-off's
`narrow_overwrites` is one job of a queued change that narrows each role's overwrite in a loop,
logging and stepping over one it cannot change, for the reason `signup_off_change`'s module
docstring gives: a channel with a stale overwrite is put right by hand, a module left half-off is
not. The switch-on's
`_take_back` does the same in a loop over the targets it set, so that one refused set-back leaves
the rest still taken back (its docstring), and the league told of what was left (the module's
docstring). The architecture check accepts each as a catch-all inside a loop; neither is one of the
six places as `architecture.md` words them.

**What a restart does to interrupted work** (the core specification's "When the bot stops"):

- **a change cut off** is finished by the queue from its first job not done, so a close cut off
  after returning its drivers still tells each and closes their channels once;
- **a close time, an expiry, a correction's lapse or a hold that fell due** is caught up, as above;
- **a signup whose channel was deleted** while the bot was down is ended;
- **the buttons and menus** of every signup view answer again, through the persistent
  views registered at start-up.

---

## Constraints a later reader might tune away

Each is stated where it lives and pinned by the test named.

| Constraint | Stated in | Pinned by |
|---|---|---|
| A season has one open window | the index's comment in `001_baseline.sql` | `test_a_second_open_window_is_refused` |
| The switch-off keeps the channel, the slots and settings, and the closed notice's place | `switch_off_on`'s docstring | `test_the_channel_is_kept_and_its_permissions_narrowed`, `test_time_slots_and_settings_stand_again_after_a_re_enable`, `test_the_closed_notice_is_kept_in_view_across_switching_signup_off_and_on` |
| The switch-off leaves @everyone's deny, the bot's view and the base role's overwrite standing, and narrows only the manager role and the league admin role | `signup_off_change`'s and `signup_channel_narrowed`'s docstrings | `test_the_switch_off_leaves_the_channel_hidden_and_stops_the_league_roles_posting` |
| A switch-on that does not go through leaves nothing of its restore on the channel | `module_switch_settings`' docstring | `test_a_restore_discord_refuses_part_way_leaves_signup_off_and_takes_back_what_it_set`, `test_a_save_that_faults_after_the_restore_takes_the_permissions_back` |
| The switch-on sets the bot's overwrite before everyone's and takes back in reverse | `module_switch_settings`' docstring | `test_signup_switched_off_and_on_again_comes_back_on_with_the_bot_still_seeing_its_channel`, `test_a_restore_discord_refuses_part_way_leaves_signup_off_and_takes_back_what_it_set` |
| The switch-on creates a configuration row only where none stands | `module_switch_settings`' docstring | `test_re_enabling_signup_keeps_a_standing_row` |
| The time slots are fixed as signups first open, not as the configuration is confirmed | `slots_open_to_change`'s docstring | `test_a_season_confirmed_with_no_slot_can_be_given_one_and_open_signups`, `test_slot_add_is_refused` |
| A slot is removed by its identity, not its rank | `signup_settings`' docstring | `test_removing_slot_n_twice_removes_one_slot` |
| A driver's availability is stored by slot identity, never by ordinal | `AvailabilitySlot`'s docstring | `test_no_display_ordinal_is_ever_stored` |
| A league holds 25 slots at most, as many as the availability menu can list | `MAX_SLOTS`' comment | `test_a_league_s_25_slots_can_all_be_picked_at_once`, `test_a_signup_command_refusal_is_answered_as_before_and_recorded` |
| A typed availability is refused, a fake driver's too | `judge_answer`'s docstring | `test_a_slot_s_number_typed_is_refused` |
| The availability view is registered with no slots, a pick carrying its own ids | `PickAvailabilityView`'s docstring | `test_the_builder_registers_the_availability_menu_s_view`, `test_the_time_slots_picked_are_kept_in_chronological_order` |
| `/signup channel` judges the new channel against all its needs (`channel_needs`: posting, the ping where the role cannot be mentioned, and the Manage pair) and the old one for the Manage pair before the save, and fails where the server is not to hand | `channel_setting`'s docstring | `test_signup_channel_refuses_a_channel_lacking_what_the_bot_needs_before_anything_is_edited`, `test_a_signup_channel_change_is_refused_as_it_starts_where_its_channel_can_no_longer_be_used`, `test_a_fault_saves_no_channel_and_says_to_run_it_again` |
| The new channel's overwrites are set before the old one's are cleared | `channel_setting`'s docstring | `test_moving_the_signup_channel_sets_the_new_before_clearing_the_old` |
| A signup channel gone is replaced though the configuration is fixed | `channel_setting`'s docstring | `test_a_signup_channel_deleted_mid_season_is_replaced` |
| A channel replaced while signups are open carries the Sign Up button | `channel_setting`'s docstring | `test_a_signup_channel_replaced_while_signups_are_open_carries_the_sign_up_button` |
| A channel replaced while signups are closed carries the closed notice, posted before the old one is taken down, and an opening takes down the notice standing as it posts | `channel_setting`'s and `window_changes`' docstrings | `test_a_move_while_signups_are_closed_carries_the_closed_notice_across`, `test_an_opening_takes_down_the_closed_notice_a_move_carried_since_it_was_asked` |
| A held channel is deleted on time with signup off | `channel_delete_change`'s docstring | `test_a_held_channel_is_deleted_while_signup_is_off`, `test_switching_signup_off_keeps_a_held_channel_s_deletion` |
| The held channels' start-up step runs with signup off, the wizards' does not | `recover_held_channels`' docstring and the wiring's comment | `test_a_held_channel_due_while_signup_is_off_is_deleted_on_start`, `test_a_restart_while_signup_is_off_ends_releases_and_expires_no_signup` |
| The league lane's disarm leaves a closing's deletion standing | `cancel_wizard_timers`' docstring | `test_the_closing_s_deletion_survives_the_disarm_whichever_lane_runs_first` |
| A notice refused on the driver's lane stops that lane alone | `closing_steps`' docstring | `test_a_closing_notice_asked_back_runs_on_the_driver_s_lane_and_a_refusal_stops_only_it` |
| The undiscardable jobs | each job's `undiscardable` reader | the tests of "The steps that cannot be discarded" |
| The review panel is divided, and a retry posts its parts once | `post_review_panel`'s docstring | `test_the_worst_case_panel_is_posted_in_parts`, `test_a_divided_panel_retried_posts_its_earlier_parts_once` |
| A skipped question takes no step number, and a correction's question carries none | `step_number`'s and `question_heading`'s docstrings | `test_the_steps_a_driver_is_shown_run_without_a_gap`, `test_the_second_preferred_team_keeps_the_first_s_number`, `test_a_question_asked_again_carries_no_step_number`, `test_the_later_messages_of_a_correction_carry_no_step_number` |
| A correction's choice is judged at the press | `review_changes`' docstring | `test_a_choice_pressed_in_time_counts_though_it_runs_after` |
| A reserve is not offered Preferred Teams among the correction choices | `_fields_asked`'s docstring | `test_the_choices_offer_only_the_fields_the_signup_asked` |
| A correction goes on only to a question its answer newly asks | `_next`'s docstring | `test_a_reserve_corrected_to_full_time_is_asked_their_preferred_teams`, `test_a_driver_type_answered_as_it_stood_ends_the_correction` |
| A driver corrected to reserve keeps no preferred teams | `submit_change`'s docstring | `test_a_full_time_driver_corrected_to_reserve_loses_their_preferred_teams` |
| A press where no choices stand, or on an earlier request's choices, is refused | `choose_change`'s docstring | `test_a_choice_left_from_an_earlier_request_is_refused`, `test_a_choice_pressed_before_the_new_choices_are_posted_is_refused` |
| A reserve's panel says the preferred teams were not collected, never "No Preference" | `_format_review_panel`'s docstring | `test_the_teams_line_tells_never_asked_from_no_preference` |
| A restart releases every driver awaiting a correction choice | `recover_correction_timeouts`' docstring | `test_a_restart_reverts_even_within_the_five_minutes` |
| Only the review panel last posted acts: a press, or a change asked, from an earlier panel, or from a channel the signup has left, is refused; each ground stands only where both its sides are known | `panel_superseded`'s docstring | `test_a_signup_already_actioned_or_its_panel_replaced_is_refused`, `test_a_reason_typed_after_the_signup_moved_on_is_refused_and_recorded`, `test_an_approval_asked_from_a_replaced_panel_is_refused_as_it_comes_up_to_run` |
| A refusal to take a signup's buttons down is a line and never a stop of the lane | `closing_steps`', `take_buttons_down`'s and `replace_view`'s docstrings | `test_buttons_discord_will_not_remove_are_noted_and_the_closing_goes_on`, `test_an_answered_question_discord_will_not_edit_is_noted_and_the_answer_stands`, `test_an_earlier_panel_discord_will_not_strip_is_noted_and_the_fresh_panel_stands`, `test_choices_discord_will_not_remove_are_noted_and_the_driver_is_still_asked_again` |
| Every button and menu a signup channel carries is one its closing takes down | `is_signup_channel_button`'s docstring | `test_every_button_a_signup_channel_carries_is_one_its_closing_takes_down` |
| A close time already passed counts as none to a league, though the close timer and the restart still act on it | `close_time_ahead`'s and `close_time_settings`' docstrings | `test_close_is_refused_only_while_its_close_time_is_still_to_come`, `test_it_replaces_a_close_time_already_passed`, `TestModify::test_it_is_refused_when_nothing_is_armed`, `test_the_close_timer_and_a_restart_past_the_close_time_ask_the_close`, `test_a_close_time_missed_while_down_closes_on_start` |
| No Sign Up button is posted in a replaced channel while a close's notice waits, and the notice reads the signup channel as it runs | `channel_setting`'s and `window_close_steps`' docstrings | `test_a_signup_channel_replaced_while_a_close_s_notice_waits_posts_no_sign_up_button`, `test_a_stopped_closed_notice_retried_after_the_channel_is_set_posts_in_the_new_channel` |
| The close timer closes only where the stored close time has come | `close_when_due`'s docstring | `test_a_close_time_cancelled_does_not_close_signups` |
| A fault reading the configuration at a review's button grants nothing | `_may_review_signup`'s docstring | `test_a_signup_review_refuses_when_the_config_cannot_be_read` |
| A real driver's typed teammate is refused; a fake driver's is kept | `judge_answer`'s docstring | `test_a_real_driver_picks_their_teammate_and_a_fake_driver_s_is_typed` |
| A pick is judged against the server and the base role as they stand on its turn | `wizard_answers`' module docstring | `test_a_member_who_loses_the_base_role_before_the_pick_s_turn_is_refused` |
| Only Discord's not-found says a picked member has left; any other failed lookup is a fault | `wizard_answers`' module docstring and `_picked_member`'s | `test_a_member_who_cannot_be_looked_up_stops_the_pick_rather_than_refusing_it` |
| One registration serves both forms of the teammate question | `PickTeammateView`'s docstring | `test_the_builder_registers_the_teammate_picker_s_view` |
| Core's season checks read signup only through its hooks | `signup_prerequisites`' docstring | `test_the_signup_module_lacks_only_its_channel_while_it_is_on` |
| A pending reason is cleared, and its lapse cancelled, on a pack or reset | `clear_pending_reasons`' docstring | `test_a_reset_cancels_every_pending_lapse_and_none_fires_after` |
| `/signup cancel`'s pending-reason refusal is made at the ask and the form's submit, never in the change's check | `reason_pending_for`'s and `cancellation_refusal`'s docstrings | `test_a_button_pressed_after_a_cancellation_is_asked_lets_it_go_ahead`, `test_a_cancellation_is_refused_while_a_manager_awaits_a_reason` |
| Each kind of signup ending has its own queue key, so one asked behind another of the driver is judged at its turn, not refused as a repeat | `end_key`'s docstring | `test_a_withdrawal_asked_behind_an_expiry_that_proves_not_due_goes_through`, `test_an_ending_asked_behind_another_that_ends_the_signup_is_refused_at_its_turn`, `test_a_cancellation_asked_behind_an_expiry_that_proves_not_due_still_cancels` |
