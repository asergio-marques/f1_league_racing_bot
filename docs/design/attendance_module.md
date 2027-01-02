# Attendance — why the code is shaped as it is

This file says how the attendance module's code is laid out and why: its tables, its services and
its command group, its changes on the queue, its timed work and start-up, what it posts, how it
meets core, results and the image module, how it fails, and the constraints a later reader might
tune away. Every path is under `src/leaguebot/` unless it says otherwise.

It cites rules rather than restating them. What binds every module is `architecture.md`'s, cited by
the number of its rule, or by a section's heading where the whole section is meant; core's side of a
seam is `core.md`'s; what a league sees is the attendance specification's
(`docs/specs/attendance_module_specification.md`), cited by its rules' IDs. A constraint on one
function lives in that function's docstring, pinned by its test, and is named here only where the
shape depends on it. Where this file and the code disagree about what the code does, the code wins,
and the file is corrected at close-out.

---

## The database

Answers to `architecture.md`, "The database".

### Attendance's tables

Attendance owns six tables (`TABLE_OWNER` in `tools/lint/tables.py`), all declared in
`framework/db/migrations/001_baseline.sql`. Every one of them is written, as the bot runs, on a
connection the change queue or a core hook hands in.

| Table | One row is | Held to it by |
|---|---|---|
| `attendance_config` | the module's switch and its eight settings: the three lead times of the check-in (`rsvp_notice_days`, `rsvp_last_notice_hours`, `rsvp_deadline_hours`), the three penalties, and the autoreserve and autosack thresholds (null where off) | `CHECK (id = 1)`; every value but the thresholds is `NOT NULL` with a column default |
| `attendance_division_config` | one division's check-in channel, its attendance channel, the ids of its live sheet, every message of it in order, and the channel that sheet was posted in | keyed by the division |
| `driver_round_attendance` | one driver's attendance of one round of one division: the answer (`rsvp_status`, `NO_ANSWER` or a `CheckInAnswer`'s value, with no `CHECK` on the column) and when it was accepted, the reserve's placement (`assigned_team_id`, `is_standby`), whether the driver attended, the points that attendance conferred and the total after them, and the kinds of sanction noted on the row, the one carrying the total the driver was judged on (`sanction` and `sanction_also`, `SanctionKind`, a row keeping two where a driver moved to Reserve was then sacked on the same total, each check list tied to the enum by `test_an_attendance_row_s_sanction_kinds_match_the_enum`) and the seat the driver held for the round (`seat_kind`, `SeatKind`: `FULL_TIME`, `RESERVE` or `NOT_SEATED`, `NOT NULL` with no default, its check list tied to the enum by `test_an_attendance_row_s_seat_kinds_match_the_enum`), the seat as settled at the check-in's deadline, which every scoring goes by, and what a return after an auto-sack recorded: `total_cap`, the figure the total through the row is held to (null where none), and `sack_returned_at`, on a row noting `AUTOSACK`, the moment the driver was seated again in the division (null while the sack stands unanswered), tied to the note by a `CHECK (sack_returned_at IS NULL OR sanction IS 'AUTOSACK' OR sanction_also IS 'AUTOSACK')` | `UNIQUE (round_id, division_id, driver_profile_id)` |
| `rsvp_embed_messages` | a round's check-in call and what follows it: the call's message and channel, every message of the last notice and of the distribution's announcement with their channels, and `deadline_run_at`, the mark that the deadline has run | `UNIQUE (round_id, division_id)` |
| `attendance_pardons` | one pardon of one kind (`NO_RSVP`, `ABSENT` or `NO_SHOW`) on one attendance row, with its justification and who granted it | `UNIQUE (attendance_id, pardon_type)`, `CHECK` on the kind, `PardonType`, tied to it by `test_a_pardon_s_types_match_the_enum`; goes with its attendance row by cascade |
| `check_in_answers` | one press of a check-in button by a driver holding an attendance row: the answer, the moment it was pressed, `refused` (null where it was recorded as the driver's answer, otherwise an `RsvpOutcome` name) and `judged_against`, the lock moment the press was compared with (null for the maintainer's form, which no lock judges) | `CHECK` on the answer, `CheckInAnswer`, tied to it by `test_a_check_in_answer_s_values_match_the_enum`; no `CHECK` on `refused`, whose values live in `RsvpOutcome`; goes with its attendance row by cascade |

*Rejected:* a seventh table of returns, one row for each: it would take attendance past its six
tables (`TABLE_OWNER`) and need hooks of its own, where two nullable columns ride the delete and
merge hooks the table already has.

The switch is `attendance_config.module_enabled`, in attendance's own table. `attendance_enabled_on`
reads it on a connection, and the switch reader attendance registers with `ModuleService` is that
function (`register_switch`). A hook's subscriber and a change's check that need the switch read it
themselves, so none depends on the order the modules were built in.

### Attendance's own column on core's tables

`rounds.checkin_cleared`: one once no call is owed, either because the check-in clean-up has run or
because the call was given up with its deadline passed, or because the notice of a round called
off was given, at the cancellation or at the kept call timer's moment (never for a round ended as
not held, whose next-day clean-up must still take its call down), or because a division's or a
season's cancellation took down the call of a round raced or ended as not held. It is attendance's alone
(`OWN_COLUMNS`), and core reads none of it: what it means for a round is attendance's rule, and a round's status,
which is core's, is read and moved through core's functions. Attendance reads it in its own
services (`READS_OF_OWN_COLUMNS`).

### Who writes each table

The store that holds every write to each table [ARC-DAT-027]; the linter reads this table and holds the
code to it.

| Table | Written by | What it writes |
|---|---|---|
| `attendance_config` | `attendance_settings_store` | the switch-on: the row created naming only the flag, or, where one is stored, only the flag raised (below); the flag lowered, the settings kept; one column for each of the eight settings, in the setting's save |
| `attendance_division_config` | `attendance_settings_store` | each channel, by an upsert naming its one column, so setting one never blanks the other; the live sheet's message ids and the channel it was posted in; every sheet id cleared by a switch-off or a pack, the channels kept, so a returning module posts a sheet afresh and keeps its channels; a deleted division's row |
| `driver_round_attendance` | `attendance_record_store` | a round's rows as its call is posted (`open_rows`), each with the seat its driver holds; a driver's answer (`record_answer`), which opens a row, with the seat held at the press, only for a driver placed after the call, and never changes the seat of one already open; at the deadline, in one save, the reserves' placement and, for every row of the round's call, `seat_kind` again, the placement cleared when an amended round reopens its check-in; `attended`, `points_awarded` and `total_points_after`, the total held to the row's `total_cap` where one is set; `total_cap` on the rows a return holds and `sack_returned_at` on the notes it answers, followed by the one recompute, on the connection of the placement's save (`sack_return`); `sanction` and `sanction_also` (`note_sanction`), on the driver's latest scored row up to the round the sanction was judged at, which need not be the row of the round it is applied at, and which `_record_kind_on` finds; noting `AUTOSACK` also clears `sack_returned_at`, so a second auto-sack stands unanswered until the driver is seated again; a round's rows cleared when a call is given up (`clear_round`), and those of drivers the division no longer holds deleted when a call replaces one; a deleted round's and a deleted driver's rows deleted, and a merged driver's handed to the driver kept |
| `rsvp_embed_messages` | `check_in_call_store` | the call's row, and the lists of ids of the last notice and the distribution; `deadline_run_at`; a message forgotten as it comes down; a row deleted with its call, and so where a switch-off withdraws it (`check_in_withdrawn`, which reuses the take-down job), the answers and `rounds.checkin_cleared` then left as they stand; a deleted round's rows; every row cleared when the bot is packed |
| `check_in_answers` | `attendance_record_store` | a driver's answer and its history row, in one save (`record_answer`): the one function that writes both, pinned by `test_answer_rsvp_keeps_every_answer_with_its_time` for a press and `test_every_answer_of_a_paste_is_saved_at_the_time_the_form_read` for the form; a press refused at the lock, or repeating the answer held, with the reason and the lock moment judged against (`keep_refused_answer`), pinned by `test_every_refused_press_is_recorded` and, for a repeat, `test_pressing_the_button_already_pressed_is_a_no_op` |
| `attendance_pardons` | `attendance_pardon_store` | the pardons of a round's first approval; a round's pardons held, rewritten and put back by an amendment |
| `rounds.checkin_cleared` | `check_in_call_store` | raised when the check-in is closed, its call taken down, or the notice of a round called off given (`close_check_in`, and `give_up_check_in` where a call is given up, which leaves a round whose results are in or whose check-in is over already); lowered when an amended round reopens its check-in |

### The stored copies of derived figures

