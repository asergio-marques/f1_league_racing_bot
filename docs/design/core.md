# Core — why the code is shaped as it is

This file says how core's own code is laid out and why: its tables, its services and commands, its
changes on the queue, its timed work and start-up, what it posts, how it meets the modules, how it
fails, and the three parts of the league core alone owns (the season's lifecycle, the driver and
their accounts, and test mode). Every path is under `src/leaguebot/` unless it says otherwise.

It cites rules rather than restating them. What applies to every part of the bot is
`architecture.md`'s, cited by the number of its rule, or by a section's heading where the whole
section is meant; this file says only how core's code carries it out. What a league sees is the core
specification's (`docs/specs/core_specification.md`), cited by its section heading. A constraint
on one function lives in that function's docstring, pinned by its test, and is named here only where
the shape depends on it. Where this file and the code disagree about what the code does, the code
wins, and the file is corrected at close-out.

---

## The database

Answers to `architecture.md`, "The database".

### Core's tables

Core owns seventeen tables (`TABLE_OWNER` in `tools/lint/tables.py`), all declared in
`framework/db/migrations/001_baseline.sql`. The framework's nine (the queue's four, the record's,
the log lines', the open confirmations', the posts' and the moments reached) and the migrations' own
record are `framework.md`'s ("The database"); core asks of them as below.

| Table | One row is | Held to it by |
|---|---|---|
| `server_configs` | the league's bot configuration and its claim on a server | `CHECK (id = 1)`; `server_id UNIQUE` |
| `seasons` | one season, live or archived | `idx_seasons_one_live`, a unique index over the live statuses; the `seasons_stage_*` triggers |
| `divisions` | one division of a season | `UNIQUE (season_id, name COLLATE NOCASE)`; a CHECK on `status` |
| `rounds` | one round of a division's calendar | a CHECK on `status` |
| `sessions` | one session of a round | made from the round's format (`create_sessions_for_round_on`) |
| `tracks` | one circuit a round may name | seeded by the baseline; `name UNIQUE` |
| `default_teams` | one team on the league's list | `name` (the shorthand) `UNIQUE`; the Reserve row seeded |
| `team_role_configs` | the Discord role of one team on the list | `team_name UNIQUE`; `uq_team_role_configs_role_id` |
| `team_instances` | a division's copy of one team on the list | `UNIQUE (division_id, name)` |
| `team_seats` | one seat of a division's team, and who holds it | `UNIQUE (team_instance_id, seat_number)` |
| `driver_profiles` | one driver, and the one nationality they hold: a copy of the approved signup's answer, or itself the record where a league manager set it ("The driver profile and its accounts") | `discord_user_id UNIQUE` |
| `driver_accounts` | one Discord account a driver has held | `discord_user_id UNIQUE`; written by triggers |
| `driver_history_entries` | a driver's result in one division of a past season | unique over profile, season number and division name |
| `driver_season_assignments` | a driver's placement in a division of a season | `committed` filled by a trigger when inserted empty |
| `driver_division_memberships` | a driver having held a committed placement in a division | written by triggers on the placements |
| `season_review_prompts` | one standing season-review question | keyed by its message id |
| `round_lineups` | one driver's team in the division as a round started | `UNIQUE (round_id, driver_profile_id)` |

`rounds.lineup_recorded_for` holds the moment the round's lineup was recorded for, NULL until the
round starts.

**Core writes the audit log and reaches the queue through the framework.** The framework's tables
are not written or read by core's own SQL. A change's audit entry is written by the
framework's writers (`record_change_on`, `record_system_change_on`), each handed the raw old and new
values, which the writer encodes as JSON with sorted keys, so no core site chooses an encoding of its
own; core asks the change queue through `queue_records` and the retry queue through `retry_service`
(reading, and clearing it in a pack), and the open confirmations through `open_confirmations`
(clearing them in a pack), each on the connection it is handed where it has one. A restore clears them
in the staged file, inside `empty_queue_in`'s one commit (`backup_service`).

**A season keeps two states.** `status` is the coarse one, `stage` the lifecycle's, and the
database keeps them in step: the `seasons_stage_*` triggers fill `stage` from `status`, carry it
with a write of `status` alone, and refuse a pair that does not match. `core/models/season.py`
says why both are kept, and `test_season_stage_matches_status` and
`test_every_status_and_stage_pair_is_held_by_the_triggers` pin the mapping.

**A round's and a division's statuses and the queue's states are CHECKs**, each tied to its enum by
a test in `tests/core/test_schema_rules.py`
(`test_a_division_s_and_a_round_s_statuses_match_their_enums`, and the two for the queue).
A division's `status` is stored rather than worked out from its rounds, and
`refresh_division_status_on` brings it up to date wherever a round's outcome settles; its docstring
gives the reason.

**What is derived is kept by the database or by one function.** A driver's accounts are written
by triggers, so that no path creating a profile can miss them
(`tests/core/test_driver_accounts.py`'s docstring). A driver's division memberships are written
by triggers too, recording each committed placement as it is committed and never cleared by a
placement changing (`write_driver_history_entries_on`'s docstring, which reads them). A round's
number is recomputed from the rounds' moments by `renumber_rounds_on`, and a round's sessions are
replaced as a set by `create_sessions_for_round_on`. A division's teams copy the list's names when
the division is seeded and keep them, so a season keeps the names it ran under (the baseline's
comment on `team_instances`).

**A round's lineup is a record of a moment**, never worked out again from the seats or kept in step
with them: it is what the round's results are judged by (core specification [COR-RND-023]).
`record_round_lineup_on` alone records one, through `seat_store` and with the moment noted through
`round_store`; the results module calls it in the save that starts a round and in the save that takes a
postponed round's lineup at its new start. Besides it, only `keep_in_lineup_on` marks a row,
`restore_to_lineup_on` gives the drivers of a session entered since the places they were judged by, and
a merge moves one. The restore is owed because a paste is
judged on the round's lane and a new lineup taken on the league's, so one can be taken between the
two, holding no record of a session not yet entered. The moment is stored beside the
rows so that a new start can be told from the start already recorded, across restarts and in a
division with nobody seated.

**`team_role_configs` is linked to the list by name.** A team's rename re-keys its role through
`TeamRoleService.rename_team_role_config_on`.

### Who writes each table

The store that holds every write to each table [ARC-DAT-027]; the linter reads this table and holds the
code to it.

| Table | Written by | What it writes |
|---|---|---|
| `server_configs` | `league_store` | the claim on the server, made and released; each of core's settings; the hub message's id; test mode switched on, and off, by the toggle and as a season ends; the roles and the hub's ids cleared by a pack |
| `seasons` | `season_store` | a season opened, made active, moved to another stage with the status that goes with it, ended and deleted |
| `divisions` | `division_store` | a division added, renamed and amended; its status; its lineup and calendar channels; the messages of both posts and the channel each was posted in, the messages forgotten by a pack; a division deleted, on its own or with its season |
| `rounds` | `round_store` | a round added, copied with its division, amended and renumbered; its status, and whether it was held; `lineup_recorded_for`, in the save that records the lineup; a round deleted, on its own or with its division or season |
| `sessions` | `round_store` | a round's sessions made from its format, and deleted with it |
| `tracks` | nobody | seeded by the baseline |
| `default_teams` | `team_store` | a team added to the list, changed and removed |
| `team_role_configs` | `team_store` | a team's role set, re-keyed to its new name and removed; every row deleted by a pack |
| `team_instances` | `team_store` | a division's copy of each team, deleted with the division or season |
| `team_seats` | `seat_store` | the seats of a division's copy of a team, and a Reserve seat opened; who holds a seat; a merged driver's seats handed to the one kept; a deleted driver's, and that of a placement discarded, emptied; deleted with the division or season |
| `driver_profiles` | `driver_store` | a driver created, test mode's among them; their state, nationality, former-driver flag and current account; two drivers merged; a driver deleted, as a season ends or from test mode's roster |
| `driver_accounts` | `driver_store` | a merged driver's accounts handed to the one kept; every other row is the triggers' |
| `driver_history_entries` | `driver_store` | an entry for each division a driver took part in, as a season ends; a merged driver's entries handed to the one kept, a deleted driver's deleted, and those of a test driver added again handed back to them |
| `driver_season_assignments` | `seat_store` | a placement made, moved, committed and taken away; those not committed discarded; a merged driver's placements handed to the one kept, and a deleted driver's taken away; deleted with the division or season |
| `driver_division_memberships` | `driver_store` | a merged driver's memberships handed to the one kept; every other row is the triggers' |
| `season_review_prompts` | `season_store` | a review's question recorded as it is posted, and dropped as it is taken down; deleted with the season; every row deleted by a pack |
| `round_lineups` | `seat_store` | a round's lineup recorded, a driver marked as kept in it, and one restored to it; a merged driver's rows handed to the one kept |

### The modules' own columns on core's tables

These columns are the modules' own [ARC-DAT-010], and `OWN_COLUMNS` in
`tools/lint/tables.py` lists them:

| Table | Column | Module |
|---|---|---|
| `rounds` | `phase1_done`, `phase2_done`, `phase3_done` | weather |
| `rounds` | `checkin_cleared` | attendance |
| `sessions` | `phase2_slot_type` | weather |
| `divisions` | `forecast_channel_id` | weather |
| `server_configs` | `weather_module_enabled` | weather |
| `server_configs` | `signup_module_enabled` | signup |

Core's code keeps off them by naming its columns: its inserts on these tables name core's columns
alone, so the modules' columns take their defaults, and its reads select core's columns alone.
`league_store.claim` writes neither module flag. A module's switch is read through the module
[ARC-MOD-010]. A round's status is core's, set through core's service for results.

### Links, and what stops a delete

Inside core, the links act on a delete as follows:

| Link | On delete |
|---|---|
| `divisions.season_id` | cascade |
| `driver_division_memberships`' three links | cascade |
| `driver_accounts.driver_profile_id` | cascade |
| `round_lineups`' three links | cascade |
| `queued_change_steps.change_id` | cascade |
| `driver_history_entries.driver_profile_id` | set null, so the history keeps the driver by account |
| `rounds.division_id`, `sessions.round_id`, `team_instances.division_id`, `team_seats`' two links, the four links of `driver_season_assignments` | no action |

`season_review_prompts.season_id` and `audit_entries.division_id` carry no foreign key. A season's
delete removes its review prompts by hand; the audit keeps its record of a division deleted
(`KEPT_REFERENCES` in `tests/core/test_deletes.py`).

**A placed driver stops a division's delete.** `driver_season_assignments.team_seat_id` names the
seat with no delete action, so removing the seats fails while a placement points at one, and the
delete's save rolls back whole. That is the backstop; the change's check refuses first
(`division_delete_change`, through `SeasonService.division_holds_a_placed_driver`). The rule is the
core specification's [COR-DIV-018]; `delete_division_on`'s docstring states the shape, and
`test_a_division_with_a_driver_placed_in_it_is_not_deleted` pins it. Adding a cascade to that key,
or deleting the placements first, would undo it. A season's delete, which takes its placements with it,
deletes them first: the two deletes share the stores' functions, and each keeps its own order.

**A season leaves `SETUP` with its number committed**, and `delete_season` raises for any season
not in `SETUP`, for the reason its docstring gives
(`test_a_season_whose_number_is_committed_is_refused`). **The Reserve team** is seeded by the
baseline and refused removal by `TeamService.judge_remove_on`.

### Each module deletes its own rows

The deletes run as [ARC-DAT-019] has it, on the delete's own connection, and the caller commits. The
builder makes the hooks in `_sign_up_to_deletes` and `_sign_up_to_pack`:

| Hook | Subscribers, in order | Core calls it in |
|---|---|---|
| `rounds_deleted` | attendance, results, weather | `delete_round_on`, `delete_division_on`, `delete_season` |
| `divisions_deleted` | attendance, results | `delete_division_on`, `delete_season` |
| `season_deleted` | results, signup, image | `delete_season` |
| `profiles_deleted` | attendance, results | `delete_driver_profiles` |
| `profiles_merged` | attendance, results | `DriverService._merge` |
| `bot_packed` | signup, weather, attendance, results, image | `pack_service.pack` |

A part may also hand the pack back the ids of the jobs it keeps (`KEPT_JOB_IDS`), as image's does
for its daily portrait refresh and results' for its amendment sweep; the pack keeps their union.

`test_every_delete_leaves_no_orphan` fills one row in every table and runs each kind of delete
against it; `test_a_merge_leaves_nothing_naming_the_driver_absorbed` does the same for a merge.

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out". Core's code sits in `core/cogs/`,
`core/services/`, `core/stores/`, `core/models/` and `core/utils/`. The machinery it runs on, the
database code, the change queue, posting, the module switches, the retry loop's cog, the bot's type,
the hook types and the failure paths, is the framework's (`framework/`), whose design is
`framework.md`'s; this file names it only where core's own code rests on it.

### Services, and what each owns

Each of core's services sits in a topic folder of `core/services/` [ARC-LAY-013]. The table names a
service by its file, not its folder.

| Area | Services | Owns |
|---|---|---|
| Configuration | `config_service` (`ConfigService`) | `server_configs`, and the claim on the server; it also fulfils the framework's protocols, answering the league's settings (the claimed server, the settings row) and the authority tiers (who is a league admin, who a league manager) the change queue asks, each tier delegating to `channel_guard`, where the rule stays |
| Seasons, divisions, rounds | `season_service` (`SeasonService`), `season_lifecycle_service`, `season_end_service`, `season_progress` (`build_season_status`, `/season status`'s text), `round_moments`, `active_rounds` (`ActiveRound` and `read_active_rounds`, the rounds the advance and the status both read), `track_service`, `round_context` (`round_context`, `division_context`, `division_rounds`), `calendar_restyled` (`calendars_restyled`), `division_role` (`role_refusal`, `held_refusal_on`, `grant_refusal`) | seasons, divisions, rounds, sessions; reads `tracks`; nothing for `division_role`, the one judgement of whether a role may be a division's, asked by the changes that set one and, for what the bot can grant, by `approval_checks.division_role_faults`; `track_service.grand_prix_named` holds the rule for a circuit's grand prix, stated in its docstring; `grand_prix_on` reads the registry and applies it for results' results and standings pictures, and image's preview applies it to the registry it reads through the calendar's reader, while `round_context` answers a round's, and a division's, season, tier and grand prix for the module that heads a picture with them (image's pictures), and `division_rounds` a division's rounds in order, each with its status, for a picture that lists them and marks a cancelled one; nothing for `calendar_restyled`, which plans a calendar post for each division still racing whose calendar is posted, core's answer to `picture_dates_restyled` |
| Teams and placements | `team_service` (`TeamService`), `placement_service` (`PlacementService`), `team_role_service` (`TeamRoleService`), `template_capacity_service` (`TemplateCapacityService`), `lineup_posting` (`LineupPoster`), `lineup_command` (`lineups_for_command`), `division_seating` (`division_seating`) | the list and the divisions' teams; a round's lineup, `round_lineups` and `rounds.lineup_recorded_for`, in `team_service`, save that a merge (`DriverService._merge`) moves a row of the table (`record_round_lineup_on`, `keep_in_lineup_on`, `restore_to_lineup_on`, `lineup_holds_on`, `lineup_owed_on`, `rounds_owed_a_lineup` for a restart, and `TeamService.get_round_lineup`; the posted lineup, `LineupPoster` and `division_seating`, reads the seats held now); the seats and placements (`PlacementService`, which posts nothing, reads a team's role through the team-role service it is handed, joins `team_role_configs` in its own queries for the roles a driver's placements carry, reads the driver role from the settings row, counting it for a driver with no confirmed placement only where the signup module is on (a caller that may meet such a driver reads that switch and hands it in; left out, it is taken as on), and gives and takes no role itself: it names those owed, for the change queue's jobs); `team_role_configs` and the helpers that give and take a team's Discord role (`TeamRoleService`); nothing for the capacity guards, which ask the image module's drawing whether its templates could draw a seat (`TemplateCapacityService`); nothing for the lineup's posting, the picture or its text (`LineupPoster`), nor for `/team lineup`'s pictures, which refuse rather than fall back to text (`lineups_for_command`); the seats and who sits in them, read as the lineup of record shows them, for every module that lists who races in a division (`division_seating`: the text lineup, image's lineup, standings and previews, each handing in its own filter on the state of the driver who sits); the portrait roster reads `active_season_driver_ids` beside it, which takes no filter: every driver assigned in the active season, a placement not yet confirmed included, test drivers left out |
| Drivers | `driver_service` (`DriverService`), `driver_names`, `driver_reference`, `server_membership` | profiles, accounts, memberships, and the state machine; the profile's nationality is set by `set_nationality_on` alone (an approval, `/driver nationality` through `driver_nationality_change`, and a merge through `_merge`); history is worked out by `season_end_service.write_driver_history_entries_on`; nothing for `driver_names`, which reads a driver's nationality from the profile and its name and username from the accounts and signup's hook, and knows nothing of whether the league accepts a nationality; nothing for `driver_reference`, which resolves a driver named by a mention, finds the driver holding an account (`driver_of_account`, for signup's naming of a fake driver and the test-mode `/driver assign-bulk` paste) and lists drivers by name, fake drivers alone for the roster's removal, through `current_account_of` and `driver_names`, names the real driver a typed account stands for (`real_driver_named`, never a fake one) and holds the words that refuse an account not on the server; nothing for `server_membership`, which asks Discord whether an account has left the server (`has_left_server`), the one judge of whether a driver has left, for core's `/driver` refusals and replies and the placements reviews |
| A round's timed work | `round_jobs` (`RoundJobs`) | nothing: it is handed the rounds it arms, and reads the live seasons' rounds only to cancel their jobs (`cancel_live_rounds`) |
| Channels | `channel_registry_service` | nothing: it reads core's channel columns, and the modules' through a hook, and asks Discord, through `judged_presence`, whether a channel being set can be used as its needs ask (`unusable_refusal`) |
| The image module | `image_drawing` (the `ImageDrawing` protocol) | nothing: it declares what core asks |
| Amending a round | `amendment_rules_service`, `round_steps` | nothing: the first judges core's own rules of what an amendment may do (the fields, the round's status, the moment, whether another round of its division holds the new moment, a mystery round given a circuit alone, and a round made a mystery round and named a circuit) and gathers each module's part of the judgement through `amendment_judged`; the second names a round in an amendment's step by the number it bears when read |
| Season reviews and confirmations | `approval_checks`, `approval_window_service` (`calendar_faults`, what is already behind a season on the day it is approved), `review_sections`, `confirmation_refusals`, `season_fingerprint_service`, `season_review_report` (`placements_review`, `mid_season_review`, `configuration_review`), `season_review_changes`, `season_review_views`, `season_review_workflows` | `season_review_prompts` |
| The hub | `hub_service`, `about_service` | `server_configs.hub_message_id` |
| A module or an output switched on | `kept_channels` (`kept_channels_check`), `picture_channels` (`picture_channels_check`, `core_picture_channels`), `dated_pictures` (`redraw_after`, `dated_pictures_change`) | nothing: the first reads the channels a module kept through the reader its switch-on hands it, asks the registry, through the bot's `channel_uses_read` hook that every module holding channels answers, which are taken, and Discord which are gone or unusable; the second reads, through the `picture_channels_read` hook, the channels an output switched to a picture posts to, and asks Discord which are gone or lack what a picture needs; `dated_pictures` gives the image module's settings the step after their save that asks `picture_dates_restyled` for the jobs drawing the standing pictures again, and defines the change that carries them |
| Test mode | `test_mode_service`, `test_roster_service`, `test_mode_purge`, `backup_service`, `restore_staging`, `driver_commands` (`swap_test_mode_commands`) | `server_configs.test_mode_active`; nothing for `restore_staging`, which drives `backup_service` and the framework's `Standstill` and owns no data; nothing for `driver_commands`, which reads the flag and is handed the (member, test-mode) group pairs of `/driver` and `/signup` |
| Starting over | `pack_service`, `factory_reset_service`, `in_memory_state` | — |

**What a service owns, it decides and reads; the writes are the stores' ("Stores", below).**

**One judge of a shared moment.** `round_holding` in `season_service` answers whether a round of a
division holds a moment, and every path that schedules a round asks it: the running season's
amendment (`judge_amendment`, handed the division's rounds), the amendment of a round being set up,
`/round add`, `/round import` and approval's duplicate check. Each path reads the division's rounds
and hands them in, so the judge is pure; which rounds hold a moment, a cancelled round holding
none, is core_specification.md's [COR-RND-006] and is written once, in it. *Rejected:* each path
keeping its own inline check, which lets a rule written once per path drift, and a path left to its
own
check come to judge none. `renumber_rounds_on` breaks a tie of moments as that rule asks, then
by id, so the order is the same however the rows are read.

**One order of teams.** Core's readers hand teams back in the order `team_order_key`
(`team_service`) sets, which is core_specification.md's [COR-TEA-006], so a caller lists what
it is given. Attendance's last notice and its line of teams still short, which it
orders itself, sort by the same key; the standings, the attendance sheets and the reserve
distribution's tie-break keep orders of their own. The exception among core's readers is
`division_team_references`, a look-up that nothing lists as it comes. *Rejected:* a sort in SQL,
whose `NOCASE` folds only ASCII, so that accented names would stand in another order; the order
the teams were added, kept so that no team already drawn would move, which the list being fixed
while a season has divisions already ensures; and each reader sorting for itself, which lets one
list be ordered two ways, as a picture and the text it falls back to.

**Core's other private confirmations are shared panels, bar one** (`framework.md`, "Posting to
Discord"): the results disable's (`_ConfirmDisableResultsView`, which asks the queue as
`/module disable results` and logs its cancel and lapse as `/module disable`) and the purge's
(`_ConfirmPurgeView`) are `AskOnConfirmView`s; a restore's (`_ConfirmRestoreView`) is a
`ConfirmOrKeepView` whose press carries out the act itself, and `/round amend`'s (`_ConfirmView`) is
one whose press reads the round again and refuses where it has gone before it asks its one change,
which an `AskOnConfirmView`'s fixed payload cannot do. The approval's backup question
(`BackupBeforeApprovalView`) offers three choices, so it stays a `OneShotView`. Each is handed the
queue and the router by its maker, bound to the message it was posted in, and closes in place on an
answer, a lapse and a newer panel on the same thing (`framework.md`, "Posting to Discord"). Each
names that thing by its act and target: the results disable's by the switch-off alone, attendance
going with it or not; the purge's by the channel asked, or every channel; the restore's by the
restore alone; `/round amend`'s by the round and the changes asked; the backup question's by the
season. A backup question replaced by a newer one is left unanswered, so that its approval stops
with nothing saved and the review standing, and it replaces `_record_replaced` so that the line
names the backup question rather than the review.

**The six destructive commands ask in a panel whose button names the act** (the core specification's
[COR-PAN-006, COR-PAN-015]). `/round cancel`, `/division cancel`, `/season cancel` and `/season
abort` each send an `AskOnConfirmView` (`framework.md`, "Posting to Discord"), which asks the queue
the same change as the command would have asked at once, through the press; `/bot pack`
(`_ConfirmPackView`) and `/bot factory-reset` (`_ConfirmFactoryResetView`) are `ConfirmOrKeepView`s
with their own `_on_confirm`, since the press of each carries out the act itself and asks no change.
Each refuses before the panel is sent, so that no panel is offered to be pressed for nothing, and
judges again when the button is pressed. The four that send an `AskOnConfirmView` refuse through
`ChangeQueue.refused_now`, and the press asks the change, which the queue's check judges again.
`/bot pack` refuses through `what_stops_a_pack`, which its press asks again, and the pack judges the
same refusals again inside its transaction. `/bot factory-reset` refuses while a reset's clean-up is
still under way, through the cog's own `_clean_up`, which its press reads again. A panel that
follows the start-up hold is sent as a follow-up and bound to its edit, not to the original
response. `what_stops_a_pack` and `pack` take the panel's `open_key`, so that a pack passes over its
own panel's note while it is still queued and not stopped [ARC-CHG-002]; `_ConfirmFactoryResetView`
replaces the three record hooks (cancel, lapse and replacement), since any of them may come with no
server configured (`framework.md`, "Posting to Discord"). *Rejected:* a pack that ignores every
confirmation note, which would let a stopped job of the old server run after the pack; a typed word,
which would ask differently from every other confirmation of the bot, and which the core
specification's [COR-PAN-015] rules out.

The services core runs on, the change queue, the scheduler, posting, the record of what changed
and the module switches, are the framework's (`framework.md`, "Services, and what each owns").

The change types core registers each sit in a file of their own beside these (`*_change.py`,
`*_changes.py`, `bot_settings.py`, `division_settings.py`), and are listed
under "How a change is carried out".

**`season_lifecycle_service` is module functions, not a class on the bot.** It reads the database
directly so that the signup window's forced close can call it with nothing but a path (its
docstring). The same holds for the other services of plain functions: they are handed what they need
by whoever calls them [ARC-LAY-035]. A cog's reads are asked of a core service [ARC-LAY-023]:
`pack_service.what_stops_a_pack`, `track_service.list_tracks` and `resolve_track`,
`PlacementService.division_lineup`. `/season config-review` hands its review
`bot.configuration_faults`, the reader the builder makes (`_make_configuration_faults`), which asks
`approval_checks.configuration_faults` with the services and the hooks as they stand when it is
asked. Signup's share of what it finds, the signup channel and the league's two roles, arrives
through the `configuration_faults_read` hook, so that core reaches the module only as [ARC-MOD-003]
has it and holds no rule of signup's.

**A season review is computed whole before anything of it is sent.** `season_review_report` takes no
interaction [ARC-LAY-028] and hands back a `SeasonReview`: the report, the pictures, what the
reviewer alone is told, and the question with its evidence, both left out where the button is
withheld. The button is withheld on whatever the reviewer is told, or the configuration review
reports, so no fault can be named while the button is offered. The season cog picks the review by
the season's stage, sends the private messages and asks the queue for the rest. *Rejected:* the
service sending the private messages itself, for which it would need the interaction, and a check
could then be tested only by driving the command.

**What a channel's use needs is its owner's to state** [ARC-MOD-028].
`approval_checks.channel_presence` is the strict reader: it finds a channel in the cache or by a
fetch and answers `PRESENT`, `GONE` or `UNUSABLE` with what the bot lacks there, and raises on any
answer Discord does not prove, a server error or a bot member it cannot read. `judged_presence`
stands aside on that raise, the exception [ARC-ERR-021] states, which is what a confirmation wants.
The strict reader raises so that a caller free to refuse on a check it could not make may, and the
kept-channels check is that caller. Setting one of a division's channels judges a channel's needs
too, and reads `judged_presence`, so it stands aside as the confirmation does, and so do the
server's own channels (the log channel, the interaction channel and the hub), which judge through
`unusable_refusal` straight after the in-use and same-value refusals, at the ask and again as the
change starts; core_specification.md [COR-CHN-016], says what a league sees where it cannot tell.
The one exception is signup's: its change sets the channel's permissions after the save, which needs
the server, so its check fails where the server is not to hand rather than standing aside
(`signup_module.md`, "Settings are `Setting` changes"). `channel_registry_service.unusable_refusal`
is handed the server, the id, the needs and the use, and judges through `judged_presence` without
owning a need, a permission or a channel of any module. The gates before a repost and a
recalculation judge from the cache alone, through `results_post_service.channel_fault`. Core's own
`channel_fault` words the confirmation's line, and takes the *needs* its caller hands it, so it
holds no list of channels and no permission of its own. It also words a channel of no division, the
server's, where its division name is None, which signup's configuration faults use, so one wording
serves the division channels and signup's at the configuration. A need is data
(`core/models/channel_needs.py`) and each part builds its channels' from it in its own service
(`channel_needs`: weather's forecast channel, results' three, attendance's two, and signup's one in
`channel_uses`), asking the image module's drawing, handed through the module's wiring, only whether
a picture could attach a file (signup's, which has no picture, asks nothing). A need may carry a way
out beside giving the bot the permission, which the module that states it words
(`Need.alternative`), and core's refusals offer what the answer hands them (`Presence.ways_out`)
without knowing whose it is, worded against its own permission where another is missing beside it
(`other_ways_out`). The alternatives rejected: one table of every channel's needs in core, which
would hold each module's rule [ARC-MOD-028]; and each gate keeping its own list, which lets two
gates judge one channel differently.

**The server's channels hand their needs from the service that owns the setting.** `hub_service`
owns `HUB_NEEDS`, the five core_specification.md lists [COR-CHN-012]: the bot's own overwrite in the
hub grants it Embed Links, which the hub asks for and the signup channel does not (its post is plain
text); `bot_settings` owns `LOG_CHANNEL_NEEDS`, `INTERACTION_CHANNEL_NEEDS` (the text needs of the
command channel) and `interaction_channel_needs(drawing)`, which asks the image module's drawing, as
the division channels do, whether a lineup or calendar picture attaches a file. `/bot init` judges
both its roles and both its channels through `init_refusals`, which words every refusal on a line of
its own, the roles first and then the command channel. It is called from two places: the cog, at the
ask, against the server the command runs in, and `bot_init_change`'s check, against the server in
its payload, which runs at the ask and again as the change claims the server, because the Discord
read belongs in a check and never in a save. Both judge only where no server is claimed
(core_specification.md [COR-SRV-010], says what a configured server and another server are
answered); the cog refuses another server's claim at the ask, and the save reports it as the change
starts, with no refusal of a role or a channel beside it. The change's `on_refused` hook writes the
refusal where core_specification.md [COR-SRV-016], says, the queue's own line having no league log
to go to before the claim. The alternatives rejected: judging in the save, which reads the database
alone [ARC-DAT-006]; and judging only at the ask, which leaves a channel broken while the change
waits in the queue.

**Core's own two channels are named through the same hook as the modules'.** The lineup and the
calendar need the image module's answer to build their needs, which is awaited, so
`core_division_channel_faults` (its subscriber of `division_channel_faults_read`, signed up before
every module's, so a division's lines read core's first) builds them where it can await, from
`core_channel_needs`. The lineup and calendar settings' check (`division_settings`) reads the same
`core_channel_needs`, with the drawing the builder hands `division_channel_settings`, and so cannot
judge a channel differently from the confirmation. The two channels are named once, in
`DIVISION_CHANNELS` (`approval_checks`: the column, the label and the key in `core_channel_needs`),
which the confirmation's fault check and core's picture channels (below) both read, and the second
takes the needs of each as a picture from `DIVISION_CHANNEL_NEEDS`, with Attach Files, rather than
asking the drawing, the check that reads them holding a connection and awaiting nothing else.
`division_channel_faults` holds no list of channels, so the review and the two confirmations cannot
disagree about one and `season_approval_change` holds none. *Rejected:* the check reading the image
module's configuration for a switch, which is the module's to answer
(`ImageDrawing.calendar_attaches_files` and `lineup_attaches_files`).

**The approval's queued check judges what the press judged, whole.** Between the press and the
queue reaching the approval, any of it can change, and a module's own channel is as likely to be
deleted as a division's. The check therefore reads `confirmation_refused` again, handed the server,
after the division channels and before the drawing program, and gives the first refusal as the
press does; a retried save judges through it too (`season_approval_change`'s docstring holds the
order). Asking the hook, not a list of modules' rules, keeps core free of any module's rule.
*Rejected:* re-judging only the channels the check already names, which leaves a module's refusals
(signup's channel, results' points configurations) judged only at the press. The divisions' roles
are core's own, so no hook asks them: the check reads `approval_checks.division_role_faults`
straight before the channels, as the press does, and the mid-season confirmation's check reads it
with them [COR-CNF-054].

**Core's models** (`core/models/`) are plain data and the enums the schema ties to: the season's
status and stage, a division's and a round's status, the driver's state and the dependency table
(`module_dependencies.py`), and the permissions a saved channel needs (`channel_needs.py`: `Needs`,
the named permissions, which each part states its channels' needs from, `Need`, which carries the
way out a module gives beside a permission, with `ways_out_of` and `other_ways_out`, which find and
word it, and `attaching`, which adds Attach Files to them where a picture attaches a file). The
change queue's vocabulary and `Refused` are the framework's models (`framework.md`, "How the code is
laid out"). `round_progress.py` holds the records a module answers `round_progress_read` with:
`RoundProgress` (its heading, its own word for the round, its steps and its sessions),
`StepProgress`, `StepState` (done, pending, passed over, in hand), `SessionProgress` and
`SessionState`, as `RoundLead` is the plain record of a timer; they name no module and no kind of
timer. `queues.py` names the divisions' queues on the change queue, which everything of one division
goes through whichever module it comes from, and `post_order.py` holds the one order in which posts
due at one moment go up (`PostPlace`), from which each kind of post takes its place, so that no
module says where its own falls beside another's. `placement.py` holds the plain data of
`seats_committed`, declared as `TestModePart` is:
`CommittedSeat`, the seat core hands the modules (a driver's profile id and a division's id), and
`SeatsCommittedPart`, what each module answers with (its audit entries and the lines its log line
carries).

**Core's helpers** (`core/utils/`) are the tier guards (`channel_guard.py`), the season-stage gate
(`season_gate.py`), the team choices and the nationalities a command's autocomplete offers
(`team_autocomplete.py`, `nationality_autocomplete.py`, the latter reading `nationality_data.py` and
no database), core's own listings (`formatting.py`), readers of what a league types
(`input_validator.py`, `round_import.py`, `roster_import.py`, `placement_paste.py`), the asset slug
(`asset_slug.py`) and the nationalities a driver may give, each with its country
(`nationality_data.py`). The bot's type, the one-league claim and the base classes, the hook types,
the failure paths, the standard log lines, `bounded_autocomplete` and the posting guard are the
framework's helpers (`framework/utils/`, `framework.md`). The helpers that know nothing of the bot,
reading a typed time, the time zones, the version and the fitting of text to Discord's limits, are
the `utils` layer's [ARC-LAY-002], and the rendering of a date for a graphic is the image module's.

**The database code** is the framework's (`framework.md`, "The database").

### Stores

`core/stores/` holds every write to core's tables but for the modules' own columns on them, one file to a
group of tables:

| Store | Looks after |
|---|---|
| `league_store` | the league's one row: the claim on the server, core's settings, the hub's panel, test mode |
| `season_store` | the seasons, and the questions their reviews have standing |
| `division_store` | the divisions, their two channels, and where their lineup and calendar stand |
| `round_store` | the rounds and their sessions |
| `team_store` | the league's list of teams, each division's copy of it, and the teams' roles |
| `seat_store` | the seats, the placements, and the lineup each round keeps |
| `driver_store` | the drivers, their accounts, their memberships and their history |

A round's lineup is `seat_store`'s because it is taken from the seats, leaving out one held on a
placement not yet committed. That condition, `uncommitted_seat_excluded`, stands there, and the readers in
`team_service` and `team_role_service` that count such a seat as empty take it from there.
`division_seating`, which finds who sits through the placements rather than the seats, states it in its own
join.

**`round_store.set_status` is told from which states a round may move.** A caller that has just read the
round on the same connection may hand it None, for any. `set_round_status_on`, which the modules call, never
does: called with no states it hands over every state that is not settled, so that a settled round is never
opened again.

**The order in which a save calls the stores is the service's**, since a link stops a delete made too
early ("Links, and what stops a delete"). A store function that writes two tables keeps its own order:
discarding a placement empties the seat first, the placement being how the seat is found.

### The entry point

`__main__.py` builds the bot. `build` makes the services and the hooks, signs the modules up to
every hook several of them join (the `_sign_up_to_*` functions, each naming the modules' functions
in the order the hook calls its subscribers), and calls each module's wiring (`<module>/wiring.py`)
[ARC-LAY-019] for the rest of that module's part: its own hooks (`sign_up`), its switch
(`register_switch`, through `register_module_switches`), its change types (`register_change_types`)
and its kinds of timed job (`register_scheduler_callbacks`). It signs up core's own About option
(`register_hub_options`), loads the cogs, registers the persistent views and signs the start-up
steps up to the starting hook (`_sign_up_to_starting`), all before the bot connects; `main()` then
holds the change queue (`ChangeQueue.hold`), so that a request made before the sweep has asked its
own waits for it. Beside core's own part, the builder keeps what joins modules: every service, every
hook and the order of its subscribers, a hand-in from one module to another, the cogs and views, and
the order of the modules' start-up turns. Core has no wiring of its own.
`test_build_returns_every_service_complete` and
`test_every_kind_is_registered_before_the_scheduler_starts` pin that. `LeagueBot` declares every
attribute the builder attaches (`framework.md`, "How the code is laid out").

### Command groups

**Every command wears its tier's guard** [ARC-LAY-026]. A permission belongs to the server and is
given for reasons that have nothing to do with a league, while a tier belongs to the league: a
member may run a championship without being trusted to restructure the server, and the reverse.
*Rejected:* reading Discord's Administrator permission as a tier, which confuses the two and refuses
the league's own admins the commands meant for them. The five commands that repair the settings
accept it beside the role, being the only way back in [COR-WHO-007]. A factory reset stands outside
both tiers [COR-WHO-019], since it erases the roles that would grant it, and the server's owner is
the one member no role makes or unmakes. `tests/core/test_command_tiers.py` holds every command to
its tier.

| Group | Cog | Commands |
|---|---|---|
| `/bot` | `bot_cog` | `init`, `log-channel`, `interaction-channel`, `manager-role`, `admin-role`, `base-role`, `driver-role`, `hub-channel`, `pack`, `factory-reset` |
| `/season` | `season_cog` | `setup`, `placements-review`, `config-review`, `status`, `cancel`, `abort`, `complete`, `rearm` |
| `/division` | `division_cog` | `add`, `duplicate`, `delete`, `rename`, `amend`, `cancel`, `lineup-channel`, `calendar-channel`, `calendar-sync` |
| `/round` | `round_cog` | `add`, `add-bulk`, `add-xml`, `amend`, `delete`, `cancel`, `rearm` |
| `/driver` | `driver_cog` (the member's), `driver_test_cog` (test mode's) | `reassign`, `assign`, `assign-bulk`, `unassign`, `move`, `release`, `reject`, `sack`, `nationality`, in each |
| `/team` | `team_cog` | `add`, `modify`, `remove`, `list`, `lineup` |
| `/module` | `module_cog` | `enable`, `disable` |
| `/test-mode` | `test_mode_cog` | `toggle`, `advance`, `purge`; `backup` (`save`, `lock`, `status`, `restore`); `roster` (`add`, `add-bulk`, `sign-up-bulk`, `remove`, `list`, `clear`) |
| `/track` | `track_cog` | `list` |

Test mode needs a `/driver` whose fields take text, since Discord's member field cannot carry a fake
driver, so the group exists twice, each in a cog of its own (a cog holds one group). The member's is
global; the test-mode one is kept off the global tree as its cog loads (the cog's list of commands
is cleared in place) and sits on the league's server only while test mode is on. Both cogs call the
one body of each command (`core/cogs/driver_commands.py`, module-level functions taking a resolved
driver, no base class), and differ in how the driver is named: the member's through
`_resolved`, which refuses a driver whose current account has left the server, or, for
`reject`, `unassign`, `release` and `sack`, which act on one [COR-PLC-007], through `_settled`,
which takes a member or a mention typed in `account` and refuses both or neither; the test-mode one
through `driver_reference`, which resolves a mention of any account the driver has held and offers
drivers by name. *Rejected:* `user` winning over `account` where both are given, as `/driver
reassign` lets `old_user` win: sacking or turning down the wrong driver is worse than a second try.
The test-mode group re-reads the flag as it is given and refuses while it is off. *Rejected:* the
variant cog subclassing `DriverCog`, which would inherit the member group into its own app commands,
to be undone; the bodies moving into a core service, which would have services take the interaction
and refuse through it, a wider refactor than the change needs; and the member group on the server
always, which would need a swap after `/bot init` and after a factory reset as well, a `/bot init`
job that stops the lane and a reset clean-up run off the queue, two more moments to cover, whereas
with the member group global a league that never uses test mode needs no swap at either moment.

`/signup` is the same shape, its member group and its test-mode group each in a cog of the signup
module's (`signup_cog`, `signup_test_cog`), the test-mode one kept off the global tree as it loads;
the module's design file holds it. Core owns the swap of the pair and names neither group.

**The swap that shows the right ones** is `swap_test_mode_commands`
(`core/services/test_mode/driver_commands.py`): it reads the flag off the database, and for each
pair takes the one group off the global tree and puts the other where the flag calls for, then syncs
both trees. It is handed the (member, test-mode) pairs by the entry point, the cogs being made
before the change types that carry it, so that a service imports no cog and finds none on the bot,
and it names no group of its own: each is removed by its own group's name, so a further group is a
further pair and no change to the swap. The notice a factory reset and `/bot init` add, where no
swap runs, is built where it is needed from one fixed piece of text naming both commands
(`COMMANDS_NAMED`), which also feeds the swap's refusal line (`SWAP_PROBLEM`) and the notice that
ends the reply of each change that plans the swap, to reload Discord (`RELOAD`); only the step's
describe line names them in words. The reload notice is given by `reload_reply`, read off the swap's
step in the outcome, where the step is done with no problem: a refused swap changed nothing for a
client to reload, and a real season's end plans no swap, so the notice follows from the plan and no
outcome tests the season's kind. `!sync` is no change on the queue and ends its reply with `RELOAD`
itself once its sync has gone through. `/bot init`, a factory reset and a restore swap nothing, and
a restart, which swaps, replies to no one, so none of them gives `RELOAD`: their replies say to
reload once the bot is restarted instead (`DRIVER_RESTART`, built from `COMMANDS_NAMED`, and the
restore's own sentence, which names the commands the same way). The swap runs as the step after the
save of the toggle and of a test season's completion, abort and cancellation, and off the queue as
start-up's command sync and `!sync`'s, both trees. How a refusal is met in each, the swap being an
exception to the lane stop, is `architecture.md`'s [ARC-CHG-027]. The moments of the swap, and the
restart a factory reset's and `/bot init`'s replies name, are the core specification's [COR-TST-021,
COR-TST-024]. A swap that failed may leave the wrong form in place until the next one, which is
accepted, the remedy being a restart. With no server claimed (the core specification's [COR-TST-025]
says when that is and what it puts right), the member groups go on the global tree, which is synced,
and `/driver` and `/signup` are taken off every server in `bot.guilds`: the global commands, `/bot
init` among them, must reach Discord before a league can claim a server, and with no claim there is
no way to find the server a factory reset left showing the test-mode form.

No module's command sits under one of these groups. The retry loop for log lines runs in the
framework's cog (`framework/cogs/retry_cog.py`), which holds no command.

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out", which designs the queue; the core
specification's section of the same name holds what a league is told.

The queue that carries every change out, its lanes, its stop and its records, is the framework's
(`framework.md`, "How a change is carried out"); what follows is core's own part of it.

### A league's settings

Every settings command, core's own included, declares a `Setting`, which the framework's
`setting_change` builds into its change type (`framework.md`, "Settings").

Core's settings, each of kind `core.setting.<name>`:

| Command | Overtakes a stop | Steps after the save |
|---|---|---|
| `/bot log-channel`, `/bot interaction-channel` | yes | none |
| `/bot manager-role`, `/bot admin-role` | yes | the hub's permissions set again |
| `/bot base-role` | no | the modules told (`base_role_changed`), the hub's permissions, and the role granted to every driver where the season's configuration is fixed |
| `/bot driver-role` | no | the role granted to every driver where the season's configuration is fixed, with the signup module off to drivers holding a confirmed placement |
| `/bot hub-channel` | yes | the old hub stood down and the new one's permissions set, then the panel's refresh asked |
| `/division lineup-channel`, `/division calendar-channel` | yes | none |

**The league's roles are kept apart in one place** [COR-ROL-027], [COR-ROL-030], [COR-ROL-031],
[COR-ROL-032], [COR-DIV-026]. `league_role_held_on` (`config_service`) says which of the league
admin, manager, base and driver roles a role already is, `TeamRoleService.team_holding_role_on`
which team has it, and `division_role_held_on` (`season_service`) which division of the live season
has it, a cancelled one included. Each command that sets a role names the ones its own must not be,
and judges them in its change's check, as a rule that compares one setting with another is
[ARC-DAT-016]. A team's save and a division's judge them once more (`set_team_role_config_on`,
`division_role.held_refusal_on`): `/bot admin-role` and `/bot manager-role` overtake a stop, so one
may take the role while a save that has passed its check stands stopped, and a Retry would then
give it to the team or the division. A setting's save needs no such second look, since it ends on a
fault and is never a stopped head. `/bot init` judges `@everyone` alone, there being no base role,
driver role, team's role or live season while no server is claimed. The alternative rejected: a
constraint in the schema, which cannot compare a column with another table's rows, nor name in the
refusal what holds the role. A team's role has a unique index besides, since a team is found by its
role; nothing finds a division by its role, so a division's has none.

**Whether the bot can grant a division's role is judged as it is set, and by the confirmations of
placements** [COR-ROL-009], [COR-CNF-054]. The division change judges it at the ask and not as it
starts; `approval_checks.division_role_faults` judges it again as placements are confirmed, before
the confirmation gives it to anyone. A replacement's grants, and those of a `/driver` command (a
seat confirmed at once, a move, a reassignment), are not judged again: a role Discord refuses there
ends the job [ARC-CHG-026]. A role deleted once the season is saved, while the confirmation's grants
are running, is judged by neither: each grant stops the lane [COR-QUE-050], and `/division amend`
waits behind the stop. A league admin discards those jobs, and the replacement then gives the new
role to every confirmed driver of the division. A discarded job gives none of that driver's roles,
so their team's role, and with signups off the driver role, are given by hand, and the
confirmation's reply names each driver.

Which settings overtake a stop is `Setting.repairs_the_bot` [ARC-CHG-028], set in `bot_settings.py`
and `division_settings.py`. A step that carries the save's line writes it only once it has succeeded
(`carries_line`; `setting_change`'s docstring).

### Core's change types

Every core change type runs on the league lane; none is a conversation's. Each is registered by
`register_change_types` in the entry point, handed what it needs of another module there.

| Kind | Asked by | The all-or-nothing save | After it |
|---|---|---|---|
| `core.bot_init` | `/bot init` | the claim, the four settings and the audit entry | — |
| `core.season_setup` | `/season setup` | the season and its audit entry | — |
| `core.division_add`, `core.division_duplicate` | `/division add`, `duplicate` | the division with its teams (and, duplicated, its rounds) | — |
| `core.division_rename` | `/division rename` | the division's name, audited as a whole state | — |
| `core.division_amend` | `/division amend` | the division's fields, audited as a whole state | while the season is raced, where the role alone is replaced: the new role given to each confirmed driver of the division, a job each (`role_moves.role_move_step`), then `close`, which writes the line with the number given it and each refusal |
| `core.division_delete` | `/division delete` | the division, its rounds and teams, and each module's rows through the delete hooks | — |
| `core.round_add`, `core.round_import` | `/round add`, `add-bulk`, `add-xml` | the round or the whole import, renumbered | — |
| `core.round_amend` | `/round amend` while the season is set up | the round, renumbered | — |
| `core.round_delete` | `/round delete` | the round and its sessions, renumbered | — |
| `season.round.amend` | `/round amend` on an ongoing season | the round, the modules' part (`round_amended`) and the audit entries | timed work armed again; the modules' posts and clean-ups; last, planned by `close`, the division's calendar and the deletion of the one it replaces |
| `season.round.rearm` | a cancellation refused in its save, `/round rearm`, or a `season.rounds.rearm` | none | the round's timed work, or its next-day clean-ups alone, armed again |
| `season.rounds.rearm` | `/round rearm` with no round, `/season rearm` | none: one `season.round.rearm` asked for each round owing work (`round_rearm_requests`, which holds the stages and words every re-arming request shares) | the rounds' timed work armed again, each logging its own line |
| `season.round.cancel`, `season.division.cancel` | `/round cancel`, `/division cancel` | the rounds cancelled, the division finished, the season moved on | the modules' notices and reposts, calls taken down, the calendar, the closing line; for a division, the kept timers of a round called off earlier, removed after the save (`unarm_called_off`) |
| `season.cancel` | `/season cancel` on an ongoing season | `apply`: the divisions and rounds cancelled; then `end`: history, driver pass, season cancelled | the kept timers of a round called off earlier, removed after `apply` (`unarm_called_off`); the swap of the `/driver` and `/signup` commands, notices, reposts, calls taken down, calendars, roles |
| `season.complete` | `/season complete` | `settle`, then `end` (history, driver pass, season completed) | each division's final posts and the roles, planned by `settle` and run before `end`; after `end`, where test mode was on, the swap of the `/driver` and `/signup` commands |
| `season.abort` | `/season abort`, and `/season cancel` before the season is raced (`CANCEL_BEFORE_RACED_STAGES`) | `end`: the driver pass and the season deleted | the swap of the `/driver` and `/signup` commands, signup channels, roles, portraits |
| `season.wind_down` | a follow-on of what finished the last division | the season turned down to Pending completion | — |
| `season.review.post` | `/season placements-review`, `config-review` | none: the question's row is its job's `record` | the review's posts and its expiry timer |
| `season.review.take_down` | the expiry timer, start-up, a refused press, Approve | `forget`, which drops the row | before it: one `delete_messages` for every message of the review (`bulk_delete`), then, unless the review was confirmed, `post_expiry` |
| `season.configuration.confirm` | ✅ Confirm configuration | the stage, signup's kept settings, the audit entry | — |
| `season.approve` | ✅ Approve | sessions, points snapshot, placements committed, the season Ongoing | arming, roles, lineups, calendars, the modules' opening posts |
| `season.placements.confirm` | ✅ Confirm placements, mid-season | placements, the season back to Ongoing, the audit entries the modules' part hands back after its own, its details stated beneath the change's log line, the closing step (one holding no connection) naming each mention in them as the log channel names a member | roles, lineups |
| `season.approve.tell`, `channel.tell` | an approval, or a mid-season confirmation, refused or discarded | none | one line in the review's channel |
| `core.driver_*` (the other eight) | `/driver …` | the seats or the state, and the audit entry (an assignment, a move and a pasted list refuse, as they are asked and as they start, a driver who has left the server [COR-PLC-007], and a reassignment a new account that has [COR-ACC-013], and the reply to each change says of one who has that they have [COR-PLC-038]); `core.driver_assign_bulk` seats every driver of a pasted list, an entry for each; a save that commits a seat (`core.driver_assign` confirmed at once, `core.driver_assign_bulk`'s confirmed lines, `core.driver_move` into another division) also writes the audit entries the modules' part of `seats_committed` hands back, and states its details beneath the change's log line, the closing step (one holding no connection) naming each mention in them as the log channel names a member | role moves, lineups (`core.driver_assign` and `core.driver_assign_bulk`: only for a seat confirmed at once; `core.driver_unassign`: none; `core.driver_reject`: role moves only; `core.driver_reassign`: role moves, the modules' jobs and the portrait's discard, no lineup) |
| `core.driver_nationality` | `/driver nationality` | the profile's nationality and the audit entry, judged again on the save's connection, save the refusal of a driver who has left the server, which asks Discord and so is the check's alone | — |
| `core.team_*` (four) | `/team add`, `modify`, `remove`; `/team modify` on the Reserve team asks `core.team_reserve_role` | the list and the role mapping, audited | role moves |
| `core.test_mode_toggle` | `/test-mode toggle` | the flag, the modules' part, the audit entries (its own and those the modules' part hands back); turned off, only the flag cleared: every fake driver is kept | the swap of the `/driver` and `/signup` commands, the jobs the modules hand back for what test mode posted, the backup deleted |
| `core.test_mode_purge` | `/test-mode purge` | `close`, last: a save writing the line | before it: one `choose` for each channel previewed, then one `delete_message` for each message it chose |
| `core.test_roster_add` | `/test-mode roster add` | the fake driver at Not Signed Up, with no seat, and the audit entry | — |
| `core.test_roster_add_bulk` | `/test-mode roster add-bulk` | every driver of the file the server does not already hold, created at Not Signed Up with no seat, and an audit entry for each created; a held driver is left as it stands | — |
| `core.test_roster_sign_up_bulk` | `/test-mode roster sign-up-bulk` | every driver of the list created as `add-bulk` creates one, a held driver at Not Signed Up taken as it stands, signed up and approved by signup's hook, and left Unassigned with no seat; an audit entry for each addition made, and signup's for each start and approval | — |
| `core.test_roster_remove` | `/test-mode roster remove` | the fake driver deleted, their history kept, and the audit entry | — |
| `core.test_roster_clear` | `/test-mode roster clear` | every fake driver of the division deleted, their history kept, and an audit entry for each | — |
| `hub.refresh` | the bot, wherever what the panel offers may change | none: the panel's id is its job's `record` | the old panel deleted where the hub moved |
| `calendar.sync` | `/division calendar-sync` | `close`, last: a save writing the line | before it: the post, then the deletion of every message of the calendar it replaced |
| `core.pictures.dates_restyled` | the bot, after a setting changes the zone or a format the pictures draw dates in, or switches the calendar output (`dated_pictures.py`) | none: it only carries the jobs it was asked with | each job found as it was asked, in the order found (each calendar post, then the deletion of every message of the calendar it replaced; each check-in picture swapped in place); on the league lane, repeatable, never turned away as a repeat; a discarded calendar post is named in the log [COR-CAL-023]; the notices of the pictures drawn are added to the reply of the setting that asked for it (`tell_image_notices`) |

Each module's switch is a change of the module's own, of kind `module.on:<name>` or
`module.off:<name>` (`module_on` and `module_off` in `framework/models/change.py`), which
`ModuleCog` asks for by that kind.

**A switch-on of a module that keeps channels does its reading before its save.** Weather, results,
attendance and signup keep their channels while off, so each switch-on is a `Setting` with a step
before the save (`Setting.before`, `framework.md`, "Settings"): `kept_channels_check`
(`core/services/modules/kept_channels.py`). It takes the reader of the module's own channels that
each switch-on hands it (`KeptReader`: a connection and the live season's divisions in, the kept
channels out, awaiting only the connection; a kept channel is a division's, or the server's, as
signup's is, and then names no division and is spoken of as "the signup channel"; its needs are
fixed, or a `NeedsOf` the check hands the server where the server's settings decide them, as the
base role decides signup's), asks the registry which are taken (`find_channel_use`, through the
bot's `channel_uses_read` hook, which every module holding channels answers), and `channel_presence`
which are gone or unusable. `architecture.md` gives the arrangement in "Turning a module on and
off", and [ARC-CHG-031] the invariant the reading rests on; core_specification.md [COR-MOD-013] and
[COR-CHN-011], gives the rules a league sees. `live_divisions_on` (`channel_registry_service`) names
the divisions of the live season, which the registry and the check both read, so that they judge the
same channels.

**An output switched to a picture does the same before its save.** The image module's toggle and its
switch-on run `picture_channels_check` (`core/services/modules/picture_channels.py`) as a step
before the save, handed a reader of the outputs the change switches on. It gathers the channels they
post to through the `picture_channels_read` hook, in the connection the reader used and with
`live_divisions_on(db, cancelled=False)`, so that a cancelled division's channels are passed over,
and judges each distinct (channel, needs) once with `channel_presence`. `core_picture_channels` is
core's own answer, for the lineup and the calendar alone: each division's channel, and the command
channel once for both, their needs those of `DIVISION_CHANNEL_NEEDS` and `INTERACTION_CHANNEL_NEEDS`
with the file a picture attaches added (`attaching`, `channel_needs.py`). Its `drawing` parameter is
kept for the shape every answer has and is not asked. `architecture.md`, "Turning a module on and
off", gives the arrangement and why the drawing is not asked; core_specification.md [COR-CHN-011],
the rules a league sees.

Each file's docstring holds its change's check, its steps and the reason for each. These shapes
recur:

- **A save that judges again.** A change whose state may move between its check and its save judges
  again on the save's connection; a refusal found there writes nothing and ends the change rather
  than stopping the lane (`core.round_amend`, `core.driver_reassign`, `season.round.amend`,
  `core.division_add`, `core.division_duplicate`, `core.division_amend`). An approval or a
  mid-season confirmation retried after a fault plans its judgement again before it saves.
- **An amendment is judged by core and by each module, as it will be saved.**
  `judged_with_the_modules` derives the changes through `as_saved` once, and the save derives them
  again, so every module's part and the write see the same changes: a round made a mystery round
  carries `track_name: None`. It asks
  `amendment_judged` of each module, handing no module's windows: each reads its own, and keeps in
  its `AmendmentPart` what its later steps need (attendance its lead times). The `judge` job's
  record is `{judged, kept}`, the parts' `kept` merged and stored as given, named by no module, and
  handed back by the save and the arming to every module, each reading only its own; a module
  finding none of its own in a record made before an update reads afresh. The save's own record
  holds, beside what the parts kept, `changed`, each field asked whose value differs, as `[field,
  old, new]` in the values stored: core words none of it for a module, and a module that tells its
  own channel what changed words it itself. Where the save was made, the arming hands each module
  both records, the save's over the judgement's. The steps a module plans for an amendment are
  worded by the module (`amendment_step_failure`), so core's outcome names none of them.
- **A test-mode flush is whatever the modules hand back.** A change that switches test mode off or
  ends a season plans the jobs `test_mode_flushed` returns, on the save's connection. The abort,
  which plans them before the save that switches test mode off, asks (`fill`) with a flag that the
  jobs are due only where test mode is still on as each comes up, and the module's job reads it;
  core names no module's step. No module signs up to it now: weather's posts come down as what
  should be up is compared with what is (`framework.md`), at a season's end and as test mode ends
  alike.
- **Core's exceptions to a fault stopping the lane** [ARC-CHG-023] are `/bot init`'s save, a
  `Setting`'s steps before its save, its save and the steps after it, a role move
  (`role_moves.role_move_step`) and the swap of the `/driver` and `/signup` commands after a
  test-mode change (`driver_commands.swap_test_mode_commands_step`). `/season setup`'s docstring
  says why its save stops the lane where `/bot init`'s does not.
- **A step the league cannot discard** is marked so where dropping it would leave a season or a
  round stuck: the approval's arming, an amendment's arming, a cancellation's save, and a review's
  `forget`. A re-arming's two jobs can be discarded, since `/round rearm` puts the work back, and
  the stop notice and the log name it. The mid-season confirmation has none, for the reason its
  docstring gives.

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts". What each kind of job does when missed is
the core specification's [COR-RST-014, COR-RST-015].

### Core's round jobs

The scheduler a round's jobs are armed on, its one callable, `_one_off_timer_job`, which runs each
handler through the job runner, and its job store, is the framework's (`framework.md`, "The
scheduler").

`RoundJobs` (`core/services/rounds/round_jobs.py`, on the bot as `round_jobs`) is core's side: it
arms and cancels a round's jobs, removes any stale season-end job, and reads test mode's pending
jobs and queued events, through the scheduler's generic calls. A round's job is named from the
round's id and its kind (`_round_job_suffix`), never from its number, since a renumbering would let
one round's jobs overwrite another's. The services that arm or cancel a round's jobs are handed it
by the builder, a module's wiring or a cog; the cogs, the wirings and the builder alone read
`bot.round_jobs`. It is handed the database path as well as the scheduler, to read the rounds it
cancels for (`cancel_live_rounds`, which nothing asks now: weather's switch-off has no timer to
remove). It holds the scheduler under a name other than `_scheduler`, which the check that nothing
reaches past the scheduler reads as a reach wherever it appears outside the scheduler.

**A module signs up which of its kinds a round called off keeps** (`sign_up_kinds`'s
`kept_when_called_off`, read back as `kept_kinds`). Core names none: attendance marks its call and
results the round's own time, because each of those posts a notice of its own in the post's place,
at the post's moment, and so needs its timer. A round's cancellation removes the others (`only`, the
kinds less the kept) and leaves the two to find the round called off when they fall due; no new kind
of timer carries a notice, so the restart rule that each handler judges its own moment from the
database holds for it as for any timer. Weather signs up no kind: its note of a round called off is
worked out from what is saved, as every post of its is (`weather_module.md`).

A module's own standing job is its module's [ARC-TIM-012].

### Core's own timed events

Core has one timer of its own, `review_expiry`. A review's `arm_expiry` job arms it from the moment
the question's job was marked done, so the window starts when the question appears; how long the
window is, `REVIEW_WINDOW`'s comment says. When it fires, `review_expiry_timer` reads the row again
and asks `season.review.take_down`, or nothing where the review is gone or already being taken down.
What became of a review's button is held in memory (`_PRESSES`), for the reason its comment gives.
**Missed while the bot was down**, the timer fires on start, and finds the review already in hand:
start-up's step for expired review prompts, core's first, asks the take-down first, since the
scheduler is paused until start-up ends.

**A round's timed work is armed by three changes**: the season's approval (its `ARM` job), and the
amendment and re-arming of a round (`round_amend_change`), through `RoundJobs.arm_leads`. The rules
they serve are [ARC-TIM-008] to [ARC-TIM-011]; what follows is core's own code.

- **`RoundLead`** (`core/models/round.py`) is the plain record a module answers with: a timer's
  kind, its offset from the round's moment, its label, and the marks core reads (armed only while
  ahead, a clean-up, left to `/test-mode advance`, run at once by an amendment, the words the
  approval's date check quotes, and `without_timer` for one no timer is set for, its module's work
  falling due without the scheduler, as weather's phases do). It names no module.
- **`arm_leads`** gives each lead that has a timer the id, name and key a round's timer has always
  had and arms it, nothing more. Running a lead at once (`run_lead_now`), or under test mode taking
  down the job just armed for a moment already past, stays in the amendment's arming step, chosen by a
  lead's marks, never by its kind.
- **The approval** reads every module's leads through `read_round_leads` and arms them for every
  round. **The amendment and re-arming** take them from each module's `round_armed`, a
  `RoundArming`, and a round already raced, or ended not held, is armed its clean-up leads alone,
  from the approval's read (`read_round_leads`).
- **A re-arming** is one change (`round_rearm_change`) with two askers. Its scope is told apart by
  the command in its payload: the bot's, after a refused cancellation, keeps the scope it was asked
  with, while a league manager's `/round rearm`, and each re-arming a `season.rounds.rearm` asks,
  judge the scope from the round when it runs, through `rearm_owed` (`core/models/round.py`), the
  one judge the refused cancellation's follow-on asks too, so that a round's owed work is decided in
  one place. Refusal and dropping are told apart by who asked: a member's request is refused by its
  season's stage, as `/round cancel` is; a bot's, the follow-ons of a `season.rounds.rearm` among
  them, is dropped, since a refusal would stop its lane. The arming takes the round's standing jobs
  down by the round's id before it arms, since a job left under a number the round no longer has
  would otherwise fire beside the new one. `season.rounds.rearm` arms nothing: its one job asks a
  re-arming for each round owing work. A re-arming's judging and arming can each be discarded; a
  discarded judging arms nothing, a discard leaves the round as it stands, and `/round rearm` is the
  remedy. The pictures a re-arming drew are listed to whoever asked: a league manager's
  `/round rearm` of one round ends its own reply with them, and each re-arming the bot asks adds
  its round's to the reply that asked for it (`tell_image_notices`).
- **`results_left_to_advance`** is core's one rule for whether test mode leaves the submission to
  the advance; where it does, the approval and the amendment drop the leads marked as left to it.
- **`sign_up_kinds`** is where a module signs its round kinds up at build; `RoundJobs` knows a job
  is a round's, and which phase it is, by that register alone.
- **`clean_up_moment`** is core's one shared next-day figure; every other moment is the module's
  own function (`forecast_leads`, `check_in_leads`). Results' reason for answering every round is
  in `results_module.md`, "Timed work and restarts".

### Start-up

`main()` reads the settings, swaps in a staged restore, applies the migrations, builds the bot and
connects it, in that order (`test_migrations_run_before_the_bot_connects`). When Discord first
reports the bot ready, the framework's `start_up` runs once per process, as the sweep of everything
that came due while the bot was stopped.

Its design is the framework's (`framework.md`, "Start-up"); what follows is which steps it runs, and
in what order.

The steps are signed up to `StartingHook` by the builder (`_sign_up_to_starting`): core's three, by
name, then each module's, by the module's own `start_up_steps` function in its wiring bound to the
bot, under the module's switch key, the modules in the order the core specification lists them
(`test_the_builder_orders_the_start_up_steps`). A module's function names its steps in its own order,
with the comments that order them. Each step is a recovery, which looks its work up when it runs;
turning each into the handler for its kind of job, called in the module's turn, is the module's
own design pass. Weather has no step among them: after the last module's steps, still inside the
sweep, the framework has the change queue compare every post with what should be up ("comparison of
the posts", `framework.md`, "Start-up"), which is where what a stop or a restore left owed to a post
is found.

| Turn | Step | What it does |
|---|---|---|
| core | expired review prompts | asks each standing review's take-down, and routes its Approve view again |
| core | hub | routes the hub's buttons again and asks the panel's refresh |
| core | confirmations left open | asks `confirmation.lapsed_at_start`, which records each private confirmation the last run left open as lapsed; inside the sweep, so ahead of any this run opens (`framework.md`, "Posting to Discord") |
| signup | signup close timer | asks the close of a signup window whose close passed, or the arming of the timer of one still ahead |
| signup | wizards | asks the ending of each signup whose channel is gone, the release of each driver awaiting a correction parameter, and the expiry of each signup left unanswered for 24 hours; arms nothing |
| signup | held signup channels | asks the deletion of each hold past its `held_until`, whatever signup's switch says (`runs_while_off`); arms nothing |
| results | amendment sweep | arms results' standing sweep of lapsed amendments |
| results | orphaned amend channels | asks each open amendment's lapse; before the submission channels, for the reason its comment gives |
| results | orphaned submission channels | asks each open submission's review or restart, or the replacement of its channel where that is gone |
| results | missed round starts | asks the opening of each round whose start passed while the bot was down, and the lineup of each postponed round whose new start passed, through the `results` job's own handler |
| attendance | missed check-in calls | asks each check-in call that fell due |
| attendance | RSVP views and deadlines | routes each check-in message's view again and asks each deadline passed |
| attendance | missed check-in clean-ups | asks each check-in's clean-up that fell due |
| image | portrait refresh job | arms the image module's daily refresh |
| framework | comparison of the posts | asks for what puts each post right, whichever part's it is |

Results also arms the amendment sweep when it is switched on (`module_on_results`'s `After` step),
and its switch-off removes it (`results_off_change`'s `disarm_sweep`), so the sweep runs whenever
results is on, a restart or not. The builder records the moment the bot came up
(`LeagueBot.came_up_at`), which the wiring hands to results' `results` job and its catch-up alike,
so both judge a start passed while the bot was down against one value.

### The clock

Core's services and change types judge by the queue's clock, which the builder hands them
(`framework.md`, "The clock"); the season review's take-down judges a message's age by the
time its job is handed.

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord", which lays out the four handlers and their
files; this section says what core posts through them.

| Post | Kind | Channel | Posted by | Found again by |
|---|---|---|---|---|
| A division's lineup | standing post | `divisions.lineup_channel_id` | `lineup_posting.lineup_step` → `LineupPoster.refresh_lineup` | `divisions.lineup_message_id` with `lineup_message_channel_id`, saved in the job's `record` |
| A division's calendar | standing post | `divisions.calendar_channel_id` | `calendar_post_service.calendar_steps` | `divisions.calendar_message_ids`, every message in order, with `calendar_message_channel_id`, saved in the job's `record` |
| The hub's panel | standing post | `server_configs.hub_channel_id` | `hub_service.refresh_panel`, which edits in place or posts again where gone | `server_configs.hub_message_id`, saved in the job's `record` |
| A season review's report, pictures and drawing notice | notice | the channel the review was run in | `season.review.post`'s jobs | the question's row (`season_review_prompts.report_message_ids`), every message of each |
| A season review's question | notice | as above | `post_question` | `season_review_prompts.message_id` |
| A review's expiry or closing notice | notice | as above | `season.review.take_down`'s `post_expiry` | not kept |
| The approval's batch notice | notice | the review's channel | `season.approve`'s `post_batch_notice` | its job's result, read by the job that deletes it |
| A line to the review's channel | notice | the review's channel | `season.approve.tell`, `channel.tell` | not kept |
| A module's cancellation notice | notice | the module's channel | `cancellation_notice_service`: `post_cancellation_notice`, which attendance's job calls and which drops the message, and `post_cancellation_message`, which results' job calls and which hands back what the handler gives, every message of the note | not kept, except results', in `called_off_notes`, where its switch-off finds it again |

The log channel's lines and the stop notice are the framework's (`framework.md`, "Posting to
Discord"). A replaced standing post of core's is deleted by a job after the new one, built by the
framework's `standing_posts`;
`test_the_text_lineup_is_posted_before_the_old_one_is_deleted` and
`test_moving_the_hub_posts_the_new_panel_before_deleting_the_old` pin it.

**The calendar's two jobs are core's own** (`calendar_steps`, registered by each change that posts
it). An amendment, the cancellations and results' ending of a round with every session not held
share the words for a discarded one (`calendar_left_undone`); the other changes that post it word
their own discard. An amendment's `close` plans its post, so a discard of the `close` is named in
the same words, where the save read the division's calendar as posted. A season cancelled for good
words its own for a discarded post alone, no command posting its calendar again. A textual calendar
too long for one message stands in several: the deletion takes down every one, and a discard of it
links each one left.

**The season review hands each section and each picture's text to the handler whole.** One too long
for one message is posted as several, and each job hands back every id in `new`. The question's row
is keyed by the message that carries the button, the last of the question's; its earlier messages
join `report_message_ids`, so that the take-down deletes them all.

**Where a picture falls back to text** [COR-CAL-018, COR-LIN-016]: the lineup's in
`LineupPoster._refresh_lineup_post`, the review's in `season_review_changes`' `draw_and_post`,
and the calendar's in `post_division_calendar`, whose `commanded` parameter tells a posting a member
asked for from one that was not (`test_an_uncommanded_posting_falls_back_to_the_text`). The lineup's
and the calendar's post job ask for text on every try after the first (`as_text`); the review's
draws its picture again on every try.

**A stopped picture is kept under its label** (`DrawnKept`, the framework's): the calendar's, the
lineup's and the review's jobs hand back its lines, its notices, why it was not drawn and what
became of its text, with a failure or with the result. A commanded calendar that could not be drawn
has no text standing for it, so a try after its save failed gives the refusal kept and posts nothing
[COR-CAL-017, IMG-PST-008]; a picture Discord refused is still tried again as text
(`test_a_calendar_sync_whose_refusal_was_not_saved_posts_nothing_on_the_retry`).

**A fallback line says what puts the picture right by where its fault lies.** There are three
places, which `FaultSource` names (`core/models/fault_source.py`, plain data with no Discord and no
database): the league's own template or artwork, the bot, and the host that has not installed
Inkscape. The pictures carry it (`CalendarPicture` and `LineupPicture`, `fault_source`), a posting's
result and the review's result carry it as a field because a job's result is persisted, and a path
that carries only words carries it in them (`FaultWords`, a `str` marked with its source, which
`source_of` reads back and takes a plain string as the league's). The wording of each is one place,
`picture_remedy` in `image_drawing.py`, beside the protocol, since core owns it and no module may
own another's; a stop notice says the same in a short form naming no command, `why_not_drawn` beside
it [COR-QUE-089], which each posting job words itself, as the framework may not import core. What
each says is the image specification's [IMG-PST-014], `CONVERTER_ABSENT` naming
the converter as the image module's `CONVERTER_NAME` does, which a test holds it to, as core cannot
import it. Each posting module's remedy [ARC-MOD-018] names its own step (`picture_remedy`, or
`with_host_remedy` for a line the image module marked as the converter's absence); a line where
nothing posts the picture again ends with its own tail instead of the step. Where core catches a
fault the drawing raised (`render_for_command`, `post_division_calendar`, `_refresh_lineup_post`,
`draw_and_post`), it words it by its kind alone (`describe_fault`), the detail being in the host's
log, and records the bot as its source; a picture not drawn (`PictureNotDrawn`) keeps its words and
the source the drawing gave it. The fault paragraph of the review's reply ends with one sentence for
each source among its pictures, in the order league, bot, host, since one review may hold pictures
of each.

**Who a post may mention is stated where it is sent** [ARC-PST-009]; who that is, is the core
specification's ([COR-LOG-014], [COR-QUE-074]). `post_cancellation_notice` and
`post_cancellation_message` post with the mentions their caller, a module's notice job, hands them.

**Core's posts off the queue** are among the exceptions of [ARC-PST-004]: `BotCog`'s factory reset;
the framework's are `framework.md`'s. `/team lineup` answers the member with its picture as a reply
and records nothing but its notices, which go to the log opening with the member and the command
(the core specification's [COR-LIN-018]).

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### The hook types

The hook types, `Hook`, `AwaitedHook` and `StartingHook`, are the framework's (`framework.md`, "The
hook types"); the builder makes every hook and signs the modules up.

### The hooks core declares

Each is declared on `LeagueBot`, whose comment on it says what it hands over and what core does with
the answers. "A" is an `AwaitedHook`, "P" a plain `Hook`; the subscribers are in sign-up order,
which each `_sign_up_to_*` docstring states where it matters.

| Hook | Type | Subscribers | Core calls it in |
|---|---|---|---|
| `starting` | `StartingHook`, read rather than called | core's three steps, then signup, results, attendance, image | `start_up` |
| `round_leads_read` | A | attendance, weather, results | `round_moments.read_round_leads`, called with no arguments: for the season's approval (its date check and its arming), the placements review's date faults, the status and a clean-ups-only re-arm; results answers whatever its switch |
| `amendment_judged` | A | attendance, weather, results | `round_amend_change`, and `/round amend`'s confirmation (`round_cog`); handed no windows, each module reading its own and keeping what its later steps need |
| `round_amended` | A | weather, attendance | `round_amend_change` |
| `round_clean_ups_due` | A | attendance | `round_amend_change` |
| `round_armed` | A | attendance, results | `round_amend_change` |
| `amendment_steps` | P | attendance | `round_amend_change` |
| `amendment_step_failure` | P | attendance | `round_amend_change` |
| `division_rounds_changed` | A | results | `cancellation_changes` (`/round cancel`, after the round is cancelled) and `round_amend_change` (after the renumbering, where the moment changed), each inside its save, which returns the follow-ons handed back |
| `cancellation_refused` | A | results | `cancellation_changes` |
| `rounds_called_off` | A | results, attendance | `cancellation_changes`, which hands it every round the cancellation concerns, each marked called off or not: the one round of `/round cancel`, every round of the division for a division's, and every round of each division not already cancelled for a season's (whose `with_division` steps core plans for the divisions still running alone), since what a round raced or ended as not held left posted has lost the timer that would have taken it down |
| `cancellation_notices` | A | attendance (twice: its notice, its sheet's redraw), weather, results (twice: its notes, its standings' redraw) | `cancellation_changes`, and `season_service.end_round_not_held_on`, results' not-held round end's writer; each hands the hook the round, where one is cancelled, and the moment it judges at (`now`); the hook carries what each module posts for a division told of a cancellation, its notices and its reposts, in the order the subscribers sign up, with any log line for the save to write among its own, and a module names a job it plans in its own payload (`notice_target`, `picture_target` with `redo`, and `earlier_post_stands` where no command redoes it, `deletion_target`), since core names a discarded job by what the payload says |
| `cancellation_steps` | P | results, attendance (four, the last its sheet's redraw), results (twice: its notes, its standings' redraw) | `cancellation_changes` |
| `rounds_made_final` | A | results | `season_service` (`end_rounds_awaiting_results_on`, `close_raced_rounds_on`) |
| `placements_confirmed`, `placements_confirmed_steps` | A, P | results, attendance | `season_approval_change` |
| `seats_committed` | A | attendance | `driver_changes` (an assign confirmed at once, a move into another division), `driver_assign_bulk_change`, `mid_season_confirm_change`; the season's approval does not call it, since nobody can have been sanctioned in a season not yet approved |
| `configuration_confirmed` | A | signup, image | `configuration_confirm_change` |
| `confirmation_refused` | A | results, signup, attendance | `confirmation_refusals.read_refusals`, called by the placements report, the press, `approval_checks` and `season_approval_change`'s queued check, which hands every subscriber the season and the server where its caller has one; a caller with none passes None, and a subscriber that needs the server then judges what it can without |
| `configuration_faults_read` | A | signup | `approval_checks` |
| `review_sections_read` | A | signup, attendance, results, weather | `review_sections` |
| `division_lines_read` | A | results, attendance, weather | `review_sections` |
| `division_channel_faults_read` | A | core, weather, results, attendance | `approval_checks` (core's own subscriber, `core_division_channel_faults`, names the lineup and calendar channels, and `division_channel_faults` asks for the rest) |
| `driver_names_read` | A | signup | `approval_checks` (the unsettled signups, named by their latest signup) and `driver_names`, core's reader of how a driver is named (name and username only: the nationality is the profile's), which answers nothing about whether a nationality is accepted; the builder hands the hook, and image, results and attendance each ask the reader with it for every picture and ordering that names a driver |
| `fingerprint_areas_read` | A | weather, results, attendance, signup, image | `season_fingerprint_service` |
| `channel_uses_read` | A | weather, results, attendance, signup | `channel_registry_service.find_channel_use`, and `kept_channels_check`, which asks it as a module is switched on; weather, results, attendance and signup answer it only while their own switch is on |
| `picture_channels_read` | A | core, weather, results, attendance | `picture_channels_check`, which the image module runs before an output is switched to a picture and before it is switched on; core answers for the lineup and calendar outputs alone (its own channels and the command channel), and weather, results and attendance answer only while their own switch is on |
| `setting_channels_read` | A | weather, results, attendance, signup | `factory_reset_service.gather_targets` and `test_mode_purge.purge_channels` |
| `held_messages_read` | A | core, the framework's posts, results, attendance, signup | `test_mode_purge.preview` and the `choose` job of `core.test_mode_purge`; each answers whatever its module's switch, the ids of the messages its part holds a record of, in any season (core's is `core_held_messages`, and `poster.held_messages` answers for every post of the shared part, weather's among them) |
| `base_role_changed` | A | signup | `bot_settings` (`/bot base-role`'s step) |
| `driver_turned_down` | A | signup | `driver_changes`, `season_lifecycle_service` |
| `driver_account_changed`, `driver_account_changed_steps` | A, P | signup | `driver_changes` (`/driver reassign`) |
| `picture_dates_restyled`, `picture_dates_restyled_steps` | A, P | core, to the first only (the calendars of the divisions still racing: `calendar_restyled`), attendance, to both (the check-in calls' pictures: `check_in_restyled`) | `redraw_after`, the step the image module's presentation settings and calendar toggle run after their save; it asks each part for the jobs that post again what it owns that draws a date, and asks them as the one change `core.pictures.dates_restyled`, whose calendar steps are `calendar_steps`' own and whose other step definitions are gathered from the steps hook as it is built. Image asks the hook and signs up to nothing |
| `divisions_raced_read` | A | results | `driver_service`, `test_roster_changes` (the roster's removal and clear) |
| `signed_up_read` | A | signup | `test_roster_changes` (add, add-bulk, removal and clear) and `test_roster_sign_up_change` (sign-up-bulk), and through them `test_roster_service`'s allocator and import check: which accounts hold any signup record |
| `fake_signups_ready_read` | A | signup | `test_roster_sign_up_change` (the faults standing in the way of signing fake drivers up, gathered into the refusal) |
| `fake_signups_approved` | A | signup | `test_roster_sign_up_change` (signup's record of each driver's signup, and its passage to Unassigned, in the save, and each driver's nationality, where the list gave one) |
| `final_round_read` | A | results | `season_end_changes` |
| `season_completed`, `season_completed_steps` | A, P | results, attendance | `season_end_changes` |
| `season_standing_read` | A | results | `season_end_service` |
| `season_end_refused` | A | results | `season_end_service` |
| `season_end_closes`, `driver_returned_jobs` | P | signup | `season_lifecycle_service` |
| `drivers_returned` | A | signup | `season_lifecycle_service`, `season_end_changes`, `cancellation_changes` |
| `season_end_steps` | P | signup | `season_lifecycle_service` |
| `drivers_deleted` | A | image | `season_end_service` |
| `test_mode_turned_on` | A | results | `test_mode_toggle_change` |
| `season_approved` | A | results | `season_approval_change` |
| `test_mode_flushed` | A | none | `test_mode_toggle_change`, `season_end_changes` (the season's end, and the abort's `fill`) and `cancellation_changes` (a season's cancellation), which plan the jobs it hands back and name none |
| `pending_steps_read` | A | weather, attendance, results | `test_mode_service` |
| `round_progress_read` | A | weather, attendance, results, in that order, which is the order of a round's lines | `season_progress.build_season_status`, handed the rounds, the time and the `(round, kind)` pairs the scheduler holds |
| `in_memory_state_cleared` | P | results, signup | `in_memory_state.clear_in_memory_state` |
| `rounds_deleted`, `divisions_deleted`, `season_deleted`, `profiles_deleted`, `profiles_merged`, `bot_packed` | A | see "The database" | see "The database" |

**The steps a module hands back** [ARC-MOD-008]. Where a hook's subscribers hand back jobs to plan,
a plain hook beside it (`*_steps`) carries each module's step definitions by name, which core merges
into the change type's steps (`season_lifecycle_service.steps_of_the_modules` and its callers). Core
then plans what it is handed without knowing whose it is. The merge refuses two different steps of
one name at start-up rather than let the later overwrite the earlier (see `steps_of_the_modules`'
docstring).

### Keyed hooks

Core's keyed hooks [ARC-MOD-009]:

| Keyed hook | Key | Signed up by | A key nobody signed up |
|---|---|---|---|
| `ModuleService.register_switch` | the module's switch name (`images` for the image module) | `register_module_switches` | `SwitchNotSignedUp` (`test_a_switch_no_module_signed_up_for_is_an_error_not_off`) |
| `SchedulerService.register_timer` | the kind of timed job | `register_scheduler_callbacks`, and `register_change_types` for one-off timers | logged and passed over |
| `AdvanceSteps.register_step` | the kind of a round's job | `register_scheduler_callbacks`, beside each kind's handler; weather, which has no timer, signs its steps up alone | `AdvanceStepFailed` (`test_advance_reports_a_kind_with_no_step_signed_up`) |
| `HubOptions.register_option` | the option's key, part of the button's custom id | `register_hub_options`, which signs core's About | a press refused |

`ModuleService` and `SchedulerService` are the framework's (`framework.md`, "The module service"
and "The scheduler"); core asks for a module's switch by the module's name.

### The dependency table

`NEEDS` in `core/models/module_dependencies.py` holds one entry, attendance needing results; `needs`
and `taken_down_with` read it. Its names are the modules' folder names, the ones `.importlinter`
uses, so the table and the import rules cannot drift apart
(the linter's `contracts-between-modules`). A name it does not hold needs nothing,
which is how `/module`'s "images" reads (the docstring). `ModuleCog` reads it to refuse an enable
whose dependency is off and to warn of what a disable takes down [ATT-MOD-023]; the builder hands
results' switch-off attendance's, for the cascade, which gives back the follow-on that asks the
withdrawal of the calls standing, so that results asks it without naming attendance's kind.

### The image protocol

`ImageDrawing` (`core/services/modules/image_drawing.py`) declares what core asks of the image
module, and the image module's class of the same name implements it; the builder makes it and
attaches it as `bot.image_drawing`. Its methods fall in six groups:

- **Capacity questions**, each answering what the template cannot hold, or nothing: the four
  placement guards (`TemplateCapacityService`), a round's (`round_add_changes`), and the season
  review's.
- **Gates and pictures**: `calendar_wanted`, `calendar_attaches_files`, `draw_calendar`,
  `lineup_wanted`, `lineup_attaches_files`, `draw_lineup`, `draw_lineup_for_command`,
  `draw_review_lineup`, `discard_picture`. The review's lineup is drawn through
  `draw_review_lineup`, as the builder's drawing of a review's picture asks it, so that every
  picture core draws is drawn through this protocol and a change to the protocol reaches each of
  them. What a gate that cannot be read answers is `architecture.md`'s [ARC-ERR-021].
- **The review's image section and its faults**: `rasteriser_fault`, `review_section`,
  `nationality_review_lines`, `template_faults`, `colour_shortfall_problems`, `portrait_fault`. The
  image module words each; core decides which refuse. The module docstring says which faults each
  lets out. Both reviews ask for the section through one function
  (`season_review_report.image_section`), handed whether the module is on: `review_section` while it is,
  `nationality_review_lines` (the switch's line alone) while it is off, since the switch governs
  whatever the module's own says. The function is one stated exception to the catch-all rule for both
  asks, whose handling is `architecture.md`'s [ARC-ERR-021]. *Rejected:* a second helper for the off
  section, which would be a second catch-all to name for the same reason.
- **The fingerprint's part**: `artwork_signature`.
- **The nationality switch**: whether a driver's nationality is accepted at all, whatever the image
  module's own switch says, true where the league holds no image configuration.
  `nationality_accepted_on(db)` reads it on the connection the caller holds, and is asked by
  `/test-mode roster sign-up-bulk`'s check and by `/driver nationality`'s, at the ask, as the change
  starts and in the save. `nationality_accepted()` reads it on a connection of its own, and is asked
  by signup, which is handed the drawing as this protocol. No picture asks either: each is given its
  drivers' flags by the image module (`image_module.md`, "The flag of a driver"). The answer stays
  the image module's alone: a nationality is a picture's matter, and a league without the signup
  module has the same switch. *Rejected:* a hook the modules answer, since there is one answer and
  one owner.
- **Portraits**: `discard_portraits`, for a reassign. A season's driver pass discards through the
  `drivers_deleted` hook instead.

`TemplateCapacityService` and `LineupPoster` are handed the drawing by the builder; the cogs read it
off the bot.

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures", which names each failure path and every
stated exception, core's among them; each docstring there named carries its reason.

| Starting point | The code |
|---|---|
| The slash-command sync at start-up | `_when_ready`, which the bot's `on_ready` calls and which logs a refusal on the host and reports it to the log channel by `start_up_failure_line` |

The framework's failure paths, a command, button or form, a Discord event, an autocomplete, a
change, a scheduled job, a background task, the start-up sweep and the retry loop, and the log
writer's containment of its own faults, are `framework.md`'s ("Errors and failures").

**Core's refusal and fault types**, each caught by name; the framework's, `Refused` among them,
are `framework.md`'s:

| Type | Where | What it is |
|---|---|---|
| `PackRefused` | `core/services/upkeep/pack_service.py` | `/bot pack`'s refusals, worded by the cog from its fields |
| `InvalidDriverTransition` | `core/models/driver_profile.py` | a fault: a move past the transition table, caught by a caller that expects the race |
| `InvalidStageTransition` | `core/models/season.py` | a season asked to move to a stage its lifecycle does not allow from where it is |

---

## Constraints a later reader might tune away

Each is stated where it lives and pinned by the test named. The framework's are `framework.md`'s.

| Constraint | Stated in | Pinned by |
|---|---|---|
| Only Discord's not-found says that a driver has left the server: any other failure to look them up answers that they have not, rather than tell a league that somebody has gone who may not have | `has_left_server`'s docstring | `test_only_a_member_discord_does_not_find_has_left_the_server`, `test_a_network_fault_says_nothing_of_whether_a_driver_has_left`, `test_a_move_is_not_refused_where_discord_cannot_say_whether_the_driver_has_left` |
| Teams are ordered in Python, never by SQL | `team_order_key`'s docstring | `test_a_division_s_teams_are_returned_by_full_name_ignoring_case` |
| A later change of seat never alters a round's lineup | `record_round_lineup_on`'s docstring | `test_a_later_change_of_seat_leaves_the_round_s_lineup_as_it_was` |
| A session entered keeps its drivers' places as judged, a new lineup taken since it was pasted or not | `restore_to_lineup_on`'s docstring | `test_a_session_saved_after_the_new_start_keeps_its_drivers_in_the_lineup` |
| A lineup is recorded again only where the round's moment differs from the one recorded, and then replaced, save the drivers kept | `lineup_owed_on`'s and `record_round_lineup_on`'s docstrings | `test_a_lineup_recorded_again_replaces_the_first`, `test_a_round_owed_no_new_lineup_keeps_the_one_it_started_with`, `test_a_postponed_round_keeps_the_drivers_of_a_session_a_restart_cleared` |
| A clearing of the Reserve team's role is judged again in its save, before anything is deleted | `team_reserve_role_change`'s `save` docstring | `test_clearing_the_reserve_role_is_judged_again` |
| An amendment is judged and saved as `as_saved` derives it | `as_saved`'s docstring | `test_the_changes_are_judged_as_they_are_saved`, `test_an_amendment_to_mystery_reaches_the_modules_with_its_track_cleared` |
| A re-arming takes the round's standing jobs down before it arms, so a job left under a stale round number does not fire beside the new one | `round_amend_change`'s `arm` docstring | `test_a_re_arming_takes_down_a_job_left_under_the_round_s_old_number` |
| An amendment's calendar is planned by its `close`, where the save was made, and after the arming: a calendar Discord refuses cannot stop the round's timed work being armed, and the calendar still follows the save where the arming is dropped | `round_amend_change`'s `close` docstring | `test_a_calendar_refused_after_an_amendment_stops_the_queue_with_the_round_already_armed`, `test_an_amendment_s_calendar_is_posted_though_its_round_s_results_came_in_before_the_arming`, `test_an_amendment_not_saved_lists_the_notices_of_the_call_it_posted` |
| `server_configs` holds one row; the claim's condition is in its statement, so two servers cannot both win; releasing the claim keeps the row | `league_store.claim`'s docstring; `config_service`'s module docstring for the one row | `test_a_single_row_table_refuses_a_second_row`, `test_only_one_server_claims_a_released_row`, `test_releasing_the_claim_keeps_what_is_the_league_s` |
| One live season, held by the schema rather than each reader | `idx_seasons_one_live`; `tests/core/test_one_live_season_per_server.py`'s docstring | `test_a_second_live_season_is_refused` |
| A placed driver's seat stops a division's delete | `delete_division_on` | `test_a_division_with_a_driver_placed_in_it_is_not_deleted` |
| A reassign judges every refusal on its save's connection before it writes, save that of a new account that has left the server, which asks Discord and so is the check's alone | `DriverService.reassign_judged_on`, `driver_changes`' docstring | `test_a_failed_driver_reassign_changes_nothing`, `test_a_refusal_found_inside_the_save_ends_the_reassign_and_the_lane_goes_on`, `test_a_driver_reassign_is_judged_again_as_it_starts` |
| `write_transition` is the one writer of a driver's state | `write_transition` | `test_every_reset_goes_through_the_transition_table` |
| The signup-off widening of the transition table is Not Signed Up to Assigned alone | `write_transition` | `test_not_signed_up_to_assigned_is_allowed_only_with_signup_off` |
| The driver has no ban states | `DriverState` | `test_the_driver_has_seven_states_and_no_ban_among_them` |
| A fingerprint that cannot be taken is empty, and differs from every fingerprint | `season_fingerprint_service.take_fingerprint` | `test_a_fingerprint_that_could_not_be_taken_differs_from_everything` |
| A review's expiry asked twice posts one notice | `season_review_changes.claim_take_down` | `test_a_review_expired_twice_at_once_posts_one_notice` |
| A season starts on the UTC date of the queue's clock | `season_setup_change`'s docstring | `test_the_start_date_is_the_utc_date` |
| The stores of league state in memory [ARC-MOD-030], and what clears each | `core/services/upkeep/in_memory_state.py` | `tests/core/test_in_memory_state.py`, for the stores its tests name |
| `/bot init` judges its two channels again as it claims the server, though the ask judged them | `bot_init_change`'s docstring | `test_bot_init_is_refused_as_it_claims_where_a_channel_can_no_longer_be_used` |
| A kept fake driver is hidden from a real league by construction, with no filter of its own: after a season the driver pass leaves it Not Signed Up with no live seat, so every season-scoped and state-scoped reader passes it by, no Discord-account-keyed reader can reach it (its id is no member's), and the commands that name it are test-mode commands, each refused while test mode is off, and any driver autocomplete among them offering none; `account` on the member `/driver reject`, `unassign`, `release` and `sack` could name it by a typed mention, and refuses a fake driver by a check of its own | `switch_test_mode_off_on`'s docstring | `test_every_fake_driver_is_kept_with_its_seat_and_history`, `test_a_refused_line_places_nobody`, `test_a_fake_driver_kept_by_a_completed_season_is_listed_and_started_with_test_mode_on_again`, `test_each_driver_field_offers_drivers_by_name` (the test-mode `/driver` and `/signup`), `test_the_user_field_offers_fake_drivers_by_name` (`/test-mode roster remove`), `test_a_command_that_settles_a_driver_refuses_what_names_none` (`account`) |
| The add's id is not plain highest-held plus one: it steps past an id that holds a signup, and takes the hook as a required parameter | `_next_synthetic_id_on`'s docstring | `test_each_driver_takes_the_next_synthetic_id_and_no_seat` |
| The test-mode `/driver` group is kept off the global tree, by clearing the cog's list in place as it loads, so that the two groups never clash there | `DriverTestCog.cog_load` | `test_both_groups_load_and_the_global_tree_carries_the_member_group` |
| Staging waits for the job in hand a bounded time and never cuts it off: past the bound nothing is restored and the bot carries on | `restore_staging`'s docstring, `STANDSTILL_LIMIT_SECONDS` | `test_a_lapsed_wait_resumes_and_stages_nothing` |
| The swap at the start takes both staged files or neither, checking both before either moves: one missing or unreadable, and both are discarded and the restore abandoned | `apply_staged_restore`'s docstring | `test_a_lone_staged_file_is_discarded_and_the_restore_abandoned`, `test_a_staged_file_that_is_corrupt_is_discarded_not_applied` |
| A factory reset's closing report is sent as a new direct message before the progress message is deleted, so that a failure between the two never leaves the owner with neither | `_close_progress`'s docstring | `test_bot_factory_reset_backs_up_then_wipes_then_reports_by_dm` |

---

## The season lifecycle

The stages, and which event moves a season from which to which, are the core specification's
[COR-SEA-016].

**Two columns, kept in step by the database.** `SeasonStatus` and `SeasonStage`
(`core/models/season.py`) are the two states; `STAGES_OF_STATUS` maps one to the other, and the
triggers hold every row to it (see "The database"). `ONGOING_STAGES` names the three ongoing
stages. `ALLOWED_STAGE_TRANSITIONS` is the table of permitted moves; the end of a season not yet
raced is not among them, since that season is deleted (the core specification's [COR-END-061] and
[COR-END-047]).

**Each move is written by one function, on the caller's connection, committing nothing**, so that
the move is saved with whatever caused it:

| Event | Function | Called by |
|---|---|---|
| A season set up | `SeasonService.begin_setup_on` | `core.season_setup` |
| Its configuration confirmed | `confirm_configuration_on` | `season.configuration.confirm` |
| A signup window opened or closed | `advance_on_window_open_on`, `advance_on_window_close_on` | the signup module's window changes |
| Placements approved | `transition_to_active_on` | `season.approve` |
| Placements confirmed mid-season | `confirm_placements_on` | `season.placements.confirm` |
| Every division done | `advance_to_pending_completion_on` | a division finishing, a window closing, `season.wind_down`, `season.complete`, a cancellation |
| Completed | `complete_season_on` | `season.complete`'s `end` |
| Cancelled | `cancel_season_on` | `season.cancel`'s `end` |
| Abandoned before it is raced | `SeasonService.delete_season` | `season.abort`'s `end` |

**Every writer holds the move to the permitted ones itself**, rather than trust its caller's checks.
The stage functions in `season_lifecycle_service` write through `_move_on`, which refuses a move the
table does not permit and conditions the write on the stage it read. `complete_season_on` and
`cancel_season_on` write only from the stages the table leads there from (`stages_leading_to`). All of
them write through `season_store.move_stage`, which takes the stages it may move from and says whether it
did. Each raises `InvalidStageTransition` rather than give a result a caller may ignore, so that the save it is
part of is undone whole. `transition_to_active_on` moves only a season in Placements, and the trigger
carries its stage. The triggers hold a stage to its status and judge no move: the table would
otherwise be kept twice, in SQL and in Python.
`season_lifecycle_service` decides which move an event calls for, so that a command, a timer and a
restart reaching the same event move the season alike (its docstring).

**The season's end is a chain of changes.** Whatever finishes the last division asks
`season.wind_down`, as the bot's, in its own save; the wind-down turns the season down to Pending
completion. `/season complete`, `/season cancel` and `/season abort` are each one change whose
driver pass and final mark (and, but for a season not yet raced, the history) are saved last, in one
`end` save (their docstrings). A cancel of a season not yet raced is the abort's change, asked with
the command it came from: the payload's `command` picks the stages it judges and the words it uses.

**The status is core's layout over each module's progress.** What a league reads is the core
specification's [COR-ONG-004]. A module hands back, for each round, a `RoundProgress` through
`round_progress_read`: its own heading, its own word for where the round stands and its steps, each
keyed by the kind of job it goes by. Core writes every step's and session's mark, each
module's heading and word carrying its own emoji, and names no kind of timer. Core judges a step
with no timer from the `(round, kind)` pairs the scheduler holds; a module marks only what the
scheduler cannot know, a step asked of the change queue and not yet run (in hand), which counts as
holding its timer. Two judgements core makes by a lead's mark from `round_leads_read`, and never by
a kind: a step left to the advance (`left_to_advance`, with the module switches), and a step whose
lead sets no timer (`without_timer`), which reads as due at its moment and never as having none. In a
cancelled division core reads every step not done as passed over, whatever the module handed back: the
cancellation removed those timers on purpose, so the step is no loss, and a remedy that re-armed it
would undo part of the cancellation (`_module_line`'s docstring). The text is built as blocks apart by
blank lines and split by `chunk_message(records=True)`, so that no round is parted from its steps. The
cog reads the flag and the rounds through the service [ARC-LAY-023].

---

## The driver profile and its accounts

What a driver is, their states and their accounts, are the core specification's ([COR-DRV-001],
[COR-DRV-012], [COR-ACC-001]).

**One writer of a driver's state.** `ALLOWED_TRANSITIONS`
(`core/services/drivers/driver_service.py`) is the table, and `write_transition` is the one function
that judges a move and writes it, through `driver_store.set_state`, which nothing else calls: it
raises `InvalidDriverTransition` for a move the table does not allow, having written nothing, and
commits nothing. Every caller changing a state inside a larger write calls it rather than the store
(its docstring). `DriverService.transition_on` creates a profile where none exists and the table
allows the move from Not Signed Up; no transition deletes one. `write_transition` takes one keyword,
`signup_off`, which widens one move and no other: Not Signed Up to Assigned. Nothing else of the
table bends for a switch.

**A league without signups places a driver from Not Signed Up.** What such a league sees is the core
specification's ("The states of a driver", "Placement into a division and team", "The league's
roles", "Test mode"); this is the mechanism. The widening above is the one move the flag allows. The
profile of a member holding none is made in the save that places them, by
`profile_for_placement_on`, the one place a profile is made for a placement: it resolves the account
through every account a driver has held and inserts only where none names a driver, so a past
account never gains a profile beside its driver's. Assign, assign-bulk, unassign, reject and
reassign read signup's switch as [ARC-MOD-010] has it, on a connection of the check's or the save's,
and the command's own read at the ask is judged again by the check. The switch is fixed for the
season once its configuration is confirmed, so a read in the check and another in the save agree.
`PlacementService` and `write_transition` take the answer as `signup_off` from the change, and the
unassign takes the same flag. `PlacementService.reject_placements_on` removes every unconfirmed
placement in the save, so seats free with the state and the audit entry in one write. Confirmation
plans the driver role onto each driver's grant job (`driver_role_due_on`, read on the save's
connection, carried in the job's payload and its role read as the job runs so one put right
meanwhile is the one given); `driver_role_ids_on` counts it only for a confirmed placement, and
`grant_to_every_driver` narrows a replaced driver role to confirmed drivers by the same test.

**The accounts are a table the database keeps.** `driver_profiles.discord_user_id` names the current
account; `driver_accounts` lists every account the driver has held, written by two triggers on
`driver_profiles`, and goes with the profile by cascade
(`test_creating_a_profile_lists_its_account`,
`test_deleting_a_profile_frees_every_account_it_held`). The account helpers a stored record is
matched to its driver through [ARC-DAT-026] are chiefly `current_account_of`, for an account
arriving from Discord, `accounts_of`, to find stored records, and `current_account_map`, to count or
draw them; their comment in `driver_service` gives the rules.

**The driver's one nationality is stored on the profile: the approved signup's answer, or, while the
signup module is off, the one a league manager set.** What a league sees of it is the core
specification's [COR-DRV-006]. `driver_profiles.nationality` holds the one the graphics draw, and
every reader reaches it through `read_driver_records`, so no graphic names a season to find it.
Where an approval wrote it, it copies the signup's answer and cannot be recomputed (a later signup
that asked none leaves it), so [ARC-DAT-018] binds the approval's writer; where a league manager set
it, it copies nothing and is the only record. `set_nationality_on` sets it, or clears it where
handed None, committing nothing and handing back the value it replaced for the audit. Every writer
of it goes through that function, of which there are three: signup's `mark_approved_on`, which the
review's Approve and the bulk sign-up's subscriber reach, the two ways a signup is approved
(`test_an_approved_signup_s_nationality_becomes_the_driver_s`,
`test_a_pasted_list_signs_up_and_approves_every_driver_in_one_save`), and
`driver_nationality_change` (`/driver nationality`), which sets or clears it by a manager's hand;
and `DriverService._merge`, which gives the kept driver the absorbed one's where they hold none
(`test_a_merge_keeps_the_kept_driver_s_nationality_else_the_other_s`).

**A nationality and its country are one row of one table** (`core/utils/nationality_data.py`), which
is core's because core owns the driver and reads what is typed for them. What a typed name is stored
as, and the country whose flag the image module draws, are both built from it, so that a nationality
without a country cannot be written. *Rejected:* the country in the image module, beside the flags:
two lists of one vocabulary, kept in step by a test alone.

`driver_nationality_change` judges its refusals in `_judge_on` at the ask, as the change starts and
in the save, each on the connection it holds, in the order signup on, the nationality switch off, no
profile; its check then asks, once that connection is closed, whether the driver has left the server
(`left_refusal`), which the save cannot [ARC-DAT-006]. `_judge_on` reads signup's switch through
`ModuleService.is_enabled_on`, the nationality switch through
`ImageDrawing.nationality_accepted_on`, both handed in by the builder, and the profile by a read of
its own. It never calls `profile_refusal`, which opens a connection of its own, and shares only its
words (`NO_PROFILE_REFUSAL`). A value that the wizard would not read is refused at the command
(`driver_commands.nationality`), before anything is asked of the queue, so the change carries only a
canonical adjective or None. A value already held writes neither the entry nor the profile. The
nationality goes with the profile wherever `delete_driver_profiles` deletes it (the driver pass, the
roster's removal), and a merge leaves a single nationality.

**A reassign is one save.** `driver_reassign_change` judges in its check and again on the save's
connection (`DriverService.reassign_judged_on`), then writes. Whether the new account has left the
server is judged in the check alone, last and with no connection open, since it asks Discord and
nothing but its own connection may be awaited in a save [ARC-DAT-006]. Where the new account is another
driver's current one, the two profiles merge (`DriverService._merge`), the modules re-pointing their
rows through `profiles_merged` first. Core's own rows move before the absorbed profile is deleted, a
round's lineup among them, which the delete would otherwise cascade away: through `driver_store` and
`seat_store`, in the order `_merge` sets. Role moves, the modules'
jobs (`driver_account_changed`) and the portrait's discard follow the save as jobs of their own.

**Whether the league runs with reserves is one rule, read in one place** (core specification
[COR-TEA-050]). `TeamRoleService.runs_reserves_on` answers it from the Reserve team's
role mapping, with `runs_reserves` for a caller holding no connection; no column or setting holds
it. A placement is refused in `PlacementService._find_free_seat`, which every way of taking a seat
goes through, an auto-reserve's move included. The placing commands hand the answer to the team
suggestions as `include_reserve`, so the suggestion helper stays free of services. Attendance and
image ask the same reader, attendance refusing a confirmation through `confirmation_refused`.
*Rejected:* each caller reading the mapping itself, which lets the rule drift.

When the role may be cleared is one judgement (`team_changes._judge_clearing_on`), made by the
change's check and again by its save, on the save's own connection and before anything is
deleted, since a season confirmed or a driver seated while the change waited must still refuse it.
The stage half of it, `reserve_role_fixed`, also decides whether the form requires the field. A
clearing therefore moves nobody's roles. Pinned by
`test_clearing_the_reserve_role_is_judged_again` and
`test_the_reserve_role_cannot_be_cleared_in_an_ongoing_stage`.

**A pasted list of placements is one change, judged in order.** `/driver assign-bulk` opens a form
(`AssignBulkModal`) and asks `core.driver_assign_bulk` once for the whole list, which seats every
driver or none (the core specification's [COR-PLC-016]). The list is judged
in three passes, each naming every fault of its kind: the text at the form (`parse_placement_paste`,
a line that is not `<@id>, division, team`); the names by the command (the driver, the division, the
team, the profile); and the seats, the drivers' states, test mode and the capacity by the change.
Between the first and the second, before any line is looked up, the command refuses the whole list
once where the stage places no drivers or the season is archived; the change judges the stage, and
the profile, again. Each group hands `AssignBulkModal` a `Resolver` for the mention on a line: the
member group's checks that the account is in the server and swaps a past account for the current
one, as a single `/driver assign` does; the test-mode group's goes through `driver_of_account`. The core
specification gives the rule [COR-PLC-017, COR-ACC-005].

A line is judged by `judge_assign_on`, which reads the database, and the database does not yet hold
what the lines above it take. `PlacementService.judge_assign_paste_on` therefore walks the list with
a running tally, keyed on each line's current account: a driver placed earlier in the paste into the
same division is refused as one already in it, and a race team's free seats (`_free_seats_on`) count
down, the lines past its last free seat refused in `_find_free_seat`'s words; the Reserve team never
runs out. The capacity guards count the same way: `SeatsAhead` (drivers, reserves, classified) is
added to the count inside each guard of `TemplateCapacityService`, so `_ask_drawing` stays the one
catch around the image module's reads. `PlacementService.guard_assign_paste` asks capacity, per
division, only of the last line of each kind with every line before it ahead; only where that
overflows does it walk the lines one by one through `TemplateCapacityService.guard_image_capacity`,
each with its own `SeatsAhead`, so the same lines are refused as a walk of every line would refuse,
and the templates are read far less. The test-mode guard (`guard_assign_paste_test_mode`) runs
before the seats are judged, so that a refused real driver takes no seat from the lines after it;
the capacity guard runs after, on the lines judged sound. Neither can run in a save [ARC-DAT-006],
so both run in the check alone: the capacity guard reads templates off the loop, and the test-mode
guard opens a connection of its own. A line whose driver has left the server is judged in the check
alone too, since it asks Discord, and before the seats, as a line refused for test mode is, so that
it takes no seat from a later one; one who leaves after it is seated and named in the reply. The
save judges every line again on its own connection and then writes (`assign_on`,
`profile_for_placement_on`), one `DRIVER_ASSIGN` audit entry per driver, as an audit entry carries
one division. The confirmed lines' seats are handed to `seats_committed` once, after the last is
written, and the entries the modules hand back follow the `DRIVER_ASSIGN` ones. *Rejected:* judging
the list by writing it inside a SAVEPOINT and rolling back on a fault: a check is a read
(`CheckContext`), and a save waits on nothing but its own connection [ARC-DAT-006], so a trial write
inside the save could not ask the templates for the capacity refusals.

Whether a line's driver holds a confirmed seat is read in the third pass (`_judged`) with the stage,
and marks the line `confirmed`: the line is then judged and saved as `/driver assign` judges and
saves a further seat, `uncommitted_only` off (the core specification's [COR-PLC-013, COR-PLC-019]
gives the rules for which lines are refused and what follows a confirmed one). A confirmed line's
grant and division are gathered while the save
writes and handed back by the save as the jobs that follow it (`then`), in a fixed order: the grants
of an account's lines joined without repeats, then the divisions in the order first touched, run by
the steps `steps_after_save` defines, as `_change` registers a move's.

**A driver's history outlives the profile.** `driver_history_entries` names the driver by account
and lets go of the profile on delete. `delete_driver_profiles` (`season_lifecycle_service`) is the
one delete of profiles but a merge: it calls `profiles_deleted`, vacates seats, deletes placements,
deletes the history unless asked to keep it, and deletes the profiles. `keep_history` says which;
the core specification's [COR-END-038] says when the history goes, and
`delete_test_drivers_on`'s docstring that the roster's removal keeps it.

---

## Test mode

What test mode is, and what it allows, are the core specification's [COR-TST-001].

**The switch is a change of its own**, `core.test_mode_toggle`, carrying the state it sets rather
than a flip. Turning it on is one save: the flag, the modules' part through `test_mode_turned_on`,
and the audit entries, its own first and then those the modules' part hands back in a `TestModePart`
(the names it seeded and the audit entries of its writes, declared by core as `AmendmentPart` is).
Turning it off is one save too (`switch_test_mode_off_on`), clearing the flag and nothing else,
followed by the jobs the modules hand back through `test_mode_flushed` to clear what test mode
posted, and the deletion of the saved backup. A season's end switches it off in its own `end` save.
After the save of the toggle and of a season's end the swap of the `/driver` and `/signup` commands
is the first job (`swap_test_mode_commands_step`). Whether a real driver stands in the way is
counted by `count_live_real_drivers`. Test mode holds no nationality switch of its own: the image
module's switch governs a test season as it does a live one.

**The purge clears what the parts do not hold, and asks each part what it holds.** `/test-mode
purge` (`core.test_mode_purge`, `test_mode_purge_change`) carries out the core specification's
"Clearing the bot's posts", which holds its rules. Each table is its owner's alone [ARC-DAT-009], so
core asks every part for the ids of the messages it holds through `held_messages_read`: core's own
(the hub panel, the lineups, the calendars, the review prompts and the reports under them, and the
stop notices still standing, read through `queue_records.notice_message_ids_on`), the framework's
every message of every post the shared part holds a record of (`poster.held_messages`, weather's
forecasts and notices among them), and each module's from its own service, whatever its switch, in
any season. A guard test ties every column whose name
records a message id, and one named by hand, to one of those readers, so such a column added later
fails the suite until a reader holds it. The spec's button rule is applied in `purgeable` itself,
since no part's reader holds the ids of a signup wizard's questions: a driver's signup-channel
buttons are found by reading the channel back [ARC-CHG-021], so this rule is all that protects those
messages. The cut-off is taken from the queue's clock at the confirm press and handed in. The
messages are chosen in `choose`, at the change's turn, which plans one `delete_message` job for each
message chosen, so a refusal by Discord stops the lane at that message as for any post. The channels
of a sweep are asked of core's registry (`core_channels_on`) and of `setting_channels_read`, never
named by a module's column. Each channel is read back through Discord to its beginning, since the
bot keeps no list of its own posts, and a bound would leave every post older than it standing for
good. *Rejected:* one register of every post the bot makes, a second place to forget a post and
blind to every one made before it; a bounded count or look-back, which goes against the full
auditing the bot keeps; an off-queue sweep as the factory reset's is, since the specification makes
a confirmed clearing a change on the queue; and deleting the chosen messages together through
`bulk_delete`, since the specification asks for one job for each message deleted and counts only the
messages deleted, which one request, unable to tell a message it deleted from one already gone, can
do neither of.

**Five more test-mode commands are each a change of their own, in one shape:** the four roster
commands of `test_roster_changes` (`core.test_roster_add`, `core.test_roster_add_bulk`,
`core.test_roster_remove`, `core.test_roster_clear`) and `/test-mode roster sign-up-bulk`
(`core.test_roster_sign_up_bulk`, `test_roster_sign_up_change`). Each carries what the command was
given, is judged without a write at the ask and again as it starts, and is one save of its rows and
their audit entries, the roster's writers taking the connection of the save and committing nothing.
What the reply of a discarded save needs is read into the payload at the ask (`fill`), and a fault
in a save stops the lane. What each kind judges and writes is its docstring's. A roster the file
shows wrong on its own is refused by the form before the ask. A roster command is judged in no stage
of the season, only on test mode being on and a season standing: a fake driver is created unsigned,
and the signup and `/driver assign` or `/driver assign-bulk` after it, or those alone with the
signup module off, carry every rule of the stage (`sign-up-bulk`, which makes the signup, being the
exception, below). Removal asks whether the driver has signed up through core's reader of which
accounts hold any signup record (`signed_up_read`), which signup answers, whether it has raced
through core's reader of the divisions a driver raced in (`divisions_raced_read`) and the
former-driver flag, and whether it holds a committed seat, never the signup or results tables, so
core reads no table another module owns. The listing, the removal and the clear judge seats and
placements in the live season only (core specification [COR-TST-068] and [COR-TST-069]).
The order of the refusals, and the clear's sentences, one for the drivers who have signed up and
one for each reason a driver is kept, are the core specification's [COR-TST-066, COR-TST-067].

**The id rule is carried by the allocator and the import check.** A signup is kept by account and is
never deleted with its driver, only when its season is deleted, an abort or a cancel before it is
raced included. No path in the bot deletes a fake driver who holds one: the roster's remove and
clear refuse such a driver, and no way out of test mode deletes a fake driver. A database the bot
did not write under those refusals may still carry a signup under an id no driver holds, though, and
a new fake driver given that id would show it. The allocator therefore steps from the highest id
held to the next that no signup holds, asking `signed_up_read`, and the import refuses a row whose
id holds one where no driver holds that id (core specification [COR-TST-044, COR-TST-059]). A row
whose id a fake driver holds is not an id to give out but a driver to find, and `judge_bulk_on` is
where it is found: the core specification [COR-TST-058, COR-TST-059] says which held lines are
taken and which refused. Where the refusal must read signed up or placed, the driver's state
decides, and for a driver past its signup the signup switch, asked of `ModuleService` on the judging
connection, never of signup's tables. `signed_up_read` is a required parameter of the writer, the
judgement and the import check, not a default, since a caller that left it out would hand a used id
out without a sound. *Rejected:* deleting the signups with the driver, since the core specification
keeps a deleted driver's signups with the season.

**`/test-mode roster sign-up-bulk` creates in core and signs up in signup.** The one roster command
judged on the season's state: it is refused unless signups are open (core specification
[COR-TST-063]). Core creates the drivers as `add-bulk` does (`seat_bulk_on`, which creates only
those the server does not hold; a held one is signed up where it stands by signup's hook), but what
a signup is and what moves a driver through it are signup's, so the change reaches signup only
through two hooks core declares and hands the connection it holds, the check's at the ask and as the
change starts and the save's in the save: `fake_signups_ready_read`, whose subscriber hands its
faults back as values for core to gather into one refusal with the roster's own, with no `Refused`
caught round the hook, and `fake_signups_approved`, called in the save alone, whose subscriber
writes the signup, makes the nationality the list gave the driver's through `mark_approved_on` (a
blank leaves a held one) and moves each driver through Pending Signup Completion and Pending Admin
Approval to Unassigned by `transition_on`, handing back the audit records for the save's result.
With no subscriber to the first, core refuses; with none to the second, the save raises and rolls
back. Every refusal is judged at the ask, as the change starts and in the save before the first
write; after the first write a fault in a subscriber raises and rolls the save back, the lane
stopping. The command is core's and sits in core's `roster` group, the exception [ARC-LAY-025]
states. It posts nothing but its log line, and the queue's clock is passed in. A nationality given
while the image drawing answers the nationality switch off is refused by line, among the roster's
own faults: the builder hands the change the drawing, and it asks `nationality_accepted_on` on the
connection it holds, at the ask, as the change starts and in the save.

**Fake drivers are seeded, not moved through the state machine.** `test_roster_service` inserts a
fake driver at Not Signed Up with no seat, flagged as a test driver, with a synthetic id above any
real Discord id; the signup, or with the signup module off `/driver assign` or `/driver assign-bulk`
alone, then moves it through the state machine, and its docstring says why the insert bypasses
`write_transition`. The insert is `driver_store.insert_test_driver`, followed by the history an
earlier driver of the same identifier left (`reattach_history`). Only the roster's remove and clear
delete one, through `delete_driver_profiles`, keeping its history; no way out of test mode does, so
a fake driver outlives the test season that made it, at Not Signed Up with no live seat. A kept fake
driver is hidden from a real league by construction: the readers of a season and of a state pass it
by, it holds no seat in the live season and sits at Not Signed Up; a reader keyed by a Discord
account cannot reach it, no member holding its id; and the commands that name one are test-mode
commands (the roster's, the test-mode `/signup` and `/driver`, and `/attendance test rsvp`), each
refused while test mode is off, and any driver autocomplete among them offering none. The member
`/driver reject`, `unassign`, `release` and `sack`, whose `account` takes a typed mention, refuse a
fake driver by a check of their own (`real_driver_named`) [COR-TST-014].
`switch_test_mode_off_on`'s docstring holds the whole reasoning, the toggle's
case included. *Rejected:* a separate `is_test_driver` filter on every reader of drivers, for a
filter is a second place to forget, and a reader that lacked it would show a fake driver in a real
league's list, where construction leaves nothing to forget. A fake driver always has its row, so the
test-mode guard of `PlacementService` reads a missing profile as a real member and refuses it (core
specification [COR-TST-016]).

**Advancing reads one moment and asks the modules.** `advance_next_step` reads the next step and
the steps passed over at one `now`, for the reason its docstring gives. Each module hands back its
pending steps through `pending_steps_read`, and core orders them by `STEP_ORDER`. The step for each
kind of a round's job is signed up on `AdvanceSteps`; `run_advance_step` takes the round's job of
that kind down before it runs the step, so a step that raises leaves no job to ask it again. It
hands the step the command's reply, lent (`framework.md`, "How a change is carried out"), which
a step whose change draws a picture passes to that change, so that a forecast or a check-in call
posted adds its picture's notices to the reply, which stays the command's own. The
status reads its rounds through the same reader, `read_active_rounds`, cancelled divisions
included, and asks the modules nothing of a round called off (see "The season lifecycle"). The
advance reads a round called off too, its division not cancelled: its clean-ups as for any ended
round, and beside them the steps whose kind is one of `kept_kinds`, and those a module marks as owed
though it keeps no timer for them (`PendingStep.owed_when_called_off`, weather's note), so that
advance offers a notice still owed; the modules' own steps judge whether the notice is given. A round
ended not held is not read so: its timers are those of any round raced.

**A saved state is a copy of the whole database, restored at start-up.** `backup_service` copies
through SQLite's backup API, and a restore is staged, then swapped in by `main()` before any service
is built, for the reasons its module docstring gives; a restore brings back an empty queue and no
open confirmation, and carries the job numbering on. The backups are a testing convenience, not
disaster recovery (the same docstring).

**Staging stands the bot still, in one function.** The swap at the restart replaces whatever the
bot did since the staging, and the copy of the live state is taken at the staging, so the bot must
do nothing between the two (the core specification [COR-SAV-017]);
stopping it only at the restart would lose the work first and miss it in the copy.
`restore_staging.stage_standing_still` holds the whole order (check the backup, stand still, copy
and stage, undo on failure), so the cog words its replies from one outcome and the order is tested
without Discord. The alternatives rejected: refusing from the cog alone, which knows nothing of
events, bookkeeping and timed work; and cancelling the job in hand, which would leave a change half
done, so the wait is bounded and a restore past the bound is given up, the bot carrying on. The bot
stands still under the reason of a restore being prepared, while staging waits for the job in hand
(a minute at most) and copies, the bot perhaps carrying on, and restates it as a restore waiting
once the restore is staged or a staged file that cannot be removed keeps the bot still, since no
one is then to expect the bot back before a restart. Staging that fails leaves the bot to carry on,
except where a staged file cannot be removed: the next start swaps in or discards what is left,
whatever the bot did meanwhile, so the bot stays still until then. The standstill itself is the
framework's (`framework.md`, "The standstill"), the part core owns being when to ask for it and
when to lift it.

**The swap takes both files or neither** (the core specification [COR-SAV-010, COR-SAV-013]).
`apply_staged_restore` checks both staged files before replacing either: one missing or unreadable,
and both are discarded and the restore abandoned, since a league database beside the live job store,
or the reverse, is a state nobody saved. The abandonment is returned to `main()`, which hands it to
the start-up as a line for the log channel (`architecture.md`, "Start-up", step 2). A stop in the
instant between the two renames leaves the restore half-applied, which the docstring accepts and a
second restore puts right. The log lines kept for retry are carried from the live file into the
staged one before the swap (`retry_service.carry_pending_lines_sync`), replacing the staged file's
own rather than adding to them, since the saved state's lines may have been delivered since.