Attendance keeps three columns on `driver_round_attendance` that are a copy of something worked out
from other rows: `attended` (from the round's results), `points_awarded` (from the answers held, the
pardons and the penalties set) and `total_points_after` (the driver's running total through the
round). A driver's total is the sum of their rounds, held at the row's `total_cap` where a return
set one (`attendance_scoring.carried_total`, the one fold: the stored totals, the warning's
projection and the previews' scoring all go through it), but the sheet and the sanctions read the
copy, so a copy left behind would publish a figure worked out from an old one.

`total_cap` is a recorded fact and not a copy: no recompute works it out, and every re-score keeps
it. A return writes it on every row of the driver in the division from their latest scored row
through the last round raced before the return, so that the rounds the attendance specification
holds inside the figure, those raced before the return
[ATT-PTS-030], never take the driver past it however late they are approved (`sack_return`'s
docstring holds how "raced before" is read off the rounds). Points are never negative, so holding
each of those rows to the cap is taking the lower of the running total and the cap at each.
*Rejected:* the cap on the latest row alone, which lets a round raced before the return carry the
driver past the figure when it is approved after it.

`attendance_scoring.latest_totals_on` reads each driver's total at their latest scored round up to a
round's number. The sheet and the sanctions read the total through it, so the two
cannot disagree about a figure. The warning's projection is seeded from it and then carries each
driver's latest total forward through the rounds it simulates, each simulated round's own rows,
rebuilt in memory or read as stored, overriding it.

A re-score never changes which rows are scored: who a round charges is read from the rows alone
(`scored_rows`, below), so the row a total was judged on, and the sanction's notes on it, stay put
however a recalculation moves the figures. `seat_kind` is not one of these copies: it is the record
of the seat as settled at the deadline, written as the row opens and again at each deadline's run,
never kept in step with the seats, so no recompute is owed it.

One function recomputes them [ARC-DAT-017]: `attendance_recompute._recalculate_forward`. It rebuilds
the round asked, as much of its `attended` flags as the caller asks for (`recompute`: `"all"`,
`"round"` or `"none"`, its docstring says what each leaves alone), distributes the points of the
round and carries the total through every approved round after it, so that a stop leaves the copies
of all the rounds as they were or all of them carried. A round approved after a later one counts
toward the later round's total [ATT-PTS-024], which is why the report approval sets the round's
status before it records the attendance. Its callers:

| Caller | Mode | Pinned by |
|---|---|---|
| `AttendanceAfterReview.record_on`, a round's first approval | `"none"`, the flags having been recorded upgrade-only | `test_recording_a_round_carries_every_later_round_s_total_on_the_save_it_is_handed` |
| `AttendanceAfterReview.recalculate_on`, an amendment's approval | `"round"` | `test_the_amended_round_s_attendance_is_rebuilt_both_ways_on_the_save_it_is_handed` |
| `AttendanceAfterReview.recalculate_on(rebuild=False)`, a points amendment's approval at each division's latest approved round | `"none"`: it changes nobody's attendance, so a driver recorded as attending a round whose results hold no row for them stays attending | `test_a_points_amendment_keeps_a_driver_recorded_as_attending_the_latest_round` |
| `sack_return.seats_committed_on`, inside the save of the placement that seats an auto-sacked driver again, from the driver's latest scored round | `"none"`: it changes no attendance, only the totals, through the caps it has just written | `test_a_driver_auto_sacked_and_seated_again_has_their_total_set_under_the_limit` |
| the sync's save (`attendance.sync`) | `"all"` | `test_a_sync_recalculates_from_the_named_round_on_and_leaves_earlier_rounds_alone` |
| a penalty's save while the season is ongoing (`penalty_recalculation`), once for each division, through the sync's per-division save (`recalculate_division_on`) | `"all"`, from the division's first approved round | `test_a_penalty_changed_mid_season_recalculates_every_approved_round_as_a_sync_would` |

Neither the recompute nor the distribution it calls opens a connection or commits: each is handed
the save's, so a call handed none is refused by the type check and not lost on close.

*Rejected:* one total for the season in place of a total at each round: each round's copy is kept
so that a figure that looks wrong can be traced round by round, which a flattened one cannot be
(`distribute_attendance_points`' docstring). *Rejected:* a recompute whose steps each open and
commit a connection of their own, which a stop leaves right up to one round and stale from the
next (`_recalculate_forward`'s docstring).

### The packaged defaults are written by the first switch-on

The module's packaged settings are the column defaults of `attendance_config`. The switch-on's save
writes `INSERT INTO attendance_config (id, module_enabled) VALUES (1, 1) ON CONFLICT(id) DO UPDATE
SET module_enabled = 1`, naming the flag alone. A first switch-on, with no row, leaves the eight
values to the schema, and the defaults live in one place; a later one finds the row and raises the
flag, so a module turned off and on again comes back with the values it was left with [ARC-MOD-026].
*Rejected:* `INSERT OR REPLACE`, which deletes the stored row and writes the defaults over the
league's settings. `get_config_or_defaults` reads the same defaults off the schema where no row is
stored, so a read creates no row, and so do `windows_on` and the previews' `default_penalties_on`,
all three through `config_defaults_on`, the one read of the schema's defaults. The read hook of the
leads core asks for as a round is armed writes nothing [ARC-MOD-007]
(`attendance_hooks.round_leads`). Pinned by
`test_re_enabling_attendance_keeps_the_league_s_settings`,
`test_enabling_attendance_leaves_the_schema_s_own_defaults`,
`test_a_league_holding_no_configuration_reads_the_schema_s_defaults` and
`test_reading_a_round_s_window_writes_nothing`.

### Links, and what stops a delete

Attendance's tables refer to `rounds`, `divisions`, `driver_profiles` and `team_instances` with no
delete action, so every path that removes one of those removes attendance's rows first, which is
what attendance signs up to core's delete hooks for. Inside attendance only the pardons and the
check-in answers go by cascade, from their attendance row.

| Hook | `attendance_hooks`' function | What it does |
|---|---|---|
| `rounds_deleted` | `rounds_deleted_on` | deletes the rounds' attendance rows, with their pardons and answers, and their call rows |
| `divisions_deleted` | `divisions_deleted_on` | deletes the divisions' channel rows |
| `profiles_deleted` | `profiles_deleted_on` | deletes the drivers' attendance rows, with their pardons and answers |
| `profiles_merged` | `profiles_merged_on` | moves the absorbed driver's attendance rows onto the one kept |
| `bot_packed` | `bot_packed_on` | clears the call rows and every sheet id, so that nothing edits a message of a server the bot has left |

Each works on the delete's own connection [ARC-DAT-019], so the rows go with the thing they belong
to or not at all. Turning attendance off deletes none of its rows: it lowers the flag, keeps the
settings, the divisions' channels and the answers, and clears only the divisions' sheet message ids,
which name messages the module posted and are not configuration (`switch_off_on`).

### What a restart loses

Nothing the database holds. A call, its answers, the reserves' placements and the marks that the
deadline has run and the check-in is over are rows. What a restart leaves to be done is found from
them, or from the queue's records, by the start-up steps ("Timed work and restarts"). The buttons of
a call are in the memory of the process: they are made again at start-up for every call that stands.

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out". Attendance's code sits in
`attendance/cogs/`, `attendance/services/`, `attendance/stores/` and `attendance/models/`, beside
`attendance/wiring.py`.

### Services, by topic

Attendance's services are grouped by topic into six packages under `attendance/services/`
[ARC-LAY-013]. They are module functions, named for the topic. The table names a service by its
file.

| Folder | Services | Chiefly writes, through the stores |
|---|---|---|
| `check_in/` | `attendance_config_service` (`AttendanceService`: the settings, a round's rows and the call's row read, an answer judged, and `rsvp_lock`, `lock_moment` and `derive_checkin_deadline`, the rules of the lock, of the moment it is judged against and of the deadline), `check_in_answer_changes` (an answer asked as a change, and the form's paste), `rsvp_service` (the embed built, the roster, the reserves distributed against the seats the deadline's job carries, the seats recorded again at the deadline, `retake_seats_on`, the last notice's text, the call's graphic), `check_in_restyled` (the call's picture drawn again after a restyle of the dates), `check_in_record` (the audit of a round's check-in, read before a call comes down), `check_in_answer_history` (every press of a round's call, read on its own connection and written to nothing, for `/attendance answers`), `check_in_leads` (the check-in's leads, and `check_in_moments`, the moments they and the recovery and amendment rules all read), `check_in_recovery` (start-up: it asks the queue), the check-in's four changes, below, and the withdrawal a switch-off asks (`check_in_withdrawn`) | `driver_round_attendance`, `check_in_answers`, `rsvp_embed_messages`, `rounds.checkin_cleared` |
| `scoring/` | `attendance_scoring` (who a round charges, `scored_rows`, from each row's recorded seat, who attended, the points a round confers and each driver's latest total, `latest_totals_on`, and the one fold of a total, `carried_total`), `attendance_recompute` (the one recompute of the stored copies, and what stands in the way of a recalculation), `attendance_pardons` | `driver_round_attendance`, `attendance_pardons` |
| `sanctions/` | `attendance_sanctions` (who is owed one, at which round, and its save), `sanction_warnings` (the read-only projection of the sanctions a change would apply, and its lines), `sack_return` (the total set when a driver the auto-sack removed is seated again, below), `attendance_sync_change` (`/attendance sync`, its cards among its jobs) | `driver_round_attendance` (the kind of sanction, `sanction` and `sanction_also`; `total_cap` and `sack_returned_at` at a return); the placement itself is core's, written on the handed connection |
| `sheet/` | `attendance_sheet` (the rows, the graphic and its posting), `sheet_posting` (the `post_sheet` job, and the opening and final sheets), `sheet_redraw` (the live sheet posted again on a cancellation of any scope) | `attendance_division_config` (the sheet's id and its channel) |
| `settings/` | `attendance_settings` (the eight), `penalty_recalculation` (a penalty changed while a season is ongoing), `channel_settings` and `division_channels` (the two channels), `module_switch_settings` (the switch), `config_defaults` (`config_defaults_on`, the one read of the schema's defaults), `penalties` (`stored_penalties_on`, `default_penalties_on`, `penalties_on`: the one read of the three penalties for every reader that scores with them, the scoring, the warnings' projection, a penalty change's warnings and the previews, each deciding what no configuration means to it) | `attendance_config`, `attendance_division_config`; through the sync's save, the recalculation's and the sanctions' tables |
| `hooks/` | `attendance_hooks` (the deletes, the round's leads, the review's section and lines, and the messages it holds for the test-mode purge), `attendance_after_review` (the review's share, below), `cancellation_notice`, `preview_sources` (`AttendancePreviewSources`, the check-in deadline the image module's previews draw, the order its sheet lists drivers in after a round, whether a round sanctions anyone, the sanctions `sanction_owed` owes the totals the attendance preview fabricates, the cases a round is scored by through `_net_points` at `penalties_on`'s penalties or the defaults where they confer nothing, and its scoring of the cases chosen, folded through `carried_total`), `test_mode_steps`, `round_progress` (its progress of each round for `/season status`), `fingerprint_areas` | the rows of the delete hooks |

**The check-in is four changes, each in a file of its own,** with the file that holds the steps an
amendment plans over them and the file they share; a fifth, the withdrawal, is asked by a switch-off
alone:

| File | Holds |
|---|---|
| `check_in_call` | the call: its hand-post refusal and judgement, the call's steps and change, and what closes a check-in |
| `check_in_last_notice` | the last notice's steps and change |
| `check_in_deadline` | the deadline's steps and change: the reserves placed, the call locked, the placements announced, and a round's deadline with no call standing |
| `check_in_clean_up` | the clean-up's steps and change, and the take-down of a call: for a cancellation, an amendment and a call's failure |
| `check_in_amendment` | the amendment's steps and its three events, and `/test-mode advance`'s step for each of attendance's kinds of round job |
| `check_in_withdrawn` | the fifth, which no timer asks: the switch-off's withdrawal of the standing calls (below, "The withdrawal of the standing calls") |
| `check_in_changes` | what the four read alike, so that none imports another for it: the names of their jobs, the round as a check-in reads it (`call_row`, `round_not_owed`, the moments `scheduled_at_of` and `deadline_of`), the judgement of a timer's ask under test mode (`left_to_advance`) and the factory of a call's buttons (`CheckInViewFactory`) |

The four share one record, the call's row, and read it through `check_in_changes`.

**Every service is module functions** but two classes. `AttendanceService` carries the database path,
the reads of the check-in's own rows and the judging of an answer. `AttendanceAfterReview` carries
the bot (for Discord) and the services results' protocol needs, and implements it. `LeagueBot` holds them as
`attendance_service` and `attendance_after_review`; every other service is a function handed what it
needs when the builder registers it. The jobs and the hooks are handed the services they use
[ARC-LAY-035], so that a job never looks one up on the bot, and a function that needs Discord is
handed the bot for that.

`derive_checkin_deadline`, the moment a round's check-in closes, stays in `attendance_config_service`,
where attendance works the deadline out and hands it to the drawing and to the previews.

### Stores

`attendance/stores/` holds every write to attendance's tables and to its column on core's, one file to
a group of them:

| Store | Looks after |
|---|---|
| `attendance_settings_store` | the switch, the eight settings, each division's channels and where its live sheet stands |
| `check_in_call_store` | where a round's call, last notice and reserve announcement stand, and whether its check-in is over |
| `attendance_record_store` | each driver's row for a round, and the history of their answers |
| `attendance_pardon_store` | the pardons granted |

### The cog

`/attendance` is one group in one cog, `AttendanceCog` (`attendance/cogs/attendance_cog.py`),
composed from one class for each subgroup (`ConfigCommands`, `ChannelCommands`, `TestCommands`),
each in a file of its own, and `GroupCommands`, the commands on the group itself, as [ARC-LAY-024]
has a cog too large to read split. `attendance_group.py` holds the one group, `ATTENDANCE_GROUP`,
its three subgroups beneath it, the wait for the catch-up after a restart, the success line the log
channel is written (`record`), and `AttendanceSubgroup`, which declares for the type checker what a
subgroup takes from the cog. `AttendanceCog` keeps the bot and the gate (`_module_gate`). The
subgroups are `config` (the eight settings and `show`), `channel` (`rsvp` and `attendance`) and
`test` (`rsvp`, the maintainer's form); `sync`, `post-check-in` and `answers` sit on the group.
`answers` asks no change: it reads through `check_in_answer_history` on its own connection and
replies as the specification has it [ATT-ANS-035 to 042]. A command judges what it can refuse before
anything is asked, in the words the specification gives, asks the change, and holds no rule of its
own: each of the five other settings is one call, `_ask_setting`, carrying the value, the three
penalties go through `_ask_penalty`, which may show the confirmation panel first ("Settings are
`Setting` changes"), and the rules that compare one setting with another are the service's ("How a
change is carried out", below).

The subgroups are declared together in `attendance_group.py` [ARC-LAY-024], the commands on the
group coming after its subgroups. `tests/attendance/test_attendance_command_tree.py` pins the whole
tree.

The check-in's buttons are the cog layer's too, in `check_in_buttons.py`. `RsvpView` and its buttons
sit beside `handle_rsvp_button`, the one function that reads the id a button carries
(`rsvp_{action}_r{round_id}`, written in `_RsvpButton` and read in `handle_rsvp_button`, the only
two places that know the format). A service that posts or redraws a call is handed a way to build
the view (`CheckInViewFactory`), by `wiring`, as a service may not import a cog. The entry point
registers one `RsvpView` as a stub, and the start-up step "RSVP views and deadlines" arms the view
of each standing call.

### The wiring and the models

`attendance/wiring.py` is attendance's part of the builder [ARC-LAY-019]: `register_switch`,
`sign_up` (the hooks attendance alone joins: `seats_committed`), one `sign_up_to_*` for each hook
several modules join, `register_change_types`, `register_scheduler_callbacks` and `start_up_steps`.
It holds no rule, no database code and no clock: each start-up step stands for a function of
`check_in_recovery`, handed the bot and its queue, and every `now` a change type or a hook is handed
is the queue's clock (`bot.change_queue.now`).

`attendance/models/` holds plain data: the dataclasses of four of its tables, the names of the
check-in's four kinds of change, `CheckInAnswer` (the three answers, tied to the `CHECK` on
`check_in_answers.answer`) and `NO_ANSWER` (what `rsvp_status` holds before any answer, kept out of
the enum since it is no answer), the enums of the sanctions, the pardons and the seat kinds
(`SeatKind`, tied to the `CHECK` on `driver_round_attendance.seat_kind`), `RecoveryFailed` (below,
"Errors and failures"), and `SWITCH_KEY` (`switch.py`), the key attendance's switch is read by.

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out"; the attendance specification says what
a league is told.

### The changes attendance asks

| Kind | Asked by | Jobs |
|---|---|---|
| `attendance.check_in.call` | the `rsvp_notice` timer, the restart, `/attendance post-check-in`, `/test-mode advance` | `give_up`, `post_call`, `delete_earlier`; or, for a round called off, `notify_checkin` |
| `attendance.check_in.last_notice` | the `rsvp_last_notice` timer, `/test-mode advance` | `post_last_notice` |
| `attendance.check_in.deadline` | the `rsvp_deadline` timer, the restart, `/test-mode advance` | `distribute`, `lock_call`, `announce`; or `close_without_call` |
| `attendance.check_in.clean_up` | the `rsvp_cleanup` timer, the restart, `/test-mode advance` | `plan`, `delete_message` for each post, taking down every message of it, `mark_cleared` |
| `attendance.check_in.answer` | a press of a button, the maintainer's form | `save_answer` (or `save_answers`), `redraw` |
| `attendance.check_in.withdrawn` | the switch-off's `WITHDRAW_CHECK_INS` step, and results' switch-off where it takes attendance with it | `plan_withdrawal`; `post_withdrawal_note` for each division with a call standing; then `take_down_call` for each round, the cancellation's own job without its attendance-on guard |
| `attendance.sync` | `/attendance sync` | the reserve's capacity, one save, the roles, the cards, lineups and sheets, the closing line |
| `attendance.setting.<name>` for the five settings that are not penalties, `attendance.setting.rsvp_channel`, `attendance.setting.attendance_channel` | the commands | one save: the value, its audit entry and its log line |
| `module.off:attendance` | `/module disable attendance` | one save: the flag lowered, the sheet message ids cleared and the audit entry; then two `After` steps: the withdrawal's ask (`WITHDRAW_CHECK_INS`) and the hub's refresh |
| `module.on:attendance` | `/module enable attendance` | before it, `check_kept_channels`; then one save: the flag, the clear of each channel another setting took, and the audit entries; then the hub's refresh, an `After` step |
| `attendance.setting.no_rsvp_penalty`, `attendance.setting.absent_penalty`, `attendance.setting.no_show_penalty` | the commands | the Reserve capacity, one save (the value, the season's recalculation and the sanctions it owes), then the roles, cards, lineups, sheets and deletions the sync's jobs make |

**A row records the seat its driver held, and the deadline settles it.** A row is opened by two
statements and no others: the call's record, for every driver on the posted roster (the Reserve
team's included), and an answer from a driver placed after the call, who had no row. Each writes the
seat the driver holds then (`SeatKind`), and an answer to a row already open never changes it. The
deadline's `distribute` records every row of the round's call again, in the save that places the
reserves: `FULL_TIME` for a driver in a named team's committed seat, `RESERVE` for one in the
Reserve team's, and `NOT_SEATED` for one holding no committed seat. Who a round then charges, and
what a driver with no seat keeps, is the specification's [ATT-PTS-010 to 016]; `scored_rows` reads
the recorded kind alone, and `retake_seats_on` opens no row. From then on nothing writes the kind: a
call posted again by an amendment has a deadline of its own, whose run retakes it, so the latest
deadline's run stands. `seat_kind` is the record of the seat as settled at the deadline, not a copy
kept in step with the seats [ARC-DAT-017], which is why a later move changes nothing. *Rejected:*
reading the seats now, which charges a driver moved to Reserve since nothing and a reserve promoted
since for a round they sat out.

**The deadline's job carries the seats read when it is asked, and so does its announcement.**
Whoever asks the deadline (the timer, the restart, `/test-mode advance`, an amendment's plan, all
through `seats_at_deadline_on`) reads the division's teams once, committed seats only, and carries
them in the job's payload (`seats_at_deadline`). `reserve_distribution_on`, `teams_still_short_on`,
`retake_seats_on` and the announcement's mentions read those, never the tables at the run, which is
the specification's rule ("against the seats as they stood at the deadline" [ATT-RSV-002]).
For the timer, the restart and `/test-mode advance`, the seats at the ask are those at the deadline
however long the job then waits: the bot changes seats only through its own queue, and a restart
asks a missed deadline before the queue starts. An amendment that finds the deadline already passed
reads the seats in its own save, as `seats_at_deadline_on`'s docstring says. *Rejected:* reading the
seats at the run, where a deadline run late would place reserves against seats changed after it, and
name drivers by teams they had left. Pinned by
`test_the_deadline_reads_the_seats_as_they_stood_when_it_fell_due` and
`test_the_announcement_names_the_reserves_by_their_seats_at_the_deadline`.

**The same reading says whether the league ran reserves** (`core.md`; [ATT-RSV-007,
ATT-RSV-008]). `seats_at_deadline_on` records it beside the seats, so a role set or
cleared after the deadline fell changes nothing of a run made late. Without reserves `distribute`
still retakes the seats and marks the call's deadline as run, and `lock_call` still takes the buttons
off the call, but nobody is placed and no `announce` is planned. The description of `distribute` and
its refusal to be discarded speak of closing the check-in, an amendment's words for it included.
*Rejected:* reading the role at the run, where a league that set one after the deadline would have
reserves placed against a call that offered none. Pinned by
`test_a_reserve_role_set_after_the_deadline_fell_changes_nothing_of_it`.

The call's roster is read with the role as it stands at each drawing
(`rsvp_service.query_division_roster`), so a call drawn without reserves heads no Reserve team.

A seat held on a placement not yet committed is no seat for any of them: the driver stands outside
the championship and a round run meanwhile is run without them (the core specification's
[COR-ONG-002], the Ongoing, placements state), so their seat is empty for the round, a vacancy a
confirmed reserve fills, and they are neither placed as a reserve nor put on standby. *Rejected:*
reading every seat for the distribution and the committed ones for the retake alone, which counted
the answer of a driver who answered while committed, so that a team looked full with a gap in it and
a placement not yet committed could take a confirmed reserve's seat. Pinned by
`test_a_seat_held_on_a_placement_not_yet_committed_is_a_vacancy_at_the_deadline`.

Attendance also contributes jobs to changes core owns, through the hooks of a round amended, a
cancellation and a season approved or completed: the reopening of a round's check-in inside the
amendment's save and the call posted again, or posted where none stands and it has fallen due, when the round is armed, the take-down of a call and the
reading of its record before a cancellation, attendance's own notice of the cancellation
(`NOTIFY_CHECKIN`), and the division's live sheet posted again (`REDRAW_SHEET`, or
`REDRAW_OPENING_SHEET` where no round is scored), because a cancelled round is veiled on it. The
sheet's job is filed by a second subscriber to `cancellation_notices` with the jobs that run after
the division's check-in steps (`after_with_division`), and the entry point signs attendance up
before weather and results: so the sheet comes after the check-in notice and the calls taken down,
and first of what follows, then results' note and standings, and core's calendar last. Weather's
note is no job of the change: it goes up on the division's own queue, asked as the save is compared,
so these jobs are not ordered by it.

It also contributes the `swap_check_in_picture` jobs to core's change
`core.pictures.dates_restyled`, through the hooks of a restyle of the pictures' dates
(`check_in_restyled`). A swap's result names its picture and the line holding its notices, so that
the setting's reply lists them with a link to it; where the picture cannot be drawn again, the
line saying that the old one stands goes ahead of them, and the link is still to the line holding
the notices.

**A round called off keeps the call's timer, and it carries the notice.** Attendance marks
`rsvp_notice` as kept at its wiring, so core's cancellation of a round leaves it and removes the
last notice, the deadline and the clean-up. Where a call stands, the cancellation takes it down and
posts the notice at once, and closes the check-in (`checkin_cleared`), which is what tells the
timer it has nothing to post. Otherwise the timer, when it falls due, finds the round called off
and owed its notice (`called_off_notice_owed`: the round called off and not ended as not held, its
division not cancelled, its season neither completed nor cancelled, attendance on, the check-in not
cleared; the change's check, `_not_due`, adds that no call stands), and `give_up`, which on any
other round posts the call or gives it up, plans the notice in its place. When the notice is owed
and when it is late are the attendance specification's [ATT-CAN-010, ATT-CAN-013] and the
core specification's [COR-CAN-026]; the change holds the notice to them through the
call's own lateness rules, so that the call's deadline (`deadline_of`) and a restart under test mode
(`left_to_advance`) judge the notice as they judge the call, and past the deadline it closes the
check-in and posts nothing. The notice's own job judges the deadline again on every try, as the
call's does ("The post judges the deadline again on every try"): the job planned here carries
`until_deadline`, which one planned by the cancellation itself does not, a notice that replaces a
standing call being owed however late it is retried [ATT-CAN-009]. Where the kept timer, or advance,
finds the notice owed, a channel not set or a job discarded is named by the change's closing line in
the log channel, the change having no command to reply to (`notice_not_given_lines`).

**A division's or a season's cancellation takes down the calls standing in each division told.**
Core hands `rounds_called_off` every round of the division, or for a season of each division not
already cancelled, each marked called off or not, and `take_down_called_off_on` plans a
`take_down_call` for each with a call standing, a raced round's and a not-held round's included,
their clean-up timer being removed with the division's other timed work. A season's cancellation
tells the divisions still running, core planning `with_division` steps for those alone. The job of a
round not called off is marked `raced`: it reads no record of the check-in and its result carries no
`audit` key, core writing any it finds, and its save marks the round's check-in over
(`rounds.checkin_cleared`), as the clean-up a day after the round would. A round called off earlier
also arrives as not called off; attendance asks core (`round_facts_on`, on the save's connection)
and passes it over, leaving any call of it standing, so that a take-down discarded at its own
cancellation is not planned again. *Rejected:* attendance finding the division's rounds itself.

### Settings are `Setting` changes

Each of the eight settings, the two channels and the switch is a `Setting`
(`framework/services/queue/setting_change.py`): its check, its save on a connection, its reply and
the tables it writes. The value, its audit entry and its log line are one save, stamped by the
queue's clock; a value already held writes nothing and says so. The refusals are the check's, in the
command's order and words, and are made twice [ARC-CHG-004], since a change ahead of it may have
moved the season or another setting on.

**The rules that compare one setting with another** [ARC-DAT-016] are the timing invariant (the
call before the last notice, the last notice before the deadline, and the call before the deadline
where the last notice is off [ATT-SET-019, ATT-SET-020]: `validate_timing_invariant`) and the
exclusion of autosack and autoreserve, judged in the setting's check; settings run one at a time on
the lane, so what the check reads is what the save finds. The refusal of a timing once a season's
placements are confirmed compares no setting and is the change's check too. Pinned by
`test_set_setting_refuses_a_timing_that_breaks_the_invariant`,
`test_set_setting_refuses_an_autosack_and_autoreserve_that_overlap` and
`test_set_setting_refuses_a_timing_change_once_a_season_is_confirmed`. A threshold of 0 is carried
as `None`, as the column stores it. The autoreserve's check also refuses a threshold while the
league runs without reserves (`needs_reserves` on its spec), and
`attendance_hooks.confirmation_refusals` refuses a confirmation that finds one set, since the role
can be cleared after the setting was made.

**A penalty changed while a season is ongoing recalculates the season** (`penalty_recalculation`;
the rule is [ATT-SET-025], resting on
[ATT-SYN-010]). The three penalties are the one `Setting` kind that does more than save its column:
the setting's save goes on, on the same connection, to the sync's own per-division save
(`recalculate_division_on`), once for each division, and plans the sync's own jobs for the roles,
cards, lineups and sheets, merged so that a division's sheet and lineup are posted once whichever
sanctions owe them. The value, the recalculation and the sanctions are one save, so a stop never
leaves the penalty saved with the figures at the old one; the Reserve team's capacity is read before
it (`CHECK_CAPACITY`), for a value that changes something, and the check is the sync's. Each
division's recalculation names its first approved round as the subject, so that the sanctions are
judged as the sync from that round would. The change declares the tables it writes like any setting.
*Rejected:* a second copy of the recalculation for the setting, which the sync's would drift from.

**A penalty command asks first, on a panel the service decides** [ATT-SET-037 to 043].
Where a panel is owed, the command shows a private one with **⚖️ Change the penalty** and **Keep it**
(`AskOnConfirmView`); where none is (a negative value, no live season, or nothing to recalculate) it asks
the change at once. Whether a panel is owed, and what it says, is `penalty_change_confirmation`'s
(`penalty_recalculation`), so the cog holds no rule and only shows the text, in as many messages as
it needs through `chunk_message`, the buttons on the last. It reads only, from
`penalty_change_warnings`, which projects each division as the recalculation would leave it. The
change judges again when it runs, so the panel is advisory. A cancel and a lapse are recorded as
every one-decision panel's are.

**Its posts are the sync's** (`posting_steps`), so they stop the lane where Discord refuses them, as
[ARC-CHG-024] has a change that recalculates and posts as the sync does. What attendance adds: the
save refuses to recalculate on a Reserve capacity nobody read, rolling back whole, so the value is
never saved with figures the capacity check did not judge. Pinned by
`test_a_penalty_change_s_card_discord_refuses_stops_the_queue_and_a_discard_names_it` (the stop),
`test_a_capacity_read_that_faults_ends_on_a_fault_and_never_stops_the_lane` (the unread capacity),
`test_a_sanction_the_penalty_change_cannot_apply_is_logged_incomplete_with_the_sync_to_run` (the
report) and `test_a_stop_between_the_penalty_s_save_and_its_jobs_finishes_on_restart` (the jobs
being the change's own).

### The sync is one change

`/attendance sync` recovers a run of sanctions that did not all apply. It is one change whose jobs
are ordered by what each may fail at:

1. **The reserve's capacity,** read before the save, because the guards an autoreserve's move meets
   read templates off the loop, which a save may not wait on. It concerns the team and not the
   driver, so one answer serves every autoreserve of the run.
2. **One save:** the rounds the specification names are recalculated from their results
   (`recompute="all"`), then the sanctions owed for the round it names are judged ("Whom a change
   sanctions") and applied, through core's placement functions on the same connection, so a stop
   leaves both done or neither. Who is owed is read there, on the totals just written. A sanction
   that cannot apply is named and the next driver taken (`SanctionNotApplicable`, or the framework's
   `Refused`), as the specification's "Resynchronising attendance" has it.
3. **The roles** of each driver sanctioned, ending on a fault rather than stopping the lane: the
   sanction stands, and the fault goes to the host's log.
4. **The cards, the lineups and the sheets,** results', core's and attendance's own jobs, which stop
   the lane where Discord refuses them.
5. **The closing line,** written last, so that it carries what a discard left undone.

The change's reply ends, after the sanctions applied and not applied, with the notices of the
pictures its jobs drew (`drawn_notices_in`), each with the link to the log message holding it. The
change of a penalty that recalculates the season, which posts the same sheets, and a hand-posted
check-in call end their replies with the section as well. The bot's own call has no reply of its
own to tell, and one `/test-mode advance` asked adds its picture's notices to the command's reply
(`tell_image_notices`).

The cards, lineups and sheets are jobs of the change and not work done after it, so a stop between
the sanctions and their cards is finished by the queue when the bot is back. A second sync plans no
card for what the first announced, since what it owes is read off the placements the first saved.
Pinned by `test_a_stop_between_the_sanctions_and_their_cards_finishes_on_restart` and
`test_a_second_sync_announces_nothing_already_announced`.

The command's refusals (the specification's "Resynchronising attendance") are the change's check
(`sync_verdict`), made before the ask and again as the change starts.

### The answer is judged when it is pressed

A press asks `attendance.check_in.answer`, and **the lock is judged at the moment the press was
made, never at the moment its turn comes** [ATT-ANS-013]. A driver who pressed in time has
answered in time, though the queue reaches the press after the deadline. The check refuses only what
is not the lock (the round gone, the call taken down, a driver who is not a member), as it is asked
and again as it starts; the lock is judged once, in the save (`answer_rsvp_on`), against the press,
on the answer the driver then holds, since that decides the lock of a reserve who has accepted. One
change at a time on the lane is what makes the second press wait for the first. A burst of answers
to one call makes one redraw: the answer whose turn comes with a later one to the same call in hand
leaves the drawing to that one. Pinned by
`test_an_answer_pressed_before_the_lock_counts_though_it_runs_after`,
`test_an_answer_pressed_after_the_lock_is_refused` and `test_a_double_press_makes_one_redraw`.

**The lock is judged in the save, not the check, so that a refused press is kept.** A press the lock
bars, and one that repeats the answer held, is kept as refused [ATT-ANS-028,
ATT-ANS-029], in `check_in_answers`, with the moment it was pressed and the lock
moment it was judged against (the deadline, or the round's start for a reserve who has not accepted,
as `lock_moment` chooses it for `rsvp_lock` too). Only a save writes, so the change's work is to
keep the press, and a late press is an outcome of the save, as an unchanged one is. Judged in the
check, it would be refused before any save and kept nowhere. *Rejected:* a second small change
queued after an instant refusal, only to keep the record: more code and a second job for every late
press (`check_in_answer_changes`' docstring). The price is the acknowledgement a late press receives
before its refusal [ATT-ANS-014, ATT-ANS-015]: the refusal waits for the change's turn, and so
for a stopped lane. Because the lock is judged against the press and not the save, a driver who
pressed in time is never refused for the queue's lateness. A *refused* press by a driver holding no
attendance row (placed after the call) has no row to hang from and is not kept
[ATT-ANS-030]. The lock moment is written from `lock_moment`, the
one choice of the moment that `rsvp_lock` also makes, never a second subtraction beside
`derive_checkin_deadline`, so the record and the lock cannot differ. Do not judge the lock in the
check.

The maintainer's form asks the same kind with every entry of a paste, judged by no lock, as a
rehearsal sets any state, and its answers are saved at the queue's clock and kept in the history as
recorded answers, never refused, with no lock moment.

### The withdrawal of the standing calls

`attendance.check_in.withdrawn` (`check_in_withdrawn.CHECK_IN_WITHDRAWN`, attendance's own constant,
so the framework names no such kind) takes down what a switch-off would otherwise leave standing for
good: the day-after clean-up is dropped once the module is off, and the calls' buttons record
nothing. It is a change of its own and not a step of the setting, because a setting's steps never
hold up the queue and a deletion Discord refuses must. Two routes ask it, both through
`check_in_withdrawn_follow_on`, which carries the command the admin ran for the log line: the plain
switch-off's `WITHDRAW_CHECK_INS` step builds it with `SWITCH_OFF_COMMAND`, and the cascade asks, as
given and naming no kind of attendance's, the one `switch_off_on` hands back through results'
`attendance_off_on`, which names `CASCADE_COMMAND` (results' switch-off, where it takes attendance
with it).

- **`plan_withdrawal`** reads the live season, its divisions and each division's rounds through core
  (`live_season_on`, `season_divisions_on`, `division_rounds_in_order_on`), and attendance's own
  `rsvp_embed_messages` by those round ids alone, so that no query joins core's tables.
- **`post_withdrawal_note`** is planned first for each division with a call standing: through
  `send_notice` to the division's check-in channel, its id not kept. A channel set and gone, or a
  refused send, stops the lane; a channel never set is answered "unset" and the note skipped, the
  calls still taken down. The attendance specification says what the note says and to
  whom [ATT-MOD-034, ATT-MOD-035]. It goes through `send_notice` direct because it is not a
  cancellation notice, and `post_cancellation_notice` is core's own part of a cancellation
  (`core.md`, "Posting to Discord").
- **`take_down_call`**, one for each round, is `check_in_clean_up.take_down_steps`' job with its
  `still_due` removed (`dataclasses.replace`), so it deletes the call, its last notice and its
  distribution's announcement, every message of each, from the channel it was posted in, and forgets
  the call's row. A deletion Discord refuses stops the lane, and a Discard names the messages for
  deletion by hand.

**Its steps read no switch, and that is deliberate.** The take-down's guard is attendance being on,
which a cancellation needs; here the change is the switch-off's last act, and with the guard every
job would be dropped as not due. The check guards the change instead: not due where attendance is on
again or no season is live, neither of which can happen within a season. The module's docstring
states it, and the first test of its file pins it (see "Constraints a later reader might tune
away").

The log line is written through the change's `finished_lines`, only where a call stood, with the
check-in of each round beneath it (`checkin_record`, which `take_down_call` reads before it deletes,
and returns on its result whether the job succeeds or is discarded) and any division whose note
found no channel set. It is written as the outcome of the command the admin ran, attendance's own or
the results one it cascaded from [ATT-LOG-002], and its text is the `WITHDRAWN` constant. It is
returned as a line of the job [ARC-ERR-011].

### The steps that cannot be discarded

A discard lets the queue go on past a stop, so a job whose dropping would leave the bot wrong is
undiscardable [ARC-CHG-034]. Two of attendance's are: `distribute`, which places the reserves and
records every row's seat again (dropped, they would never be placed, or, without reserves, the
check-in never closed, and every driver would keep the seat recorded when the call opened) and
`mark_cleared`, which marks the round's check-in over (dropped, the next restart would take the
round's answers for a call whose messages had not been cleared and delete them). Pinned by
`test_placing_the_reserves_cannot_be_discarded` and
`test_marking_the_check_in_over_cannot_be_discarded`. A refused announcement, lock or deletion stops
the queue and may be discarded; a discarded announcement leaves the placements, and is not run again
at a restart, since the call's mark says the deadline has run.

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts".

### The four timers

A round's check-in has four timers, `rsvp_notice`, `rsvp_last_notice`, `rsvp_deadline` and
`rsvp_cleanup`, answered by attendance to core as `RoundLead` records (`check_in_leads`, built from
the league's three lead times and read through `attendance_hooks.round_leads`, on
`round_leads_read`) and armed by core's round jobs (`RoundJobs.arm_leads`, the next-day clean-up
alone where a round is armed for its clean-ups only). Attendance signs the four kinds up with core's
round jobs at build, each with the phase `/test-mode advance` numbers it by (5, 6, 7 and 9), from
the map its test-mode steps hold (`ADVANCE_KINDS`), and its own reads of the same moments (recovery,
its amendment rules, its test-mode steps) take them from `check_in_moments`, which places the same
leads, so they cannot drift from core's arming. Attendance registers a callback for each kind
(`register_timer`); a callback asks the matching change, as the bot's, and the change's check reads
the round again, so a timer that fires after its work was changed does nothing. Each is armed only
while its moment is ahead of the queue's clock (the lead's `ahead_only` mark; the restart's catch-up
takes one already past), and its handler judges lateness [ARC-TIM-002, ARC-TIM-006]. Pinned by
`test_each_lead_is_armed_under_the_round_s_id_moment_and_name` and
`test_a_lead_armed_only_while_ahead_is_left_out_once_its_moment_has_passed`.

What each does when its moment passed while the bot was down is the attendance specification's
[ATT-RST-001, ATT-RST-005, ATT-RST-007]; the table says which function judges it, and against which
moment.

| Moment missed | Judged by | Judged |
|---|---|---|
| the call | `give_up`, then `post_call` | as the change starts and again on every try of the post, against the deadline |
| the notice of a round called off, in the call's place | `give_up`, then `notify_checkin` | as the change starts and again on every try of the post, against the deadline |
| the last notice | `_notice_not_due`: asked before the late call it reminds of has posted, it waits behind the call and is judged again as it starts | at the ask and as the change starts, against the deadline |
| the deadline | `_deadline_not_due` | as the change starts, against the call's mark that the deadline has run |
| the clean-up | `_not_cleaned` | as the change starts, against the round's mark that the check-in is over |

**A last notice past its deadline, or with no call standing, is a change dropped as not due**, with
a line in the host's log; a call past its deadline is given up instead, which closes the round's
check-in and tells the log channel (`give_up`). Pinned by
`test_a_last_notice_reached_after_the_deadline_is_dropped` and
`test_a_last_notice_with_no_call_standing_is_dropped`.

**The post judges the deadline again on every try**, since a call Discord refuses can stand stopped
on the queue until its deadline has passed. The judgement is in the job itself (`post`) and not in
its `still_due`: the queue asks `still_due` again before it saves the job's record, so a deadline
passing while the call was being sent would leave a call on Discord with no record of it. An
amendment posts its call through the same job, so both are judged in one place. The notice that
takes the call's place for a round called off is judged the same way, in its own job
(`notify_checkin`), whose result says `dropped`, so that the queue's line in the log channel does not
read as though it was posted. A call or a notice asked by `/test-mode advance` is judged by no clock
on any try. Pinned by
`test_a_called_off_round_s_stopped_notice_is_tried_again_only_until_its_deadline`,
`test_advance_posts_a_called_off_rounds_notice_past_its_deadline`,
`test_a_stopped_call_tried_again_past_its_deadline_is_given_up` and
`test_advance_posts_a_past_dated_rounds_call_instead_of_giving_it_up`.

**Test mode's rule** (the core specification [COR-TST-040]) is carried by judging lateness at the
ask, where a timer fires (`left_to_advance`, `ctx.change_id is None`): a request accepted on time
is never dropped as the change starts, for the delay of a stopped or busy lane, while one whose
moment passed with the bot down is left to `/test-mode advance`. Pinned by
`test_a_call_timer_overdue_at_a_restart_under_test_mode_posts_no_late_call`,
`test_a_last_notice_timer_overdue_at_a_restart_under_test_mode_posts_nothing` and
`test_a_timer_fired_on_time_under_test_mode_is_posted_however_late_the_queue_starts_it`.

### The three start-up steps

Attendance's turn of the start-up sweep is three steps named in `wiring.start_up_steps`, each a
function of `check_in_recovery` handed the bot and the queue, in the order they run:

1. **missed check-in calls** (`recover_missed_check_in_calls`): a call that fell due while the bot
   was down is asked, as late where its deadline is ahead and to be given up where it has passed,
   in the order its rounds race;
2. **RSVP views and deadlines** (`recover_rsvp_views_and_deadlines`): the buttons of every standing
   call are armed again, and a deadline that passed while the bot was down is asked;
3. **missed check-in clean-ups** (`recover_missed_check_in_clean_ups`): a check-in due to come
   down a day after its round is asked to.

The calls come before the deadlines, as a call comes before its deadline, and the clean-ups after,
so a check-in is distributed before it goes. What a recovery asks of the queue [ARC-TIM-021] runs
once the queue starts, and every moment it judges is read at the queue's clock [ARC-TIM-028].

**What a league's rounds are judged by.** The call and the deadline are caught up for the rounds of
a season in an ongoing stage (`ONGOING_STAGES`), which core's `rounds_of_ongoing_seasons` reads;
the clean-up for every season but a cancelled one, as its timer is. A recovery reads core's tables
only through core's readers and its own tables, `attendance_config` and `rsvp_embed_messages`,
itself. Pinned by `test_no_late_call_for_a_round_left_alone` (a season pending completion is owed
no call), `test_a_round_a_day_past_has_its_check_in_clean_up_run` and
`test_a_cancelled_round_is_left_alone`.

**A call, a deadline or a clean-up asked both by the sweep and by its timer is done once.** The
change's key is `<kind>:<round_id>` and its check finds the work no longer due once it is done, so
whichever is asked second is dropped. Pinned by
`test_a_call_missed_by_minutes_asked_by_the_restart_and_its_timer_is_posted_once`,
`test_a_deadline_missed_asked_by_the_restart_and_its_timer_announces_once` and
`test_a_clean_up_missed_asked_by_the_restart_and_its_timer_takes_down_once`.

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord". Every post, edit and delete attendance makes is
a job of a change, and goes through the framework's handler for its kind of post.

| Post | Kind | Channel | Handler | Id kept |
|---|---|---|---|---|
| the check-in call, its last notice and the distribution's announcement | notice | the division's check-in channel, read as it then stands | `send_notice`, naming who it may mention; a last notice or announcement too long for one message arrives as several | the job's record, on `rsvp_embed_messages`, every message of each |
| the call's redraw as answers come in | notice | the call's own | `edit_notice` | the call's own |
| the call's picture drawn again after a restyle | notice | the call's own | `edit_notice`, the new picture as the only attachment; a refusal stops the lane, as every edit's does here (the old picture standing), a drawing that fails keeping it with a log line | the call's own |
| the call's take-down | notice | the call's own | the one delete step every standing post shares (`delete_standing`) when a call is replaced or cleaned up; `delete_notice` when a cancellation, an amendment or a switch-off takes it down | the row, forgotten as it goes |
| the switch-off's note that the calls are withdrawn | notice | the division's check-in channel | `send_notice`, silent, mentioning nobody | not kept |
| the attendance sheet | standing post | the division's attendance channel | `post_standing`: the new one is up before the old is deleted | `attendance_division_config.attendance_message_ids`, every message of a sheet too long for one, which the job after deletes together, with `attendance_message_channel_id`, the channel it was posted in |
| the cancellation notice | notice | the division's check-in channel | `post_cancellation_notice`, core's, with no mention for a round and the division's role for a division or a season | not kept |
| the sanction cards and their banner | results' `review_verdicts` jobs | the division's verdicts channel | results' handlers | results' |

The call is a notice and not a standing post: it is edited in place as drivers answer, and its id is
kept to be edited and deleted again. A call that replaces one standing plans a `delete_earlier` job
for each of the earlier call's messages **after** the new call's, so the earlier call comes down
only once the new one has landed and is recorded. Pinned by
`test_a_call_replacing_an_earlier_one_deletes_its_messages_as_jobs_after_it` and
`test_a_repost_that_fails_leaves_the_earlier_call_standing_and_says_so`.

### Pictures and their fallbacks

The call and the sheet may carry a picture the image module draws. A call's or a
sheet's graphic is tried on the first try alone and text on every later one [ATT-CAL-025,
ATT-SHT-056], so
a stop on a post Discord refused is retried as text. A call's picture drawn again after a restyle of
the dates is the exception: no text ever stands for it, and every try draws it again. Each job keeps
what its picture said across a stop (`DrawnKept`, the framework's), and one that ends with nothing to
post hands back what the log is still owed. The final sheet's job first deletes the copy an earlier
try of it sent and could not record (`standing_posts.remove_kept`), so that one final sheet stands
[ATT-SHT-043].

A graphic that cannot be drawn is not a failure of the post: the call goes out without it and the
sheet as text, and **the fault is returned as a line of the job**, naming the division and what was
left out, so the league is told in the log channel, the full error going to the host's log. The
catch holds the drawing only, never the post [ARC-ERR-020], and it is in three functions:
`_checkin_attachment` (the call's graphic), `_sheet_attachment` (the sheet's graphic) and
`_round_grid` (the track registry the graphic draws its flags from: a registry that cannot be read
draws the headings without flags). The team names and shorthands the picture draws are mapped by
`_seat_teams` from the seat holders the sheet's rows were read from, so the seats are read once and
a fault reading them is the rows' and raises with them. A driver those seats do not name is drawn
unseated, and only a read that was not made (`seat_holders` none) draws no team named, so that the
two are told apart; the single read is pinned by
`test_the_sheet_reads_the_placements_once_for_names_and_shorthands`. The fault as a line of the job
is pinned by `test_a_call_whose_graphic_cannot_be_drawn_is_told_as_a_line_of_its_job` and
`test_a_sheet_whose_graphic_falls_back_is_told_as_a_line_of_its_job`.

**A sheet whose round grid cannot be read raises**, in place of drawing with an empty grid and
replacing the sheet standing: a grid that is empty because it could not be read looks like a league
with no rounds, and the standing sheet, which is right, would be deleted for it. The stop is the
queue's, retried when the database can be read. Pinned by
`test_a_sheet_whose_grid_cannot_be_read_stops_and_leaves_the_standing_one`.

### The sheet

A division's sheet is posted by one of six jobs, each raising where it cannot post: results'
`attendance_sheet`, in a round's review, through `AttendanceAfterReview.post_sheet`; `post_sheet`,
which the sync and a penalty's change plan among their jobs; and `opening_sheet` and `final_sheet`,
attendance's jobs in core's approval of a season's placements and in its completion, under the
occasion's heading; and `redraw_sheet`, which a cancellation of any scope, and a round ended as not
held (core's `end_round_not_held_on` calls the same hook), plans for a division holding a live sheet
and a round with attendance scored, and which posts that round's sheet afresh; and
`redraw_opening_sheet`, planned in its place where no round is scored, which posts the opening sheet
through `post_opening`, the function `opening_sheet` posts it with. Each of the last two leaves both
sheets standing on a stop, the old one deleted after by the framework's `delete_replaced`, which core
registers for its calendar, so that attendance does not register it again. Neither puts an aspect
gate on whether it runs, being the module's own posting step: its posting still asks
`attendance_wanted()` for the picture. What each is due for, and when, is the specification's
[ATT-SHT-026 to 047, ATT-CAN-029 to 041]. Each of the six stops the
queue where Discord refuses the post or the division has no attendance channel, to be set and
retried. The rows are the drivers core seats in the division (`seat_holders_on`: every driver
holding a committed seat there, the Reserve team's included), and every driver with a total recorded
in the division up to the round, so that one sacked or moved to Reserve stays on the sheet
(`_sheet_rows`' docstring). Each row carries the seat its driver holds now, a named team, the
reserve team or none, and the rows are ordered through `after_round_order`, which calls results'
`order_drivers` with the attendance points and no finishes, so that drivers level on points are
ordered as [ATT-SHT-006] asks.

*Rejected:* a copy of the tiebreak in attendance, which would drift from the standings' the first
time one changed. *Rejected:* a `final_tiebreak_key` split out of results, which adds a public
function to results, with a test of its own, for one caller. The cost of calling `order_drivers`
whole is that a step added to it after the points would reach the sheet too; the docstrings of
`order_drivers` and `after_round_order` say so to whoever adds one, and the test named in the
constraints table holds it for the drivers it separates.

The opening sheet is drawn against the division's first round, the final sheet against the round the
completion hands it, and the sync's, for its division, against the last round it recalculated, and
for each other division an auto-sack reached, against that division's latest scored round; a
penalty's change posts each division's once, against its latest approved round.

**A sanction is marked on every sheet it stands on, and no job carries who was sanctioned.** An
applied sanction leaves nothing in core's tables that says so, since a seat removed by an auto-sack
is a seat removed. Attendance therefore writes the kind of sanction on the driver's attendance row
when it applies it (`apply_sanction_on`; the row carrying the total judged, in one of two columns,
`sanction` and `sanction_also`), and `_standing_sanctions`, called from `_sheet_rows`, works out
from it, at each posting, the sanction that still stands against each driver on the division's
sheet: the division's auto-reserve records and the season's auto-sack records, read against the
seats core reports (`seat_holders_on`, the seats of the division at posting, a placement not yet
committed standing outside them) and the season's divisions through core's reader
(`season_divisions_on`), with no join of core's tables in attendance's query. Every sheet is drawn
at the division's latest scored round, as the paragraph above gives it, so the seats as they stand
at posting are the seats as at the sheet's round, the marks needing no history of seats (a row's
`seat_kind` records the kind of seat held for scoring, never which team); the final sheet holds,
because the completion posts it before the driver pass empties the seats. The words of the two kinds
are image's `SANCTION_ANNOTATIONS`, read by the textual sheet and the picture alike, so that the two
never differ. When a mark stands and when it drops is the attendance specification's
[ATT-SHT-010, ATT-SHT-011]; the design point is that the rule is read off the seats at posting and
is not stored. *Rejected:* a list of sanctioned drivers carried in each job's payload, which only
the sheet posted with the sanction could mark. *Rejected:* reading the lineup core records for each
round (`core.md`, "Core's tables") for a rule that needs only the seats now: that record is for
judging results, and the sheet's marks do not read it. The price is the hand-removal case the same
section accepts, which a history of seats would be needed to tell apart.

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### The hooks attendance signs up to

Attendance declares no hook of its own. Core declares them and attendance subscribes in
`wiring.py`; where several modules join a hook the entry point calls the function in its order.

| Hook | Attendance's function | What attendance does |
|---|---|---|
| `starting` | `wiring.start_up_steps` | its three start-up steps (above) |
| `round_leads_read` | `attendance_hooks.round_leads` | hands its check-in leads, at the league's lead times, or none where the module is off; the season's approval arms them and its date check judges them, and a clean-ups-only re-arm arms the clean-up among them |
| `review_sections_read` | `attendance_hooks.review_section` | its section of a season review |
| `amendment_judged` | `check_in_amendment.amendment_judged` | attendance's part of judging a round's amendment: the deadline refusal, the refusals of a move into the call window past its last notice or after the last notice is posted, the warning of a call due (posted at once or posted again), and the check-in it reopens, which it keeps for the amendment's save (`check_in_amendment_rules.judge_check_in` is pure, handed whether a call stands, whether its last notice is posted and whether the round moves). Core hands it no lead times: it reads its own, and what is posted of the round's check-in, which it reads itself (`check_in_posted_on`). In a save it reads both on the save's connection; outside one it reads the lead times through its own reader and what is posted on a connection opened on `db_path`. It keeps the lead times in its part as `attendance_windows`, which core keeps unread [ARC-TIM-010] and hands back to `round_armed` and to its steps (`windows_kept`), read afresh where the record holds none |
| `round_amended`, `round_armed`, `round_clean_ups_due` | `check_in_amendment.round_amended_on`, `amendment_posts`, `amendment_clean_ups` | reopens the check-in inside the amendment's save; answers the check-in leads the round is armed with (at the lead times its part kept, and only while attendance is on) and posts the call again, or posts it where none stands and it has fallen due; hands the clean-ups due |
| `amendment_steps`, `amendment_step_failure` | `check_in_amendment.amendment_steps`, `check_in_failure` | the steps an amendment asks of the check-in, and its words for one left undone, so that core's outcome names none of them; the entry point signs attendance alone up to them |
| `rounds_called_off`, `cancellation_notices` (twice), `cancellation_steps` (four times) | `take_down_called_off_on`, `notices_on` then `sheet_redraw.redraw_on`, `take_down_steps`, `read_check_in_steps`, `notify_checkin_steps`, `sheet_redraw.redraw_steps` | takes down the calls (at a division's and a season's cancellation, in each division told, those of rounds not called off too, but not of one called off earlier), reads the check-in's record before they come down, plans its own notice, and posts the live sheet again (`REDRAW_SHEET`, or `REDRAW_OPENING_SHEET` where no round is scored) |
| `rounds_deleted`, `divisions_deleted`, `profiles_deleted`, `profiles_merged`, `bot_packed` | `attendance_hooks` | see "The database" |
| `division_lines_read`, `division_channel_faults_read`, `channel_uses_read`, `setting_channels_read` | `attendance_hooks`, `division_channels` | its channels, read for the reviews, the channel registry (answering nothing while attendance is off) and the factory reset and the test-mode purge |
| `held_messages_read` | `attendance_hooks.held_messages` | the ids of the check-in posts and sheets it holds, in any season and whatever the switch, which the test-mode purge leaves |
| `picture_channels_read` | `division_channels.picture_channels` | its channels for the RSVP and attendance outputs asked, counted as pictures (needing Attach Files), answering nothing while attendance is off |
| `picture_dates_restyled`, `picture_dates_restyled_steps` | `check_in_restyled.check_in_restyled`, `check_in_restyled_steps` | plans one `swap_check_in_picture` job for each call standing while the restyle's cause is a change of the dates, attendance is on and the check-in output is wanted, leaving out a call whose season is completed or cancelled; the job judges the season again as it runs, since a completion queued ahead of it runs first, and edits the call's message with a freshly drawn picture as its only attachment, the call's second drawing site [ATT-CAL-071], leaving the old picture with a log line where the drawing fails |
| `fingerprint_areas_read` | `fingerprint_areas.fingerprint_areas` | its channels and its configuration in the season's fingerprint, whatever its switch |
| `pending_steps_read` | `test_mode_steps.pending_steps` | a round's check-in for `/test-mode advance` |
| `round_progress_read` | `round_progress.round_progress` | hands, for each round, "Check-in" with its word for where the check-in stands and its steps (call, last notice, deadline, clean-up) each keyed by its job's kind; a step asked of the change queue and not yet run is in hand, and a last notice never sent once the deadline has run is passed over (what a league reads is the core specification's [COR-ONG-009]) |
| `confirmation_refused` | `attendance_hooks.confirmation_refusals`, signed up in `wiring.sign_up_to_confirmation_refused` | refuses each of a season's three confirmations while attendance is on, auto-reserve is on and the Reserve team has no role; the entry point signs it up after signup's |
| `seats_committed` | `sack_return.seats_committed_on`, signed up in `wiring.sign_up` | sets, inside the placement's save, the total of a driver the auto-sack removed and that save seats again in the division the sack came through [ATT-PTS-027], and hands the save its audit entry and its line. It writes inside the four saves that commit such a seat (the mid-season confirmation, `/driver assign` confirmed at once, a confirmed `/driver assign-bulk` line and `/driver move` into another division); a fault there fails the placement's save whole, and nothing is written while attendance is off. *Rejected:* judging the return lazily, at the next scoring, which leaves the sheet and the warning on the old total until then and lets the next approval sack the driver again |
| `placements_confirmed`, `placements_confirmed_steps`, `season_completed`, `season_completed_steps` | `sheet_posting` | plans and defines the opening and the final sheet |

Attendance's switch is the keyed hook `ModuleService.register_switch` under `"attendance"`. A
subscriber that needs the switch reads it itself [ARC-MOD-013].

### What results asks of attendance

Results' switch-off, where it takes attendance with it, is handed attendance's own
(`switch_off_on`): it gives back, with whether attendance was on, the follow-on that asks the
withdrawal of the standing calls, which results asks as given and builds with no attendance kind.
The same function builds the follow-on the plain switch-off's `After` step asks, so the two routes
cannot differ.

A round's review asks of attendance what results' protocol, `AttendanceAfterReview`
(`results/services/module/attendance_hook.py`), declares; attendance implements it
(`attendance_after_review`), and the builder hands it to results' change types. Its writers write on
the save they are handed and commit nothing, so a round's attendance lands with the penalties and
points or not at all; its posting methods raise `StepFailedOnDiscord` for the queue to stop on.
Which methods act whatever the switch says is the protocol's docstring's. **A sanction is one
driver's:** the candidate carries the profile, the Discord user, the sanction, the divisions an
autosack reaches, `reserve` and `judged_round_id`, and the thresholds and the driver's total are
read again when the sanction is applied or announced. `reserve` chooses the sack card's wording and
cannot be read again, the sack having freed the Reserve seat by then. `judged_round_id` names the
round the sanction was judged at, up to which the total is read again, the sanction being applied at
the latest round, which differs from it once the last round is approved. A candidate carrying
neither key is worded as a full-timer's card by `announce_sanction` and read at the round it is
handed by `apply_sanction_on`. It is checked (`check_sanction`, with an autoreserve's capacity
guards), saved on the caller's save (`apply_sanction_on`, through core's `move_on` and `sack_on`,
which stamp the queue's clock; it also records the kind on the driver's attendance row) and has its
roles changed (`change_sanction_roles`) in three calls.

### Whom a change sanctions

Each change that checks the limits has a **subject round**, the round it concerns, and the rule is
the attendance specification's [ATT-SAN-010]. Results'
changes pass the subject through `sanction_candidates(subject_round_id, division_id)`, the sync's
per-division save, which the penalty change runs for each division, hands it to `owed_sanctions`
directly, and `owed_sanctions` hands it to `_judged_round_on`, which reads core's
`division_round_states_on` and answers with the round whose totals decide, **J**, or None: None
where `sanctions_judged_at`, the one place the last-round test is written, says the subject is the
division's last round or is cancelled, otherwise the latest approved round that is not the last,
from the subject on, the subject counting as approved because the change concerns it. Each placed
driver is judged on their latest total up to J (`latest_totals_on`), as the specification has it
[ATT-SAN-007, ATT-SAN-018]. A reserve's total is stored only for the rounds they were
placed into a seat for, which is why the read goes to the latest stored row and not to J's. A total
only grows from one round to the next, but for the figure a return set (`total_cap`), which holds it
down once, at the return, and for the rounds raced before it; a correction judged at J still catches
a driver it took over a limit at an earlier round, since the latest stored total is what is judged.

The sanction is applied (`apply_sanction_on`) and the sheet posted at the latest round, while its
line's total and its kind are read and noted on the driver's latest scored row up to J
(`_judged_total_on`, from the candidate's `judged_round_id`), so that the warning, the log line and
the note name one figure. The row exists, the total judged having come from it. The sheet reads the
kind whichever row carries it, so the choice of row decides nothing it draws. **A row keeps two
notes** (`sanction` and `sanction_also`) because a driver moved to Reserve and sacked on the same
total, with no round scored between, has both on the one row, and one column would let the second
overwrite the first: `note_sanction` writes the first of the two that is free and never twice.
`_standing_sanctions` reads both columns, and which mark shows is the specification's [ATT-SHT-013].

Who is owed is written once, in `sanction_owed`, which holds no record of an earlier move and takes
the driver's reserve flag; the rules it applies are the specification's [ATT-SAN-002, ATT-SAN-003,
ATT-SAN-005, ATT-SAN-006].
`_owed_from_totals_on` asks it for every placed driver with a total who holds a committed seat in
the division (`placed_drivers_on` filtered by `seat_holders_on`), one function for the stored totals
and for the projection below. A driver placed again but not yet committed stands outside the
championship (the core specification's [COR-ONG-002], the Ongoing, placements state) and is
owed nothing, so no warning names them and no sack is tried that core's `judge_sack_on` would refuse
and so stop the queue (`test_a_driver_placed_again_but_not_yet_committed_is_owed_no_sanction`).

**The warning is a read-only projection, not a rehearsal.** `sanction_warnings.projected_totals_on`
works out in memory the totals a change would leave, seeded with each driver's latest total up to
the round before the first it simulates and carried forward through the rounds simulated, each
round's own rebuilt or stored rows overriding it, in each of four modes (`"review"`, `"amendment"`,
`"points"`, `"penalties"`), mirroring the writer of each, through the scoring helpers the writers
share (`_net_points`, `carried_total`, the prior totals, `scored_rows`, which gives each simulated
round its drivers and their seats from the rows' recorded `seat_kind`), and `warning_items_on`
judges them with `_judged_round_on` and `_owed_from_totals_on`, `warning_lines_on` adding the
heading the approvals carry; the penalty panel reads `warning_items_on`, under a heading of its own.
Where the subject is the last round it names whoever would otherwise be owed, saying no sanction
applies. Attendance composes the wording, as it does the cards', and results only places the lines.
The hook's `sanction_warnings` gives none while attendance is off.

*Rejected:* running the change on a connection that is rolled back, which would write outside the
change queue's one write lock, so that a warning drawn while another change saves would wait on it.
The cost of the projection is a restatement of four writers' rebuilds, which
`test_the_warning_names_exactly_whom_the_change_then_sanctions` holds: for each mode, an
out-of-order approval included, it reads the warning, carries out the writer and compares the
drivers `owed_sanctions` then names.

### What attendance reads of others

Attendance reads core's and results' tables only through their owners' readers [ARC-DAT-009], among
them: a round, its division and season from core's round facts (`round_facts_on`), the drivers a
division seats from `seat_holders_on`, a season's divisions (`season_divisions_on`), a division's
teams (`division_teams_on`), a driver by Discord account and a division's placements from core, the
live season (`live_season_on`) for the withdrawal, drivers' test-mode names
(`driver_test_names_on`), the order of a division's rounds (`division_round_states_on`,
`division_rounds_in_order_on`), the track registry (`tracks_by_name`), the rounds of a season in an
ongoing stage from `rounds_of_ongoing_seasons`; and from results, who raced a round
(`profiles_with_a_result_in_round_on`), a division's verdicts channel (`verdicts_channels_on`), the
constructors' positions going into a round (`team_positions_in_round_on`) and an amendment open in a
division (`open_amendment_in_division`). A reader answers as a join on the tables would, so that
reading through it changes nobody a league calls, scores or sanctions: a check-in press is judged by
the seat holders (`seat_holders_on`) filtered by the placements (`placed_drivers_on`), as are the
sanctions, so that a driver holding a seat in the division with no placement row there is refused as
not a member (`test_the_seat_read_through_core_judges_a_driver_as_the_old_join_did`,
`test_both_seat_joins_read_the_drivers_core_s_reader_seats`).

### The channels attendance keeps while it is off

`division_channels.CHANNELS` is the one table of the two channels (setting, column, label, command),
public because `attendance_hooks` reads it across files for the confirmation's faults. The
switch-on's reader (`kept_channels`) reads it too, and the registry's answer its columns.
`channel_uses` asks the module's switch, which is how the channels yield while it is off. The
switch-on's save clears a taken channel through the function that sets it (`set_rsvp_channel`,
`set_attendance_channel`), audited as that setting's change, and the reader asks `channel_needs` as
the check runs. `core.md`, "Core's change types", and `architecture.md`, "Turning a module on and
off", give the arrangement; core_specification.md [COR-CHN-011], the rules.

### What attendance's channels need of the bot

`division_channels.channel_needs` states it [ARC-MOD-028]. The check-in call's channel is `rsvp` and
the attendance sheet's is `attendance`; the attendance specification says what each needs
[ATT-SET-008, ATT-SET-009]. The one thing the statement asks of the image module is whether a
channel's pictures could attach a file, which the drawing answers by its switches and not by a
template's state. The confirmation's faults (`attendance_hooks.division_channel_faults`) judge both
channels by it, as does the check of the command setting each
(`channel_registry_service.unusable_refusal`), and the recalculation's gate judges the attendance
channel by it and the verdicts channel by results' statement of its needs, where the sanction's
picture goes, so a verdicts channel the bot cannot attach to is refused up front like one it cannot
see.

### The dependency table and the image module

Attendance needs results (`NEEDS`, `core.md`, "The dependency table"): the sanctions and the
recalculation both stand on a round's results, and the sheet's order is results' `order_drivers`
(see "The sheet"). It may ask the image module to draw its posts, and uses no other module (the
`attendance-uses-no-other-module-but-results-and-image` contract). The image module draws the call
(`ImageDrawing.attach_check_in_call`, reached through `_checkin_attachment` both when the call is
posted and when a restyle swaps its picture, the swap asking first whether the check-in picture
output is on, `ImageDrawing.check_in_wanted`) and the sheet (`ImageDrawing.attendance_wanted` and
`draw_attendance_sheet`), both on the drawing the wiring hands the post jobs, from what attendance
hands it, the call's deadline included: attendance works it out (`derive_checkin_deadline`) and
hands it in. The recalculation's check that the attendance channel can use what it is sent reads the
module's stated needs (`division_channels.channel_needs`, above) and, for the verdicts channel,
results' (`channel_needs` in `results.services.module`); both ask the same drawing whether the
aspect attaches files (`ImageDrawing.aspect_attaches_files`), which the cog reads off the bot. It
also implements its share of the image module's `PreviewSources`, the check-in deadline the previews
draw, the order its sheet lists drivers in after a round (`attendance_sheet_order`, through
`after_round_order`, handed each fabricated driver's team as a named team, read from the preview
context's drivers), whether a round sanctions anyone (`sanctions_judged_at`'s answer) and whom
`sanction_owed` sanctions at the totals the attendance preview fabricates, none where the round is
the division's last or is cancelled, the cases a round is scored by (`attendance_cases`, at the
league's penalties whether or not the module is on, or at the defaults where they let no full-time
round confer a point) and its scoring of the cases the preview chose (`attendance_scored`), and the
builder joins it with results' share and hands the whole in as `bot.preview_sources`.

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures".

| Starting point | Attendance's part |
|---|---|
| A command, button or form | the base classes and `report_failure`; the cog catches by name only what it turns into a refusal. A button id the bot cannot read is a fault of the bot's, raised and reported through `report_failure`; an action it does not know is a refusal (`test_an_unparseable_check_in_button_id_is_a_fault_not_a_refusal`) |
| A change | its check refuses a member's request and drops the bot's where the work is no longer due (an answer's check leaves the lock to its save: above, "The answer is judged when it is pressed"); a job that fails stops its lane, with the stop notice, Retry and Discard; the withdrawal's Discard names the call's messages for deletion by hand, and its line in the log carries each call's check-in through the change's lines |
| A timed job | the scheduler's job runner: a timer's callback asks its change, and one that raises is reported there |
| A start-up step | `RecoveryFailed`, below |
| A picture | the fallback above: the fault returned as a line of the job |

**A recovery that fails on one round** [ARC-TIM-022]. `check_in_recovery` catches and notes the
failure of each round, and raises them as one `RecoveryFailed`, which the start-up sweep reports to
the log channel in one line. The error carries `rounds_called`, each failed round named as core
names it (`RoundsFailed`, `framework/models/recovery.py`), for the sweep's line to name. A call
whose buttons cannot be armed again is noted in the host's log alone. A database it cannot read is
raised as it is, for the sweep to report: nothing is caught up, and nothing says so but that line.
Pinned by `test_a_call_that_cannot_be_asked_is_reported_once_and_the_next_round_s_still_is` and
`test_a_clean_up_that_cannot_be_asked_is_reported_once_and_the_next_round_s_still_is`.

**What a stop leaves** is `architecture.md`'s ("A job that fails is stuck until it is cleared"). The
sync's roles are the one exception: they end on a fault, the sanction stands, and the fault goes to
the host's log (the specification's "Resynchronising attendance"). A call that cannot be posted
stops the queue, the stop notice saying what is left for the round (`left_for_the_queue`).

**The catch-alls** of attendance sit in the places [ARC-ERR-014] allows, and each is named for good
in `CATCH_ALLS_ALLOWED` where the shape does not tell its place: the four drawings of a graphic
above [ARC-ERR-020]; the loop of each recovery, one round failing never stopping the rest
[ARC-ERR-016]; and the advance's ask of a change, which raises the fault again as
`AdvanceStepFailed` for the command to report, a handler in a place by its shape.

**What a restart does to interrupted work** (the core specification's [COR-RST-003]):

- **a change cut off** is finished by the queue from its first job not done, so a sync that saved
  its sanctions finishes their cards, each announced once;
- **a call, a last notice or a deadline that fell due** is caught up, as above;
- **the buttons of a standing call** are armed again for every row;
- **a check-in due to come down** is taken down.

---

## Constraints a later reader might tune away

Each is stated where it lives and pinned by the test named.

| Constraint | Stated in | Pinned by |
|---|---|---|
| `/attendance`'s subgroups join the group in one file, in the order a league sees them | `attendance_group.py`'s docstring | `test_the_listed_order_holds_whichever_subgroup_s_file_is_imported_first` |
| The switch-on writes the flag alone: a first one leaves the eight values to the column defaults, a later one keeps the stored row | `attendance_settings_store.switch_on`'s docstring | `test_re_enabling_attendance_keeps_the_league_s_settings` and `test_enabling_attendance_leaves_the_schema_s_own_defaults` |
| A read of a round's leads creates no row | `attendance_hooks.round_leads` | `test_reading_a_round_s_window_writes_nothing` |
| A cross-setting rule is judged by the setting's change as it starts [ARC-DAT-016] | `attendance_settings`' docstring | `test_set_setting_refuses_a_timing_that_breaks_the_invariant` and its two companions |
| The one recompute of the stored copies [ARC-DAT-017] | `_recalculate_forward`'s docstring | the six tests of "The stored copies of derived figures" |
| A report approval sets its round's status before it records the attendance, so that a round approved after a later one counts toward the later round's total | `report_approval_change`'s comment on the status | `test_a_round_approved_after_a_later_one_counts_in_the_later_round_s_total` |
| Every scoring charges a round's drivers by the row's recorded `seat_kind`, never the seats held now | `scored_rows`' docstring | `test_a_recalculation_rescores_a_driver_whatever_their_seat_now` |
| The deadline places, records and announces against the seats read when it was asked, never at the run | `seats_at_deadline_on`'s docstring | `test_the_deadline_reads_the_seats_as_they_stood_when_it_fell_due` |
| The distribution, the teams short and the announcement read committed seats only: a seat held on a placement not yet committed is a vacancy | `seats_at_deadline_on`'s docstring | `test_a_seat_held_on_a_placement_not_yet_committed_is_a_vacancy_at_the_deadline` |
| Every reader that scores with the penalties reads them through `penalties`, each deciding what no configuration means to it | `penalties`' module docstring | `test_the_penalties_are_read_as_stored_or_as_none`, `test_the_penalties_fall_back_to_the_schema_s_defaults`, `test_a_league_holding_no_attendance_configuration_is_scored_nothing`, `test_the_projection_is_empty_where_attendance_holds_no_configuration` and `test_a_penalty_change_warns_of_nothing_where_attendance_holds_no_configuration` |
| A total set at a return survives every re-score: it is held at its row's `total_cap` | `carried_total`'s and `_recalculate_forward`'s docstrings | `test_a_recalculation_keeps_a_total_set_at_a_return` |
| A round raced before the return is held inside the set total, whenever it is approved | [ATT-PTS-030]; `sack_return`'s docstring for the boundary | `test_a_round_raced_before_the_return_is_held_inside_the_set_total` |
| The warning's projection mirrors each of the four writers' rebuilds | `sanction_warnings`' module docstring | `test_the_warning_names_exactly_whom_the_change_then_sanctions` |
| A sanction's kind is noted, and its line totalled, on the driver's latest scored row up to the round judged | `_record_kind_on`'s and `_judged_total_on`'s docstrings | `test_the_sanction_reads_the_total_judged_and_notes_its_kind_on_the_row_carrying_it` |
| A row keeps two kinds, so that a driver moved to Reserve and sacked on the same total has both | `_record_kind_on`'s docstring | `test_a_driver_moved_to_reserve_and_sacked_on_the_same_total_keeps_both_marks` |
| The sync's recalculation and sanctions are one save, its cards later jobs | `attendance_sync_change`'s docstring | `test_a_stop_between_the_sanctions_and_their_cards_finishes_on_restart` |
| A penalty's change stops the lane where Discord refuses its posts, as the sync's do | `penalty_recalculation`'s docstring | `test_a_penalty_change_s_card_discord_refuses_stops_the_queue_and_a_discard_names_it` |
| A penalty's save refuses to recalculate on a Reserve capacity nobody read | `penalty_recalculation`'s docstring | `test_a_capacity_read_that_faults_ends_on_a_fault_and_never_stops_the_lane` |
| A sanction the sync cannot apply never stops the others | `attendance_sync_change`'s docstring | `test_a_sanction_the_sync_cannot_apply_is_named_and_the_sync_still_finishes` |
| A refused role change leaves the sync's sack applied and the queue running | `attendance_sync_change`'s docstring | `test_a_role_change_discord_refuses_leaves_the_sync_s_sack_applied_and_the_queue_running` |
| An answer is judged at the press, not as its turn comes | `check_in_answer_changes`' docstring | `test_an_answer_pressed_before_the_lock_counts_though_it_runs_after` |
| The lock is judged in the answer's save and not in its check, so that a refused press is kept | `check_in_answer_changes`' docstring | `test_an_answer_pressed_after_the_lock_is_refused` and `test_every_refused_press_is_recorded` |
| The earlier call comes down only after the new one is posted and recorded | `check_in_call`'s docstring | `test_a_call_replacing_an_earlier_one_deletes_its_messages_as_jobs_after_it` |
| A round is owed one call, however many are asked at once | `check_in_call_change`'s docstring | `test_two_calls_posted_at_once_for_one_round_post_one` |
| `distribute` and `mark_cleared` cannot be discarded | `lost_by_a_discard` and `would_lose_the_answers`, the readers of what a drop would leave | `test_placing_the_reserves_cannot_be_discarded`, `test_marking_the_check_in_over_cannot_be_discarded` |
| The four timers have no lateness limit, and the handlers judge lateness [ARC-TIM-002, ARC-TIM-006] | `check_in_leads`' module docstring | `test_each_lead_is_armed_under_the_round_s_id_moment_and_name` |
| A missed last notice is sent late, while the deadline is ahead | `_notice_not_due`'s docstring | `test_a_last_notice_missed_while_the_bot_was_down_is_sent_when_it_is_back` |
| A last notice asked before its late call posts waits behind the call | `_notice_not_due`'s docstring | `test_a_last_notice_asked_before_the_late_call_posts_is_posted_once_the_call_stands` |
| Under test mode lateness is judged at the ask only | `left_to_advance`'s docstring | `test_a_timer_fired_on_time_under_test_mode_is_posted_however_late_the_queue_starts_it` |
| The recoveries judge a season by the stages the call, the deadline and the clean-up are each owed in | `check_in_recovery`'s docstring | `test_no_late_call_for_a_round_left_alone`, `test_a_round_a_day_past_has_its_check_in_clean_up_run` |
| A failed recovery stops none of the other rounds and is reported once | `check_in_recovery`'s docstring | `test_a_call_that_cannot_be_asked_is_reported_once_and_the_next_round_s_still_is` |
| Calls are recovered before deadlines, and clean-ups after both | the comments in `wiring.start_up_steps` | `test_the_builder_orders_the_start_up_steps` |
| A button id the bot cannot read is a fault, not a refusal | `handle_rsvp_button`'s docstring | `test_an_unparseable_check_in_button_id_is_a_fault_not_a_refusal` |
| The withdrawal's take-down runs with attendance off, with no attendance-on guard | `check_in_withdrawn`'s docstring | `test_the_withdrawal_s_steps_run_while_attendance_is_off` |
| A sheet whose round grid cannot be read leaves the standing one | `_round_grid`'s docstring | `test_a_sheet_whose_grid_cannot_be_read_stops_and_leaves_the_standing_one` |
| A graphic that cannot be drawn is told as a line of its job | `_sheet_attachment`'s and `_checkin_attachment`'s docstrings | `test_a_sheet_whose_graphic_falls_back_is_told_as_a_line_of_its_job`, `test_a_call_whose_graphic_cannot_be_drawn_is_told_as_a_line_of_its_job` |
| Drivers level on attendance points follow the standings' final tiebreak, and only it | `order_drivers`' and `after_round_order`'s docstrings | `test_drivers_level_on_points_are_ordered_by_the_standings_final_tiebreak` |
| The final sheet is posted before `end`'s driver pass, so that it keeps its sanction marks | `season_end_changes`' module docstring | `test_the_jobs_run_in_order` in `tests/core/test_season_complete_change.py` |
| The textual sheet and the picture word a sanction from one map | `SANCTION_ANNOTATIONS`' comment and `post_attendance_sheet`'s docstring | `test_the_text_and_the_picture_mark_a_sanction_in_the_same_words` |
| A seat holder with no placement in the division is refused as not a member | `check_in_answer_changes._facts`' docstring | `test_the_seat_read_through_core_judges_a_driver_as_the_old_join_did` |
