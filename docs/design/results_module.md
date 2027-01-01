# Results and standings — why the code is shaped as it is

This file says how the results and standings module's code is laid out and why: its tables, its
services and its command group, its changes on the queue, its timed work and start-up, what it
posts, how it meets core and the other modules, how it fails, and the constraints a later reader
might tune away. Every path is under `src/leaguebot/` unless it says otherwise.

It cites rules rather than restating them. What binds every module is `architecture.md`'s, cited by
the number of its rule, or by a section's heading where the whole section is meant; core's side of a
seam is `core.md`'s; what a league sees is the results specification's
(`docs/specs/results_module_specification.md`), cited by its rules' IDs. A constraint on one
function lives in that function's docstring, pinned by its test, and is named here only where the
shape depends on it. Where this file and the code disagree about what the code does, the code wins,
and the file is corrected at close-out.

---

## The database

Answers to `architecture.md`, "The database".

### Results' tables

Results owns twenty-nine tables (`TABLE_OWNER` in `tools/lint/tables.py`), all declared in
`framework/db/migrations/001_baseline.sql`. Every one of them is written on a connection the change
queue or a core hook hands in: nothing in `results/` commits.

**The submission and amendment conversations**

| Table | One row is | Held to it by |
|---|---|---|
| `round_submission_channels` | a round's results submission and its review: the channel, the flags of where it stands (`closed`, `in_penalty_review`, `results_posted`, `resubmitting`), who started a resubmission, the ids of the review's prompt, the appeals prompt, the approval question, the resubmission's announcement and the message saying that the round waits (`waiting_message_id`), and the numbers of the rounds that message names (`waiting_for`) | `UNIQUE (round_id)` |
| `round_amend_channels` | one amendment of a round's results: the channel, the sessions re-entered, the round as it stands before stage one, the deadline, `closed_at`, the announcements its report stage supersedes, who opened it, when its report stage is approved and by whom, when its latest prompt appeared | `UNIQUE (round_id)` |
| `resubmission_drafts` | one session's paste in a resubmission, held until the swap | keyed by round and session |
| `amend_drafts` | one session's paste in an amendment | keyed by amendment and session; goes with its amendment by cascade |
| `review_lock_warnings` | one "channel locked" warning waiting to be taken down | keyed by the warning's message id |
| `config_choices` | one points-configuration picker standing in a first submission or a resubmission, waiting for its session to be entered or its resubmission to end | keyed by the picker's message id; `round_id` references `rounds` with no cascade, results deleting the rows itself |

**Session results and the driver rows**

| Table | One row is | Held to it by |
|---|---|---|
| `session_results` | one session of a round as submitted: its status, the points configuration it is scored by, who submitted it, and the fastest-lap override | `UNIQUE (round_id, session_type)` |
| `session_results_posts` | where a session's results table, or its "cancelled" line, stands: the anchor, the chunk list and the channel | `PRIMARY KEY (round_id, session_type)`; no key to `session_results`, so that it outlives the session's row |
| `qualifying_session_results` | one driver's row in a qualifying session, naming the division's team, never its role | goes with its session by cascade |
| `race_session_results` | one driver's row in a race session, with the game's, the review's and the appeals' time penalties kept apart | goes with its session by cascade |

**Verdict records and banners**

| Table | One row is | Held to it by |
|---|---|---|
| `penalty_records` | one verdict of a penalty review on one driver's row, with the channel and messages announcing it | — |
| `appeal_records` | one correction of an appeals review, likewise, with its status | — |
| `verdict_banner_messages` | one banner heading a round's verdicts, and whether an attendance sanction card stands beneath it (`heads_sanctions`) | — |

Neither verdict table names the driver or the session: both are read off the driver row the verdict
points at, through the one join `verdict_records` holds (its module docstring says why there is
one). `verdict_store` deletes them by the same scope, and holds the names of the two tables and of
their links, which `verdict_records` takes from there.

**Standings snapshots and the round's standings posting**

| Table | One row is | Held to it by |
|---|---|---|
| `driver_standings_snapshots` | one driver's place in a division's championship as at one round | `UNIQUE (round_id, division_id, driver_user_id)` |
| `team_standings_snapshots` | one team's, likewise | `UNIQUE (round_id, division_id, team_instance_id)` |
| `round_standings_posts` | the standings a round posted: each championship's anchor and chunk list | keyed by the round |
| `classification_posts` | a division's opening or final classification as posted, each championship's anchor and chunk list | `PRIMARY KEY (division_id, occasion)`; `CHECK` on the occasion, `ClassificationOccasion`, tied to it by `test_a_classification_post_s_occasions_match_the_enum` |

Each posting keeps the channel it was posted in beside its ids
(`session_results_posts.results_message_channel_id`, and `standings_message_channel_id` and
`constructor_standings_message_channel_id` on both standings posting tables) [ARC-PST-007]: a
replacement or a switch-off takes the old message down from where it stands
(`standing_posts.posted_in`), and a post that recorded no channel falls back to the present one.

A session's posting is a row of its own, keyed by the round and the session type, and not columns on
its `session_results` row: a resubmission deletes those rows and writes them again, and the record
of what stands in the channel outlives them [ARC-PST-008]. `results_post_store.record_session_post`
writes it, a new posting replacing it in place, and the posting of the new session of the same type
takes down what the row names once its own post stands. Where a resubmission leaves every session
cancelled, its swap removes the rows of the sessions not entered again and hands their messages on
to be taken down (`withdraw_unentered_session_posts_on`). *Rejected:* keeping the ids on the
`session_results` row and copying them across at the swap, where a column added to a posting and
missed in the copy would leave the earlier table standing beside the new one, with nothing able to
take it down.

A round's standings posting is a row of its own, keyed by the round, and not a column on the
snapshot of whoever leads it: a posting's ids sit on a row whose identity is the posting
[ARC-PST-008], and a recomputation reorders and drops snapshot rows. `set_standings_message_id_on`
records it, through `results_post_store`, and `_drop_superseded_driver_rows` leaves it alone (their
docstrings). A division's opening and final classifications have no round to key them by, so their
ids sit in `classification_posts`, keyed by the division and the occasion, written in the record
that marks their posting done. Where the league keeps only the latest round's standings, the post
that takes an earlier round's standings or the opening classification down clears their ids in the
record that marks its own posting done (`_record_standings_post`; below, "Posting and reposting a
batch"), so that nothing later reaches for a message already gone. A cancellation's repost of the
opening classification likewise clears a championship it no longer posts on its own
(`standings_redraw`'s docstring).

**Called-off notes**

| Table | One row is | Held to it by |
|---|---|---|
| `called_off_notes` | a note results posted of a round or a division called off, in the results or the standings channel (`channel_kind`, held in `NoteChannel`), so that the switch-off can take it down | `uq_called_off_notes_target`, one note for each thing called off and each kind of channel |

A season's note has no row: the switch-off reads the live season alone (`cancellation_notice`'s
module docstring).

**Points configurations, the season's points and the modification store**

| Table | One row is | Held to it by |
|---|---|---|
| `points_config_store` | a named points configuration the league holds | `config_name UNIQUE` |
| `points_config_entries` | the points one position of one session type earns in it | `UNIQUE (config_id, session_type, position)`; goes with its configuration by cascade |
| `points_config_fl` | one session type's fastest-lap bonus and position limit in it | `UNIQUE (config_id, session_type)`; goes with its configuration by cascade |
| `season_points_links` | a configuration attached to a season, by name | `UNIQUE (season_id, config_name)`; no key to the store |
| `season_points_entries`, `season_points_fl` | the season's own copy of an attached configuration's points, taken at its approval | unique over season, name and session (and position) |
| `season_amendment_state` | whether a season's points amendment mode is on, and whether its working copy differs | keyed by the season |
| `season_modification_entries`, `season_modification_fl` | the staged working copy of the season's points | as the season's own copy |

**A link to a configuration is a bare name**, and removing a configuration takes only the links of
a season in setup with it, for the reasons `points_config_service.remove_config_on`'s docstring
gives (`test_remove_config_leaves_an_approved_seasons_link_alone`). `/results config remove`'s
setting (`points_settings._config_remove`) refuses the removal while the running season holds the
name ([RES-PTS-016];
`points_config_service.running_season_holding`), so only a finished season's link outlives the
store row. **The season scores from its own copy**, taken by `snapshot_configs_to_season_on` inside
the approval's save; only the approval of a points amendment replaces it
(`season_points_service.install_staged_points_on`).

**Results' settings**

| Table | One row is | Held to it by |
|---|---|---|
| `division_results_config` | one division's results, standings and verdicts channels, and whether its standings show reserves | keyed by the division |
| `results_module_config` | results' switch and the league's standings setting (`standings_kept`, one value for the league, read as every round where none was chosen) | `CHECK (id = 1)`; `CHECK` on `standings_kept`, `StandingsKept`, tied to it by `test_the_standings_kept_choices_match_the_enum` |

`results_settings_store` writes each of them by an upsert naming its one column, never a replacement
of the row: a division's channels stand beside one another, and the switch stands beside the
standings setting, which a league finds as it stood when it turns results off and on again
(`test_turning_results_off_and_on_keeps_the_standings_kept_setting`).

### Who writes each table

The store that holds every write to each table [ARC-DAT-027]; the linter reads this table and holds
the code to it.

| Table | Written by | What it writes |
|---|---|---|
| `round_submission_channels` | `submission_store` | a submission opened, closed, forgotten and moved to another channel; its review opened and its results marked as posted; the messages of the review's and the appeals' prompts, of the approval question and of a resubmission's announcement; the message saying that the round waits, with the rounds it names, recorded, forgotten, and cleared by a move to another channel and by a pack; a resubmission begun and ended; a deleted round's row or an erased season's; and, by a pack, the messages of the review's prompt and of the resubmission's announcement cleared |
| `round_amend_channels` | `round_amendment_store` | an amendment opened with its channel, and when its latest prompt appeared; the round as it stood before, the deadline, and the claim on one being put back; the announcements superseded; its reports approved, and by whom; closed; and deleted with its channel, its round or its season |
| `resubmission_drafts` | `submission_store` | a session of a resubmission held, and a round's drafts dropped as one begins or ends, or as the round goes |
| `amend_drafts` | `round_amendment_store` | a session's paste held, and an amendment's drafts deleted as it ends unfinished |
| `review_lock_warnings` | `submission_store` | a warning recorded as it is posted in a locked channel, and dropped as it is taken down |
| `config_choices` | `submission_store` | a picker recorded as it is posted and dropped as it is taken down or pressed; a round's dropped as its submission is opened, closed, forgotten or moved to another channel, or as the round or its season's results go; and every one by a pack |
| `session_results` | `session_result_store` | a session as entered, its entry as amended or put back, and a round's sessions deleted as they are replaced, cleared or gone |
| `session_results_posts` | `results_post_store` | where a session's table stands; the channel of one that recorded none, noted before a moved channel's posts are carried; the postings of sessions not entered again forgotten; and a deleted round's or an erased season's |
| `qualifying_session_results`, `race_session_results` | `session_result_store` | the drivers' rows of a session, deleted to be written again and put back as they were; the points each earns; a review's disqualifications, times and places; a deleted driver's let go of and a merged driver's handed to the one kept |
| `penalty_records`, `appeal_records` | `verdict_store` | a penalty as its review is approved, and an appeal's correction; where each was announced; let go of a row about to be written again and pointed at the new one; put back as an amendment is undone; and deleted: a session's, a round's, or those of a deleted round or an erased season |
| `verdict_banner_messages` | `verdict_store` | a banner recorded, marked as heading a sanction and forgotten, and a deleted round's |
| `driver_standings_snapshots` | `standings_store` | a round's standings, the places of an account its driver has left dropped, a round's deleted as they are withdrawn, the round goes or its season is erased, a deleted driver's let go of and a merged driver's handed to the one kept |
| `team_standings_snapshots` | `standings_store` | a round's standings, and a round's deleted as they are withdrawn, the round goes or its season is erased |
| `round_standings_posts` | `results_post_store` | where each championship's standings after a round stand; the channel of one that recorded none, noted before a moved channel's posts are carried; and a round's deleted as its standings are withdrawn, the round goes or its season is erased |
| `classification_posts` | `results_post_store` | where a division's opening or final classification stands, and a deleted division's or an erased season's |
| `called_off_notes` | `results_post_store` | a note recorded in place of an earlier one, and a deleted round's, a deleted division's or an erased season's |
| `points_config_store` | `league_points_store` | a configuration added and removed |
| `points_config_entries`, `points_config_fl` | `league_points_store` | what each position pays, and a race session's fastest-lap bonus with its limit |
| `season_points_links` | `season_points_store` | a configuration attached to a season and detached, one season's or, as the configuration is removed, several's; and a deleted season's links |
| `season_points_entries`, `season_points_fl` | `season_points_store` | a season's own copy, taken as it is first confirmed, replaced by an approved amendment's working copy, and a deleted season's |
| `season_amendment_state` | `points_amendment_store` | amendment mode switched on, and ended as it is switched off or approved; whether anything is staged; and a deleted season's row |
| `season_modification_entries`, `season_modification_fl` | `points_amendment_store` | the working copy filled from the season's points, staged, put back and emptied, and a deleted season's |
| `division_results_config` | `results_settings_store` | each division's three channels and whether its standings show reserves, each naming its one column, and a deleted division's row |
| `results_module_config` | `results_settings_store` | the switch raised and lowered, and the league's standings setting, each naming only its own column |

### Results' own columns on core's tables

None. The linter's `OWN_COLUMNS` and `READS_OF_OWN_COLUMNS` name no column of results'. Results
keeps its switch in its own settings table, as every module does but weather and signup. A round's
status is core's: results moves it through core's writers (`set_round_status_on`,
`end_round_not_held_on`, `end_rounds_awaiting_results_on`), and reads core's tables through core's
readers (`season_service.round_facts_on` among them). A round's lineup is core's too: results
records it through `record_round_lineup_on`, marks its drivers through `keep_in_lineup_on`, restores
a saved session's through `restore_to_lineup_on`, asks of it through `lineup_holds_on` and
`lineup_owed_on`, and reads it through `rounds_owed_a_lineup` and `TeamService.get_round_lineup`.

### Links, and what stops a delete

No link of results' own is there to stop a delete. Results' tables refer to `rounds`, `divisions`,
`seasons`, `team_instances` and `driver_profiles` with no delete action, and inside results only the
driver rows (from `session_results`), the configuration's points (from `points_config_store`) and an
amendment's drafts (from `round_amend_channels`) go by cascade. The verdict records refer to the
driver rows with no delete action, so they are seen to first (`_delete_rows`' docstring): the purge
deletes them ahead of the sessions, and an amendment detaches and re-points them around its rewrite.
An amendment that would leave a verdict with no row to point at is refused
(`AmendmentWouldOrphanVerdictError`). *Rejected:* deleting such a verdict, which discards the record
of why the driver lost places, and leaving it orphaned, where no read could find it again (its
docstring).

### Results deletes its own rows

Results signs up to every one of core's delete hooks (`core.md`, "Each module deletes its own rows")
and works on the delete's own connection, in its save, committing nothing:

| Hook | `results_purge_service`'s function | What it does |
|---|---|---|
| `rounds_deleted` | `rounds_deleted_on` | deletes the rounds' sessions with their verdicts, the records of their sessions' postings, their standings and posting, their submission and amendment records, drafts, banners and called-off notes |
| `divisions_deleted` | `divisions_deleted_on` | deletes the divisions' channel settings, called-off notes and classification postings |
| `season_deleted` | `season_deleted_on` | deletes the season's links to configurations, its copy of their points, its amendment state and its working copy |
| `profiles_deleted` | `profiles_deleted_on` | lets go of the drivers' profiles in the driver rows and standings, which keep naming them by account |
| `profiles_merged` | `profiles_merged_on` | moves the absorbed driver's rows onto the driver kept |
| `bot_packed` | `bot_packed_on` | clears the ids of the submission prompts, by which they would be edited, those of the messages saying that a round waits, and the points-configuration pickers' rows, and hands back the amendment sweep's job id for the pack to keep |

### What a restart loses

What a penalty review stages (penalties, pardons and corrections) is held in memory, as the results
specification lets a restart lose it [RES-RST-005], and as [ARC-CHG-005] allows of state a
specification lets a restart lose. A form or a press hands the review it stands for to `hold_review`
(`results/services/review/review_state.py`, keyed by round and stage), and the staging change reads
it there when it runs; a restart finds none, and the staging is then no longer due, as one staged
against a prompt a restart replaced is (`review_stage_change`'s docstring;
`test_a_staging_against_a_replaced_prompt_is_not_due`). What a change refuses is still read from the
database and the queue, and two checks read the review held in memory too: a staging's, to measure a
removal or a negative sanction against what is staged, and the approval question's, to refuse while
a penalty or a correction is staged ("The two stages of a round's review"). A submission channel
deleted by hand loses it too: the review is put up afresh in the new channel ("A submission channel
deleted by hand"). Once Approve is pressed, what is staged travels in the approval's payload, so a
stop loses none of it. `clear_held_reviews` empties the store on `/bot pack` and
`/bot factory-reset` (`in_memory_state_cleared`;
`test_clearing_a_leagues_state_drops_the_penalty_reviews_held_for_staging`).

**A prompt, an appeals prompt or an approval question may be several messages**
(`review_message_parts`). A prompt carries what a manager has staged, the penalty review's approval
question the pardons it grants, and each of them attendance's warning of the sanctions approving
applies; nothing is trimmed to fit Discord's limit [RES-REV-031]: the bot-owned channel handler
divides the text [ARC-PST-020], and the buttons sit on the last message alone. *Rejected:* cutting
the staged lists and the warning to a count, which would hide a driver the manager is about to
sanction. *Rejected:* a second id column for a second message, which cannot hold a prompt that needs
a third. The post's `record` saves every id with its channel (`ids_as_text`). Where one message is
refused, those already sent are taken down at once [ARC-PST-022], and only what Discord would not
delete is kept on the job, for the next try to remove (`standing_posts.remove_kept`) or for a
Discard to name [COR-CHN-032]. A message always comes down, is replaced and is restored whole: the
take-downs of an approval, a resubmission, an amendment's stage and a restart's old prompt delete
every message of it, and a button's press carries only the last, so `parts_ending_at` reads the
earlier ones from the row.

**A redraw edits the messages standing and posts or deletes only the difference**
(`edit_in_owned_channel`, `review_stage_change`): any extra message is posted first, then each
standing one is edited, the buttons going on the last and coming off the others, so that a refused
extra message leaves the old prompt as it was and the review is never without one. Messages no
longer needed are deleted by the job after [ARC-CHG-020]. The extra messages go to the bottom of
the channel, so the prompt's messages stay in order though others may stand between them. The id of
the message with the buttons is the row's, which is what a press on the prompt carries, and a
staging against a prompt whose last message a redraw moved on from is no longer due. A redraw that
finds a message gone takes down the extra ones it posted, and stops the queue where it cannot, so
that none stands unrecorded [COR-CHN-032]. A redraw whose record failed is retried against the
messages the prompt now stands in, with those it superseded still named in its result for deletion
(`superseded`). Pinned by
`test_a_redraw_refused_part_way_through_posting_leaves_the_old_prompt_standing`,
`test_a_redraw_whose_record_failed_is_retried_leaving_the_standing_prompt_and_deleting_what_it_superseded`
and `test_a_prompt_too_long_for_one_message_is_split_posting_every_line`.

A prompt or approval message standing over a restart has no view: the review's four views
(`PenaltyReviewView`, `ApprovalView`, `AppealsReviewView`, `AppealsApprovalView`) take their state as a required argument and
are built only for a live message, so every button of an old one, fixed or Remove, matches none after
a restart and the framework's shared fallback answers it, until the reopened review deletes the
prompt and, with it, the approval message or the appeals approval question (`framework.md`, "Posting to Discord"; the core
specification's [COR-PAN-027]). A view that answered the fixed buttons for a state it
no longer held would be a second place that refuses a press, which the fallback is for.
`test_every_button_an_old_review_message_can_carry_is_answered_after_a_restart` pins that none is left
out.

The drafts are rows, and outlive a restart, but a restart ends the work that held them: a
resubmission cut short is ended by the review's opening [RES-RST-008], and an amendment open at the
restart is lapsed [RES-RST-012], each clearing its drafts in its own save.

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out". Results' code sits in `results/cogs/`,
`results/services/`, `results/stores/`, `results/models/` and `results/utils/`, beside
`results/wiring.py`.

### Services, by topic

Results' services are grouped by topic into seven packages under `results/services/` [ARC-LAY-013].
The two amendments sit apart: `round_amendment/` amends a round's results, and `points/` holds the
season's points-amendment mode beside the configurations it amends. The table names a service by its
file.

| Folder | Services | Chiefly writes, through the stores |
|---|---|---|
| `submission/` | `submission_changes` (a round's opening, a postponed round's new lineup, the restart of a first paste cut short, a round whose every session is cancelled, and the closing of its channel), `submission_turn_change` (each paste a turn, for a submission and a resubmission, and the configuration's choice), `submission_steps` (the channel made and the lines posted in a dialogue), `resubmission_changes` (the resubmission started and its swap), `resubmission_failure` (a resubmission that fails: the job that ends one, the request for the review back, which resubmission a request belongs to, and the last paste's mark where the swap replaces nothing), `channel_replacement` (a submission channel deleted by hand replaced), `result_submission_service` (the submission's state, a session's save, the swap of a round's results, the configuration picker, the cancellation refusal and the round called off), `paste_reading` (a paste read and judged, by the lineup its round started with), `results_record` (a round's results as they stand, for the audit, and what changed between two such records, for the log), `round_start` (what a round's start asks, and the submission's lead, which it answers on the leads read and on `round_armed`), `submission_recovery` and `review_recovery` (what a restart does to an open submission) | `round_submission_channels`, `resubmission_drafts`, `session_results` and the driver rows |
| `review/` | `review_open_change` (the review opened, its prompt put up, the appeals prompt put back, a stale review closed), `review_stage_change` (a staging), `review_confirm_change` (the approval question), `review_lock_change` (the locked channel's warning), `review_wait` (whether a round waits for an earlier one, the message saying so, what a round's ending owes the waiting rounds, and the refusal of a waiting round's amendment), `report_approval_change` and `appeals_approval_change` (the two approvals), `approval_record` (what an approval records: its log lines and the decisions the audit keeps), `review_posting` (every posting job a review plans), `review_verdicts` (the verdict, sheet and sanction jobs), `review_changes` (what holds a round or a division), `review_prompts` (the prompts and the appeal records), `review_state` (what a review holds, and the reviews held in memory, above), `review_driver_choices` (the drivers a review form offers, their order, and a typed name matched against them), `penalty_service` (a penalty validated and applied, and the time taken back measured against the penalties), `verdict_records` (the verdict join), `verdict_announcement_service` (a verdict or a card posted, the banners' records read, and the sanction's wording, which results hands the verdict's drawing), `penalty_wizard`, `penalty_review_views`, `appeals_review_views` (the review's buttons and forms) | `penalty_records`, `appeal_records`, `verdict_banner_messages`, `review_lock_warnings`, `session_results_posts` as a table is posted, and `round_submission_channels` (the review's flags and messages) |
| `round_amendment/` | `amend_changes` (the amendment opened), `amend_turn_change` (each paste a turn, stage one recorded, the channel closed), `amend_end_changes` (the cancel, the lapse, the lapse's timer and the restart's recovery), `amendment_stage_changes` (the two stages approved), `amendment_writes` (the snapshot, the record the audit takes from it, the rewrite, the revert, the holds and the sweep), `amend_views` (Cancel Amendment) | `round_amend_channels`, `amend_drafts` |
| `points/` | `points_config_service` (the league's configurations), `points_settings` (`/results config` and the reserves toggle as settings), `points_paste` (a points table pasted at once), `season_points_service` (attaching, the season's copy, validation, the staged changes and their install, and test mode's seeding, which sits beside `attach_config_on` because it attaches through it), `amendment_mode_service` and `amendment_settings` (the amendment mode and its settings), `points_amendment_change` (its approval), `points_amendment_faults` (what stops its publication), `scoring` (points applied to a session's rows) | the points tables, the season's copy and the modification store |
| `standings/` | `standings_service` (standings computed, the snapshots and the cascade), `season_standings_posts` (the opening and final classifications, the opening one's posting shared with a cancellation's repost, and the season's history reads), `standings_sync_change`, `standings_settings` (the standings setting: its reader, its save and its `Setting`), `standings_kept_apply` (a division's standings channel put right once the setting is switched) | the snapshots, `results_module_config`'s `standings_kept` |
| `publishing/` | `results_post_service` (a table or standings posted, edited and deleted, the ids of a session's posting read, and those of the standings posting and of the classifications recorded, the reserves flag, the repost faults), `results_drawing_composer` and `standings_drawing_composer` (a session's results, and a round's two standings, composed into the models the image module declares), `preview_sources` (results' share of the image module's `PreviewSources`), `rounds_sync_change`, `channel_move` (the posts of a moved results or standings channel carried across), `cancellation_notice` (the called-off note), `standings_redraw` (the latest raced round's standings, or the opening classification where none is raced, posted again on a cancellation of any scope) | `session_results_posts`, `round_standings_posts`, `classification_posts`, `called_off_notes` |
| `module/` | `module_switch_settings` (the switch-on and the switch reader), `results_off_change` (the switch-off), `results_purge_service` (the season erased, the delete, merge and pack hooks, and the messages it holds for the test-mode purge), `channel_settings` and `division_channels` (a division's channels), `fingerprint_areas`, `test_mode_steps`, `round_progress` (its progress of each round for `/season status`), `attendance_hook` (`AttendanceAfterReview`) | `division_results_config`, `results_module_config` |

**Every service is module functions**, and every change type a factory the builder calls with what
it needs [ARC-LAY-034]: `LeagueBot` holds no service of results'. A function that needs Discord is
handed the bot for that, and the review's state (`PenaltyReviewState`) carries it for the review's
views.

### Stores

`results/stores/` holds every write to results' tables, one file to a group of them:

| Store | Looks after |
|---|---|
| `submission_store` | a round's submission and its review: where the two stand, the messages of their prompts, a resubmission and its drafts, the configuration pickers, the locked channel's warnings |
| `round_amendment_store` | a round's amendment: its channel, the round as it stood before, its deadline and its drafts |
| `session_result_store` | a round's sessions and the drivers' rows |
| `verdict_store` | the penalties, the appeals' corrections and the banners over them |
| `standings_store` | the two championships as they stood after each round |
| `results_post_store` | where every table, standings post, classification and called-off note stands |
| `league_points_store` | the league's points configurations |
| `season_points_store` | the configurations attached to a season, and its own copy of their points |
| `points_amendment_store` | the amendment mode of a season's points, and its working copy |
| `results_settings_store` | the league's switch and standings setting, and each division's channels and reserves setting |

`league_points_store` is not named after its first table, `points_config_store`, which is a table's
name already.

**Opening, closing, forgetting or moving a submission drops its pickers**, inside the store's
function that does it, so that no picker's row outlives the channel its message stands in ("Errors
and failures", below). Forgetting has two: by the round, and, as a cancelled round's channel is
deleted, by the round and that channel. Ending a resubmission leaves them: the review that opens
next reads them, to close their messages.

**The purge's two deletions differ, and so the stores keep apart what one of them leaves.** A
deleted round takes everything of its own; the season's erasure, as results is switched off, leaves
a held resubmission's drafts and the banners' records, some of which stand over an attendance
sanction [RES-MOD-024]; the switch-off's last job forgets the records of the banners it took down.
So deleting rounds' submissions does not delete their drafts, nor deleting their verdicts the
banners, each of which has a function of its own.

**An amendment is closed by two functions**, on two conditions. One that ends unfinished (cancelled,
lapsed or refused) is closed by its id, only while it is open, and its drafts are dropped. One whose
appeals are approved is closed by its round and channel, its drafts going with its row as the
channel is deleted.

**`verdict_store` alone names a table at run time**, a penalty and an appeal taking the same writes,
and it refuses any table but those two.

**The order in which a save calls the stores is the service's**, since a driver's row cannot be
deleted while a verdict still points at it ("Links, and what stops a delete").

### The cog

`/results` is one group in one cog, `ResultsCog` (`results/cogs/results_cog.py`), composed from one
class for each subgroup (`ConfigCommands`, `PointsAmendCommands`, `ReservesCommands`,
`StandingsCommands`, `RoundsCommands`, `ChannelCommands`), each in a file of its own, as
[ARC-LAY-024] has a cog too large to read split. `results_group.py` holds the one group,
`RESULTS_GROUP`, its six subgroups beneath it, and `ResultsSubgroup`, which declares for the type
checker what a subgroup takes from the cog (the bot and the gates). *Rejected:* a `Protocol` in its
place, which cannot be a base beside `commands.Cog`, whose metaclass it conflicts with
(`ResultsSubgroup`'s docstring). `ResultsCog` keeps what the subgroups share: the bot, the
`on_message` listener that turns a message typed in a round's channels into a turn, the
`on_guild_channel_delete` listener that asks the replacement of a submission channel deleted by
hand, and the gates (`_module_gate`, `_answer_nothing_changed`, `_sync_gate`).

The subgroups are declared together in `results_group.py` [ARC-LAY-024]
(`test_the_results_subgroups_are_sent_in_their_listed_order`,
`test_the_listed_order_holds_whichever_subgroup_s_file_is_imported_first`).
`test_results_command_tree.py` pins the whole tree, and that every command is bound to the cog that
is loaded.

### The wiring, the helpers and the models

`results/wiring.py` is results' part of the builder [ARC-LAY-019]: `register_switch`, `sign_up` (the
hooks results alone joins), a `sign_up_to_*` function for each hook several modules join, which the
entry point calls in their order, `register_change_types` (handed attendance's share as `attendance`
and its switch-off as `attendance_off_on`, which gives back, with whether attendance was on, the
follow-on attendance asks of a switch-off), `register_scheduler_callbacks` and `start_up_steps`.
Each start-up step stands for a function of results' services [ARC-LAY-022].

`results/utils/` holds `results_formatter` (one rendering for the text table and the picture, its
docstring says), `fastest_lap` (who set the fastest lap, held once for scoring, for the posted
results and for the refusal of a paste), `points_ordering` (the ordering rule, held once for its
four callers), `tyre_compound` (the compounds a session's rows name, which the image module's
preview takes through `PreviewSources`), `mistake_list` (a refusal's mistakes set out under a
heading, one to a line where there are several, so that a long list divides only between them,
unless one is longer than a message by itself: an amendment's refusal and the points import's log
line use it, and a submission's refusal its putting of a mistake on one line) and `xml_import`.
`fastest_lap` lives in `utils` because the table formatter may not import a service. Scoring
compares every row and the posted holder only the rows of drivers who started and were not
disqualified [RES-SCO-005, RES-OUT-007]. `results/models/` holds plain data: a session's result, a
points configuration, a standings snapshot, the amendment mode's state, `PointsChanged` (what a
points amendment changes: read by the review's diff, and formed by its approval, from one
comparison), `RecoveryFailed` (below, "Errors and failures"), `StandingsKept` (`standings_kept.py`,
whether a standings channel keeps every round's standings or only the latest, tied to its column's
`CHECK`), and `SWITCH_KEY` (`switch.py`), the key results' switch is read by.

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out"; the results specification holds what a
league is told.

### The lanes

The code gives a results change one of three lanes:

- **the league lane**, the default: every command's change, every approval, an opening, a postponed
  round's new lineup, a swap, a lapse, a sync, the apply of the standings setting, the switch and the
  replacement of a deleted submission channel;
- **the round's lane**, `channel:<submission channel>`, the conversation of a round's submission and
  its review: a paste's turn, the configuration's choice, a resubmission's start, a staging, the
  approval question, the message saying that the round waits, the ⏳ taken off the last paste of a
  resubmission whose swap replaced nothing, the locked channel's warning and its
  clear, the review's prompt put up, and the closing of a submission whose every session is
  cancelled;
- **the amendment's lane**, `channel:<amendment channel>`: a paste's turn, the configuration's
  choice, a staging and the approval question of the amendment's review, a stage's prompt, and the
  closing of an amendment that ends itself.

The new lineup is on the league lane so that it is taken in order with the changes of seat. A
paste's turn is on the round's lane, so it is judged by the lineup saved when it runs: one made past
a new start while the league lane is stopped is judged by the first lineup. A driver seated in
between is then refused, which is seen, and the paste can be sent again once Retry has saved the new
lineup; a driver who lost their seat in between is accepted with no sign, and, being entered in a
session by then, keeps their place when the lineup is saved. A new lineup can also be taken between
a paste's judging and its session's save, most plainly while the points configuration is being
chosen, so where the lineup no longer holds the session's drivers under the teams they were judged
by, the save asks the league lane to put them back (`restore_to_lineup_on`), the lineup being core's
and no conversation's to write. A paste judged before that restore runs may be refused a driver it
is about to restore, which is seen and cleared by pasting again; the cross-session check keeps a
driver from a second team meanwhile. *Rejected:* refusing the save so that the paste is sent again,
which refuses a paste already accepted.

A job left stopped on the lane of a channel since deleted and replaced keeps its notice until
Retry or Discard: its conversation has ended, so the bot makes no try of its own [COR-QUE-024]. It
refuses no Approve and keeps no restart from putting the review back, both counting only the lane of
the channel the submission row names ("A submission channel deleted by hand"). A review's prompt
stopped there still holds the division against an amendment (`division_job_in_hand`) until then.

A division has no lane of its own. What must wait on a division reads the queue instead:
`review_changes.division_job_in_hand` and `round_in_hand` give a review's, an approval's, an
amendment's or a cancellation's change in hand, a stopped one included. Each conversation's change
type declares the tables it writes (`ChangeType.writes`), and so do the swap of a round's results
on the league lane and every setting.

### What starts each change

The kinds are `results.<area>.<what>`. The jobs in **bold** are each one save, everything the change
must write all or nothing; the posts follow it. A step marked † cannot be discarded.

**A command**

| Kind | Asked by | Jobs |
|---|---|---|
| `results.setting.config_*` (seven), `results.setting.reserves` | the `/results config` commands that change a value, `/results reserves toggle` | a `Setting`: **the value and its audit entry** (`core.md`, "A league's settings") |
| `results.setting.amend_*` (four) | the `/results amend` commands that change a value | a `Setting`: **the value and its audit entry**; and, where the save changed something, the `After` step `close_review`, which closes the season's open review ("The points amendment's approval") |
| `results.setting.results_channel`, `standings_channel` | `/results channel results`, `standings` | a `Setting` that overtakes a stopped job (`Setting.repairs_the_bot`): **the column and the audit entry**; the setting's check, which refuses a move away from a channel that still stands ([RES-CHN-015]; core specification [COR-CHN-021]); and, where the save replaced a channel, the `After` step `ask_carry`, which asks `results.channel.carry` only where the channel the posts stand in still stands and is not the channel set, and the sync's plan has posts up |
| `results.setting.standings_kept` | `/results standings keep` | a `Setting`: **the column and the audit entry**; its check refuses only where results is off, with no season gate [RES-STA-053]; and, where the save changed the value, the `After` step `ask_apply`, which asks `results.standings.kept_apply` once for each division of the live season (none with no live season), and answers a fault of its own by naming what was not done |
| `results.setting.verdicts_channel` | `/results channel verdicts` | a `Setting` that overtakes a stopped job: **the column and the audit entry**; it carries nothing, and has no such refusal |
| `module.on:results` | core's `/module enable results` | a `Setting`: before it, `check_kept_channels`; then **the flag, the clear of each channel another setting took, and the audit entries**; then the hub's refresh and the sweep armed, each an `After` step |
| `module.off:results` | core's `/module disable results` | **`switch_off`**: the season erased, the flag down, attendance off where cascaded, the rounds waiting on results closed; `disarm_sweep`; one `take_down` for each message or channel; **`close`**; and, where cascaded and attendance was on, the follow-on that attendance's handed switch-off gave back, asked as given beside the hub's refresh |
| `results.rounds.sync`, `results.standings.sync` | `/results rounds sync`, `/results standings sync` | each round's posts, each followed by the deletion of what it replaces (where only the latest round's standings are kept, the standings are the latest raced round's alone, and the post takes the earlier rounds' and the opening classification down); `close`. Repeatable |
| `results.amend.open` | `/results rounds amend` | `plan_open`, which plans `delete_stale` (where a finished amendment's row stands) and the channel's creation; the channel made and recorded, which plans `post_opening`, the first prompt and `arm_lapse` |
| `results.submission.open` | `/test-mode advance`, through `advance_step` | as under "A timer" |

**A button**

| Kind | Asked by | Jobs |
|---|---|---|
| `results.review.stage` | a form or press of the review | the item applied to the review held in memory; the approval question withdrawn; the prompt redrawn. Repeatable, on the review's channel's lane (the round's, or the amendment's) |
| `results.review.confirm` | No Penalties / Confirm and No Changes / Confirm | refused while a penalty or a correction is staged on its stage; `post_approval`, its id saved with its mark, then `withdraw_approval` for the question it replaced. Repeatable, on the review's channel's lane (the round's, or the amendment's) |
| `results.reports.approve` | Approve, stage one | `names`; **`apply`**: penalties, points, the round's attendance through the hook, the snapshots from the round on, the round's status, the audit entry; the heading and one verdict each; the sheet and the sanctions; the posts, after them; `close`† |
| `results.appeals.approve` | Approve, stage two | `names`; **`apply`**: corrections and appeal records, points, snapshots, the round final with its former drivers, the division's status, the submission and amendment rows closed, the audit entry; the posts; the verdicts; `delete_channel`; `close`† |
| `results.resubmission.start` | 🔄 Resubmit Initial Results | **`mark`**†; the prompt and approval question deleted; the announcement posted; `first_prompt`, which plans `post_prompt`; **`close`**†, which asks the review back as failed where either was discarded. On the round's lane |
| `results.review.open` (returning cancelled) | the resubmission's Cancel | as under "A follow-on" |
| `results.submission.config`, `results.resubmission.config` | the configuration picker | the check, refusing a session already entered; **the session saved** (or held as a draft) under the configuration chosen, the other pickers of the session closed in the same save (`take_down_choice`, below); a resubmission's ends with **`close`**†, as its turn does |
| `results.amend.config` | an amendment's configuration picker | the amendment's standing check; the draft saved under the configuration chosen. Its picker is not recorded: its channel and its five-minute lapse end it |
| `results.amend.cancel` | Cancel Amendment | `names`; **`revert`**: the round put back from its snapshot, the standings recomputed, the drafts dropped, the row closed; `delete_channel` |
| `results.amendment.reports.approve` | Approve, an amendment's report stage | **`apply`**: the superseded announcements noted, the amended sessions' verdicts written back with the points; `close`, which asks the amendment's lane for `results.amend.prompt` |
| `results.amendment.appeals.approve` | Approve, an amendment's appeals stage | `names`; **`apply`**: the appeals, pardons, former drivers, snapshots, attendance recalculated, the snapshot and deadline released, the row closed, the audit entry; the division's rebuild: its verdicts, then the sheet and the sanctions, then the posts; the superseded verdicts and banners taken down; `delete_channel`; `close` |
| `results.points_amendment.approve` | Approve on `/results amend review` | `plan_names`, one `names` for each division; **`apply`**: the staged points installed, every raced session scored again, every division's snapshots recomputed, attendance recalculated, the audit entry; every division's sheet and sanctions, then every division's posts; `close` |

**A message typed in a channel**

`ResultsCog.on_message` routes a message: in a round's channel under review to `ask_lock`; from an
amendment's opener in its channel to `take_amended_paste`; from a league manager in a round's open
submission to `take_paste`. The two pastes are marked ⏳ and asked as turns, or turned away while an
earlier turn waits [ARC-PST-004]; a message typed in a locked review channel is asked as
`results.review.lock`, which is no turn. One typed in an open submission once every session is in,
with no turn waiting, is left alone, neither marked nor asked.

| Kind | Lane | Jobs |
|---|---|---|
| `results.submission.turn` | the round's | `judge`; `settle`; **`save_session`**: the session's header, rows and points, `results.submission.lineup` asked where the lineup no longer holds its drivers as judged, and, on the last session, `results.review.open`, `results.review.wait` where the round waits, or `results.submission.all_cancelled`, asked in the same save; where the season holds several configurations, the picker is posted instead [RES-SUB-029] |
| `results.resubmission.turn` | the round's | as above, with **`save_draft`** in place of the save; the last draft asks `results.resubmission.swap`; **`close`**†, which asks the review back as failed where the request for a session was discarded |
| `results.amend.turn` | the amendment's | `judge`; the paste deleted; **`save_draft`**; the next prompt and its lapse timer armed again [RES-AMD-038]. A refused paste's **`end_amendment`** drops the drafts and closes the row, asking `results.amend.close` |
| `results.review.lock` | the round's | the message deleted; the warning posted, its row saved with its mark; `arm_clear`. Repeatable |

**A timer**

| Kind | Asked by | Jobs |
|---|---|---|
| `results.submission.open` | the round's `results` job, through `ask_round_start` | `start_round`†, the round off Not run through core's writer and its lineup recorded, or, with results off, the round FINAL, no lineup, and the wind-down asked; `create_channel`†, the channel recorded with its mark; `post_opening`; the first prompt |
| `results.submission.lineup` | the round's `results` job, through `ask_round_start`, for a postponed round at its new start | **`record`**†: the lineup recorded again, the drivers entered in a session of the round keeping their rows. It posts nothing |
| `results.round.cancelled_notice` | the round's `results` job, through `ask_round_start`, for a round called off; or advance | `notify_results`, then `notify_standings` (`notify_results_steps`), and a closing line to the log channel naming a channel never set or a note a league admin discarded. Keyed by round, on the league lane, as the bot, and not repeatable |
| `results.amend.lapse` | the `amend_lapse` timer, the amendment sweep, or a restart | `names`; **`revert`**, as the cancel's, which plans `record_lapse` then `delete_channel` or, where a restart finds the amendment already closed, `forget_channel` alone, and, where the sweep finds it claimed, nothing. Repeatable |
| `results.review.lock.clear` | the `review_lock_clear` timer | `delete_warning`, its record deleting the row |

**A restart**

| Kind | Asked by | Jobs |
|---|---|---|
| `results.review.open`, `results.appeals.open`, `results.review.close_stale` | `review_recovery.recover_review` | the review put back at its stage, or a stale one closed; `results.appeals.open`'s `open`† and `close`† |
| `results.submission.replace_channel` | `recover_review`, for an open submission whose channel is gone | as under "A channel deleted" |
| `results.submission.restart` | `recover_orphaned_submission_channels`, for a first paste cut short | **`clear`**†: the drivers of the round's sessions marked to keep their place in its lineup, the sessions and the submission row removed, with the line, the records of what the sessions posted left so that the next posting replaces it; `delete_channel`; `results.submission.open` asked afresh |
| `results.submission.close_channel` | `recover_review`, for a round ended as not held | as under "A follow-on" |
| `results.amend.lapse` | `recover_orphaned_amend_channels` | as under "A timer" |
| `results.submission.open`, for a round called off `results.round.cancelled_notice`, or for a postponed round `results.submission.lineup` | `recover_missed_round_starts`, through `ask_round_start` | as under "A timer" |

**A channel deleted**

| Kind | Asked by | Jobs |
|---|---|---|
| `results.submission.replace_channel` | `ResultsCog.on_guild_channel_delete`; `recover_review`; the `close` of `results.review.open`, `results.review.prompt` or `results.appeals.open` whose prompt found the channel gone | **`settle`**†, which for a first submission clears it and asks `results.submission.open`, and for a round ending as not held does nothing; else `create_channel`†, the round's row pointed at the channel; **`ask_review`**†, the log line and the review asked back, or `results.review.wait` where the round waits. On the league lane, as the bot |

**A follow-on**, asked in another change's save

| Kind | Asked by | Jobs |
|---|---|---|
| `results.review.open` | the last paste, a swap, a resubmission's Cancel or failure, a restart, the end of a wait, or an approval whose `apply` a league admin discards | `names`; **`open`**, which opens nothing where the round waits, asking `results.review.wait` and handing it the last paste's mark, and otherwise: the snapshots (where only the latest round's standings are kept, the rounds after the reviewed one are worked out again with it: below, "Posting and reposting a batch"), the review flag, the round's status, a return's flags cleared; the posting jobs (those and the snapshots left out where another round of the division is being amended as the save runs); the prompt, and the old prompt's deletion; the message saying that the round waited, deleted after the prompt; after a resubmission's Cancel or failure, its line in the channel, once the prompt stands; `close`†. A member's request hands the prompt to `results.review.prompt` on the round's lane |
| `results.review.wait` | the last paste, the review's opening, a replaced channel, a restart, or an ending of a round that changes what a waiting round waits for | **`post_waiting`**: the message naming the rounds waited for, saved on the submission row with its mark; `delete_message`, for the message it replaces; `clear_mark`, where it was handed a last paste's mark, so that a refusal stops the round's lane alone. On the round's lane, as the bot |
| `results.review.prompt` | the review's or the report approval's `close` | the prompt (the appeals prompt for stage two) put up on the round's lane, with its line; `close`† |
| `results.resubmission.swap` | the last resubmission draft | **`swap`**: the round's results replaced by the drafts, the records of what the sessions posted left standing, the drafts deleted, the audit entry, the review asked again. Where every session is cancelled, the records of the sessions not entered again are removed and their messages handed to `results.submission.all_cancelled`, asked in place of the review. Then **`close`**†: where `swap` was discarded, the review asked back as failed, and, wherever it replaced nothing and was handed the last paste's mark, `results.resubmission.clear_mark` |
| `results.resubmission.clear_mark` | a swap that replaced nothing, where it was handed the last paste's mark | `clear_mark`: the ⏳ taken off the last paste, on the round's lane, so that a refusal stops that lane alone; dropped where the round's channel is closed or gone. A restart's put-back does not wait on it |
| `results.submission.all_cancelled` | the last paste, or the swap, where every session is cancelled | `names`; **`end_round`**†, through core's `end_round_not_held_on`; each session's line; the old tables and standings deleted; the later rounds' standings (where only the latest round's are kept, the latest raced round's alone, which puts the round before back); the notices, with the live attendance sheet posted again by attendance's own subscriber to the same hook, and the latest raced round's standings, or the opening classification where no round is raced, posted again, the former dropped where the later-rounds repost already posts that round; the calendar; `ask_close` |
| `results.submission.close_channel` | `results.submission.all_cancelled` | the closing line and the channel deleted, on the round's lane |
| `results.amend.stage_one` | the last amendment draft | `names`; **`record_stage_one`**: the round snapshotted, the classification rewritten, points and standings recomputed, nothing posted |
| `results.submission.lineup` | a session's save, where the round's lineup no longer holds its drivers under the teams they were judged by | **`record`**†: those drivers put back. It posts nothing |
| `results.amend.prompt` | stage one's save, and the report stage's `close` | a stage's prompt put up, on the amendment's lane |
| `results.amend.close` | an amendment ending itself (a refused paste, stage one refused) | the channel deleted, on the amendment's lane, and, once it is, the interaction channel told of the refusal (below, "Three presses delete the channel they were answered in") |
| `results.standings.kept_apply` | the save of the standings setting where it changed the value, through `ask_apply`, once for each division of the live season | `plan_apply`: the sync's plan of the division's standings (`plan_division_posts`, `standings_only`), which reads the setting; `close`. On the league lane, behind any stopped job as a sync is. Repeatable, its key the division and the value |
| `results.channel.carry` | the save of a results or standings channel where the channel the posts stand in still stands, through `ask_carry` | `note_old_channel`: the old channel, as `channel_settings._where_posts_stand` found it when the carry was asked, recorded on posts that name none; `plan_carry`: the sync's plan of the division's tables or standings, each post followed by the deletion of its old message (where only the latest round's standings are kept, the standings are the latest raced round's alone); `close`. On the league lane, behind any stopped job as a sync is |

**A hook.** Core's changes call results' functions inside their own saves (below, "How modules and
core fit together"): the deletes and the pack, the rounds called off and made final, the season's
approval and completion, test mode turned on. The jobs results plans through a hook (the opening
and final classifications, the deletion of a called-off submission channel, the called-off note,
the standings posted again on a cancellation) are core's change's jobs, each defined by results.

**The carry of a moved channel is a change of its own, never a step of the setting** [RES-CHN-012].
The setting saves the channel and stays a plain setting that never stops the queue; its check
carries the refusal, and `ask_carry`, an `After` step, asks `results.channel.carry` only where the
channel the posts stand in still stands (the channel replaced, or the old channel of a carry still
waiting to move the posts into it) and the sync's plan (`plan_division_posts`) has posts up.
*Rejected:* carrying the posts as steps of the setting, which end on a fault where a refused post
must stop the lane [ARC-CHG-032]. The carry takes the league lane and so waits behind a stopped job
as a sync does. `ask_carry` takes the old channel from `_where_posts_stand`, which reads the queue
for a carry of the same division and kind, queued or started and not ended, whose new channel is the
one being replaced, so that a second move asked before the first carry has ended carries from where
the posts stand, and a move back to that channel asks no carry, the posts already standing in the
channel set. **`note_old_channel` comes first** because the setting has already saved the new
channel: a post that records no channel is taken to stand in the present one (under the tables
above, "Each posting keeps the channel it was posted in"), so without the note the deletion of its
old message would be aimed at the new channel, where it never stood, and the old message would be
left up. **The carry's check splits its verdicts**: a carry no longer due is dropped
(`Verdict.not_due`), not stopped, and carries its line so the log channel says why [RES-CHN-019]; a
new channel that has gone or that the bot cannot post in is refused, stopping the lane for the
league to repair and press Retry. Its docstring (`publishing/channel_move`) holds the conditions and
the line.

**Switching the standings setting is a change of its own beside the setting, as the carry is**
[RES-STA-060]. The setting saves the value and stays a plain setting that
never stops the queue; its check refuses only where results is off, since the setting is the
league's and no season gates it. `ask_apply`, an `After` step, asks `results.standings.kept_apply`
once for each division of the live season, in setup, being raced or pending completion, a called-off division included, and none
with no live season, a completed season being an archive that is never changed. *Rejected:* putting
the channels right as steps of the setting, which would let a refused post or deletion stop the
lane at a setting; and leaving the channels to the next post, which the results specification
rules out [RES-STA-060]. The apply reuses the sync's plan rather than deleting around
the latest round's standings, so a channel is never left with nothing where a post is refused, and
it takes down what is no longer kept in the posting job (below), not in a plan of its own, which
keeps one reading of what is superseded for the sync, a correction and the apply. **The apply's check
is judged as it starts**: results off, the setting changed since (a later switch asked its own
apply), no season or division left, a division with nothing raced and one with no standings channel
are dropped with their reason in the log; **a division with an amendment open is dropped too**,
since the amendment's rebuild applies the setting when approved and an apply now would publish
unapproved standings [RES-STA-065]; a standings channel that is gone or lacks a permission is
refused, which stops the lane for the league to put it right and press Retry, as the carry's does.
Its docstring (`standings/standings_kept_apply`) holds the conditions and the lines. Where
`ask_apply` itself fails, the setting stays saved and the reply names what was not done and the
command that finishes it (`/results standings sync`, or `/results rounds amend` at pending
completion, the sync being refused then).

Each file's docstring holds its change's check, its jobs and the reason for each.

### What a paste is judged by

First submissions, resubmissions and amendments all judge a paste by the lineup its round started
with (core's `get_round_lineup`, read by `paste_reading`), as the results specification
asks [RES-PAS-008]. *Rejected:* the seats held now, which refuse a driver sacked,
released or moved since the round was raced, so that the round could no longer be corrected.
*Rejected:* the attendance record, which a league need not keep, names no full-time driver's team,
and settles at the check-in deadline rather than at the round's start.

### The two stages of a round's review

Stage one is the report review and stage two the appeals review [RES-REV-001]. Each is staged on the
round's lane and approved on the league lane:

- **A staging is a change** that reads the review the press handed to `hold_review`, applies the
  item to it, withdraws the approval question and redraws the prompt, each a job of its own
  (`review_stage_change`'s docstring). A redraw Discord refuses stops the round's lane alone, and
  a Retry draws it again without staging twice.
- **An approval carries what is staged in its payload** and saves it in one `apply`, then plans
  its posts and verdicts in the order its stage asks: stage one its verdicts, sheet and sanctions from
  `review_verdicts` and then its posts from `review_posting`, stage two its posts and then its
  verdicts; it closes in a job that runs last whatever is discarded before it (an opening job). A discard of
  `apply` asks the review open again, so a fresh prompt replaces the dead one.
- **The prompt is the conversation's.** Where a member's request opened the review or approved stage
  one, the prompt is put up by `results.review.prompt` on the round's lane, so a prompt Discord
  refuses stops that round alone.
- **The opening judges another round's amendment in its own save** (`review_open_change`'s `open`):
  while one is open it works out no standings and plans no posting job, and the review opens all the
  same [RES-REV-133, RES-RST-016]. Every opening that publishes (a last paste, a swap, a restart,
  the end of a wait, a replaced channel, a discarded approval, a discarded opening or prompt) is
  the queue's own request, so none is refused for the amendment: the review is owed whatever the
  amendment does, which may be undone before the opening's turn comes. A resubmission's Cancel,
  and the return asked for after its failure, publish nothing. The check's refusal goes by origin, not by whom the opening is for, and no
  request reaches it today.
  *Rejected:* asking the review publishing nothing while an amendment is open: that is judged as the
  change is asked, so a restart, which undoes the amendment ahead of the opening, would leave
  unposted tables it could post. The prompt's state carries whether the round's tables stand, so
  that a redraw keeps the sentence that not all were posted [RES-REV-026].
- **An Approve waits for the review's lane:** it is refused while a staging or a confirmation is in
  hand there, and where the approval question it is pressed on is no longer the one the submission
  row names (`report_approval_change`'s and `appeals_approval_change`'s docstrings). One left on the
  lane of a deleted channel is not in hand there (`staging_in_hand`). **Either stage
  can ask before it commits, and the question is one kind of change.** `review_confirm_change` posts
  either stage's approval question, whose Approve then commits. Its check refuses the press while
  a penalty or a correction is staged on its stage [RES-REV-072, RES-REV-115], at the press and
  again in its turn on the lane, so that an entry staged ahead of it is counted. A staged pardon
  holds neither stage back. *Rejected:* refusing at the button alone, which lets a press made just
  after a staging is asked, before the lane has run it, post a question over the entry; and
  offering to clear what is staged, by which one mistaken press discards the whole list.
- **No more time is taken back than the penalties a driver has** [RES-REV-045, RES-REV-047]. The
  form measures a negative sanction as it is submitted, and the staging change's check asks again as
  its turn comes, of the sanction and of a time penalty's removal, on the list the stage works on
  (`penalty_service`'s `seconds_carried_on`, `staged_seconds` and `to_remove_first`;
  `review_stage_change`'s docstring). A round's own approval does not ask: its classification cannot
  change under the review, and every change to the list has been measured. An amendment's approval
  does [RES-AMD-087] (`amendment_stage_changes`' docstring): its corrected classification can drop
  the penalty given in the game that a sanction took back, and a report can be removed although a
  correction kept for the appeals stage takes it back. *Rejected:* refusing that removal in the
  report stage: the correction cannot be removed there, so taking both off would need two
  amendments, the first to remove the correction.
- **The appeals question shares the approval columns.** The two stages never overlap, so the
  appeals question is kept in the row's `approval_message_id` and `approval_message_ids`: the
  stage transition clears stage one's from the row (`review_prompt_change`'s `close`), so that the
  row names only the question the appeals review holds and a staging, a replacement or a restart's
  put-back never takes stage one's deleted message for the one to delete. A restart's put-back
  (`appeals_open_change`) deletes an old appeals question from the row after the new prompt stands.
- **A replaced question is withdrawn by a step after the new one is up**, on both stages, in the
  order [ARC-CHG-020] gives and with what a league sees as the results specification says it
  [RES-REV-082]. Results' own shape: the confirm job posts the new question and records it, and
  `withdraw_approval` is a step of that change; staging and Make Changes withdraw at once, since
  nothing replaces the question there; and the old question's Approve is refused by its id, which is
  no longer the recorded one.

An amendment's review is the same review, held in the amendment's channel, with its stages
approved by `amendment_stage_changes`.

**A round waits before stage one while an earlier round of its division is unfinished**
[RES-SUB-048] (`review_wait`'s docstring). Waiting is no status and no flag: it is read from an
open submission with no review, every session in, one of them with results, and an earlier round
neither final nor cancelled, so the round still awaits its results by status. Every ending that can
free it asks in its own save what the waiting rounds are now owed (`wait_follow_ons_on`): the
appeals approval, a round ended as not held, and, through `division_rounds_changed`, a round
cancelled or renumbered. The opening judges the wait again in its save, since an amendment queued
ahead of it may have put an unfinished round before it. Because status does not tell a waiting
round apart, results refuses its amendment through `amendment_judged`, and no new lineup is taken
once every session is in. *Rejected:* keeping the ids of the rounds the message names, since a
renumbering changes the message without changing them.

### A submission channel deleted by hand

A round's submission and review can be worked only in its channel, so a deleted one is replaced
[RES-SUB-013, RES-REV-011, RES-REV-013]. One change does it, `results.submission.replace_channel`
(`channel_replacement`'s docstring), asked from three places: the cog hearing the deletion, a
restart finding the channel gone, and an opening finding it gone with no deletion heard
[RES-REV-024]. Gone is the channel's absence from a cached server that is available
(`channel_gone`): a channel that stands and cannot be posted in stops an opening for Retry, and a
server missing from the cache, or marked unavailable, says nothing.

- **What is owed is judged as the change runs, not as it is asked**, since an approval, a swap or a
  last paste may be ahead of it on the queue. The same check drops the bot's own deletions, each of
  which closes or removes the row, or ends the round, first. *Rejected:* the stage named in the
  request, which the job ahead would have left behind.
- **These paths complete or are passed over where the channel is gone, rather than stop**, each for
  its own reason. On the league lane (the bot's openings, the batch notice, the restart's notice and
  a submission's opening posts) a stop would hold the replacement. In `results.review.prompt`, on
  the round's lane, a stop would keep its closing save from asking for the replacement. A
  submission's closing line is not due, so that the deletion goes on to close the row.
- **A replaced review is asked to post what is owed**, whether or not another round of the division
  is being amended: the opening holds the tables back while one is ("The two stages of a round's
  review"). The log channel is told of that once [RES-REV-134]. The lines carried over from a
  prompt left stopped on the deleted channel say what posts a table held back, and the replacement's
  own entry adds that the round's tables are held back, whether or not the prompt had stood. It adds
  nothing where a stopped prompt's held-back line is carried over, where the opening that follows,
  asked now or already in hand, records it itself, or for an appeals review, the reports' approval
  having posted the tables. Only an opening asked for a member and returning from no resubmission
  records it, so the entry says it for the bot's and for a cancel's or a failure's. *Rejected:*
  leaving it to the fresh prompt, which the log channel does not show.
- **What waits on the deleted channel's lane refuses no Approve and no restart's put-back, and is
  not discarded.** A review's prompt there is still counted by `division_job_in_hand` ("The
  lanes"). The queue discards nothing by itself; a conversation's job is dropped on its Retry, the
  row naming another channel. What a `results.review.prompt` left there still owed, `ask_review`
  carries over: whether the tables stand, the lines naming a discarded one or saying that they were
  held back, and a cancel's or a failure's line and record. A prompt asked without publishing says nothing of the
  tables: the submission row does.
- **A round that waits is owed no review.** `ask_review` says in the log that its results are kept
  and asks `results.review.wait` in the new channel, the move having cleared the message recorded.
- **The reopened first submission is the restart's**: both clear it by `clear_submission_on`, and
  the replacement's channel is created as an opening's is (`submission_channel_request`).

### The points amendment's approval

**Approve on `/results amend review` installs only what its panel listed**
[RES-CHG-043]. `review_panel` hands back the panel's text and `listed`, the
staged changes' lines, from the one read the diff is written from. The panel carries `listed` in its
payload, and `points_amendment_change`'s check reads the staged changes again and refuses where they
differ, at the press and as the change comes up to run. The save checks nothing more: a staging
command is refused while the approval is in hand, and one still ahead on the queue is among those
refused.

**`/results amend review` is refused while an approval is in hand**
[RES-CHG-030], in the words a second press gets
(`already_approving_refusal`). The command asks `approval_in_hand` once `review_panel` has returned
and before anything is posted, so an approval pressed on an open review while the new one is drawn
is caught; asked before the drawing, it would be missed. It asks ahead of the amendment-mode
refusal, so that an approval whose save has already turned the mode off is still named as in hand. A
press between that check and the post is the moment left, and that panel's approval is refused as any
second one is.

**A change to the staging or the mode closes the open panel**
[RES-CHG-035]. Each of the four amendment settings (`amendment_settings`)
plans one step after its save, `close_review`, only where the save changed something. It calls
`close_open` on the season's review, whose key `review_about` alone forms, for the panel and the
settings alike, and returns its lines. A fault in it leaves the change saved and its reply as it
was, and the panel over: its buttons may still show, and a press of one is answered as no longer in
use. *Rejected:* closing the panel with no check at the approval, which lets through a staging saved
while the panel was being drawn, or one already past its own check when Approve was pressed.

### The recomputation path

Points are applied by `scoring` (a session from its configuration, a round's sessions again) inside
whichever save changed them: a session's save, an approval's `apply`, an amendment's stage, the swap
or a points amendment (`results_post_service.rescore_season`). Penalties are added to the driver
rows by `penalty_service.apply_penalties_on`, which only adds, so an amendment's report stage
deletes the amended sessions' verdict records and writes the approved set back over rows written
afresh. That deletes the upheld appeals too, which the appeals stage writes back: until then no
verdict record holds them, so they travel to its prompt in the job, as the pardons do. *Rejected:* leaving
the appeal records in place, which would stand for corrections the driver rows do not hold and be
doubled when the stage writes its set. A session that cannot be scored raises, and the save rolls
back whole.

**The standings are recomputed in the same save, from the round on.**
`standings_service.cascade_recompute_from_round_on` recomputes and saves the snapshots of every
round of the division from the given one onwards, on the names a `names` job resolved before the
save. The posting jobs then republish the round and, where `plan_posts` is asked for later rounds,
each later round of the division that has standings posted, in round order; a points amendment or
an amendment's final stage rebuilds the whole division instead (`plan_division_posts`). A posting
draws the stored snapshot; `/results standings sync` alone works the standings out again as its job
runs (`post_standings_afresh`).

### What an approval, an amendment and a resubmission record

Four steps hand the queue an audit record with their changes, so that it commits in the save it
records [ARC-CHG-036, RES-LOG-012]: the `apply` of each of a round's two approvals, the `apply`
of an amendment's appeals approval, and the resubmission's `swap`. The audit's entry is then the
only copy of what an amendment or a resubmission replaced, since the one drops its snapshot and
the other deletes the round's sessions.

- **One way for every approval.** `approval_record` words the decisions applied for all four
  approvals, a round's two and an amendment's two stages, and gives the audit those of a round's
  two approvals only, each with who gave it: an amendment's entry has them from the records its
  sessions carry. It reads nothing: the caller reads the drivers' names and pictures on the save's
  own connection [ARC-DAT-006].
- **A record holds the database's values**, not words: each session's header, its driver rows
  whole, and its penalties and corrections with the driver of each, enough to enter the results
  again (`results_record`'s docstring). It is read by whoever runs the bot, never by the league.
- **An amendment is audited once, at its last approval**, since one cancelled or lapsed changes
  nothing [RES-AMD-062, RES-AMD-065]. Its report stage writes its log line alone, and keeps who
  approved it on the amendment's row (`reports_approved_by`) for that entry.
- **The results an amendment replaced are read from its snapshot**
  (`amendment_writes.snapshot_record`), which is the round as it stood before stage one and what
  a revert restores. The snapshot's own pardons are attendance's value, and are left unread.
  *Rejected:* a second copy kept for the audit, which would hold the same rows twice.
- **Pardons are read through the hook** (`recorded_pardons_on`, "Attendance, through
  `AttendanceAfterReview`"), on the save's connection, as the round carries them: a report
  approval reads them after its writes, and an approved amendment twice, before its save
  rewrites them and after. What is staged is not what is recorded: with attendance off none
  staged is written.
- **A driver's results are compared by the account they use now** (`changed_lines`), so that a
  change of account alone is no change of result.

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts". What each of results' timed events does
when missed is the results specification's [RES-SUB-009, RES-OUT-048, RES-CHG-034, RES-AMD-062] and
the core specification's [COR-RST-014].

### The round's `results` job

Results answers each round's `results` job as a lead (`round_start.submission_lead`, at the
round's own moment), and core arms it (`RoundJobs.arm_leads`, `core.md`, "Core's own timed events")
with no lateness limit, so a job whose moment passes while the bot is
down fires once it is back. Its handler, which the wiring registers, is `ask_round_start`
(`results/services/submission/round_start.py`), and results' start-up catch-up calls the same
function, so a job run on time and one caught up take one path. It reads the round again and asks
`results.submission.open` only for a round still to be run whose opening is not already in hand, so
the late job and the catch-up, in either order, ask once
(`test_the_late_job_and_the_catch_up_both_firing_open_the_round_once`).

**For a round already open it asks the new lineup instead.** A round moved ahead after it started
has this job armed again at its new moment, and core finds it owed a lineup once that moment has
come (`lineup_owed_on`); the handler then asks `results.submission.lineup`, while a session is
still to be entered, unless one taking a lineup is in hand; a saved session's restore, of the same
kind, does not count.
It is a change of its own because the opening is not run twice. A round opened early by
`/test-mode advance` recorded its moment as it opened, so its own timer finds nothing owed. The
test-mode rule below does not reach an open round, which the advance refuses; with weather off under
test mode this job is not armed at all, so there a restart alone takes the new lineup.

**A round called off keeps this timer** (core's `RoundJobs.kept_kinds`, marked by results' wiring),
and its handler asks `results.round.cancelled_notice` in place of the opening, under the same
test-mode rule: a start before the bot came up, under test mode, is left to advance. The notes are a
change of their own, on the league lane and keyed by round, and not a branch of the opening, which
cannot be discarded, whereas a notice should be. The change's check drops it once the round is not
called off, its division is cancelled, its season is completed or cancelled, results is off, or a
note of the round is recorded. Where the start has passed at the cancellation, the cancellation
plans the same two notes at once, since no timer of the start is left to post them, and advance
finds them recorded (`pending_steps`' `with_notes`). When advance offers the step is the core
specification's "Test mode"; `pending_steps` reads it from the notes recorded and the division's two
channels (`_with_a_note_channel`), because a note never posted leaves no record, and without the
channels a division with neither would be offered the step on every advance and hold up the rounds
behind it.

**Results answers the submission for every round, whatever its switch,** on the leads read and on
the round armed again, since it is the round's one way off Not run and its handler moves a round on
where results is off. Two of the lead's marks are set: that an amendment
runs it at once where the round's moment passed while the round was still Not run, and that test
mode leaves it to `/test-mode advance` where core's rule says so (`results_left_to_advance`).
Results signs its kind up with core's round jobs with no advance phase, so that the pending read
leaves it out and phase 4 stays read from the round's state.

**The opening's check judges the round still due as it comes up to run**: its start passed by the
queue's clock, and the round still to be run. An amendment or a cancellation of the round in hand
ahead of the opening then decides it, and a refused one leaves the opening to run: nothing holds the
opening back for such a change (`ask_round_start`'s docstring;
`test_a_round_whose_amendment_stopped_across_the_restart_moves_its_start_ahead_is_not_opened`).

**Under test mode a start that passed before the bot came up is left to `/test-mode advance`.**
`bot.came_up_at`, set once by the builder, is handed both to the job's handler and to the catch-up,
so the two judge "before the bot came up" by one value (`ask_round_start`'s docstring;
`test_under_test_mode_a_missed_round_start_is_left_to_the_advance`). `/test-mode advance` runs
`submission_changes.advance_step`, registered on `advance_steps` beside the job's handler.

### The amendment sweep

The amendment sweep is a standing sweep [ARC-TIM-012]: an `IntervalTrigger` every
`AMENDMENT_SWEEP_MINUTES`, armed with no lateness limit by `schedule_amendment_sweep`
(`amendment_writes`, a plain function handed the scheduler, which arms it through `arm_every`),
whose handler, `amendment_writes.sweep_expired_amendments`, reads every amendment's deadline against
the `now` it is handed and asks `results.amend.lapse` for each past it. **It is a sweep and not one
timer per amendment** because an amendment is left abandoned by no event the bot sees, and it is an
interval job rather than one that re-arms itself because a sweep that raised would then be the last
(`schedule_amendment_sweep`'s docstring;
`test_the_sweep_is_re_armed_by_the_scheduler_not_by_its_own_callback`). A lapse is not due while a
stage of the amendment is in hand, stopped included, so the next run asks again.

It is armed in results' start-up turn (`arm_amendment_sweep`) and by the switch-on's `After` step,
and removed by the switch-off's `disarm_sweep`, which calls `cancel_amendment_sweep` handed
through results' wiring, as a switch-off undoes what the switch-on set up
(`results_off_change`'s docstring; `test_turning_results_off_removes_the_amendment_sweep`). The
pack keeps the sweep because results' subscriber of `bot_packed` hands back its id
(`AMENDMENT_SWEEP_JOB_ID`), so `/bot init` on the next server need not arm it again
(`test_pack_clears_the_scheduled_work_but_the_portrait_refresh_and_the_amendment_sweep`).

### The lapse and the lock's clear

Two one-off timers [ARC-TIM-013], each armed through `SchedulerService.arm_once` by a job of its own
after the save of the row it is keyed to:

- **`amend_lapse`**, keyed by the amendment and the moment its prompt appeared, so a timer whose
  prompt a later one replaced finds itself stale. `amend_lapse_timer` reads the row again and asks
  `results.amend.lapse`, or nothing. Armed with no lateness limit, one missed while the bot was
  down fires as it starts, and asks nothing where nothing is due.
- **`review_lock_clear`**, keyed by the warning's message id. `lock_clear_timer` reads
  `review_lock_warnings` again and asks `results.review.lock.clear`, or nothing where the row is
  gone, a missed one firing as the bot starts, as the lapse's does. The clear is a change of its own
  because the warning's life is the timer's, not the lock's (`review_lock_change`'s docstring).

### Results' start-up turn

`start_up_steps` names results' four steps, run in results' turn of the start-up sweep while
results is on (`core.md`, "Start-up"):

1. **amendment sweep**, which arms the sweep;
2. **orphaned amend channels** (`recover_orphaned_amend_channels`), which asks the lapse of every
   amendment a previous process left open;
3. **orphaned submission channels** (`recover_orphaned_submission_channels`), which hands each open
   submission to `review_recovery.recover_review`, which asks `results.submission.replace_channel`
   for one whose channel is gone; where that says a submission is no review, the step asks
   `results.submission.restart`;
4. **missed round starts** (`recover_missed_round_starts`), which hands each round of the live
   season still to be run whose start has passed, and each started round owed a new lineup
   (`rounds_owed_a_lineup`), to `ask_round_start`, which asks no lineup once every session is in.

The amendments come before the submissions so that the standings a recovered submission posts are
built from the round as it raced, and so that, wherever the restart undoes an amendment, its hold on
a returning review's tables has ended by the time that review's opening judges it; one that goes on,
with a stage, a paste or a choice in hand [RES-RST-012, RES-RST-013], still holds them back
[RES-RST-016]. The missed starts come last so that a round one of the recoveries asked open again is
left to that opening (the comments in `start_up_steps`;
`test_the_builder_orders_the_start_up_steps`). Each recovery asks the queue and posts nothing
itself; `recover_review` leaves a round whose review or submission a change is carrying out to it,
save one, neither final nor cancelled, whose channel is gone, whose replacement is asked whatever
else of it is in hand unless a replacement of that channel already is, and reads
`queue_records.ever_asked` as the durable mark that a last paste finished (its module docstring). A
request for the review that an ended resubmission left behind, not yet started, is not counted as
one in hand, here or by a channel's replacement (`resubmission_failure.review_openings_on`): its
check will drop it, so counting it would leave the round with no working prompt. A round that waits
is judged before that mark: it is left as it is, `results.review.wait` asked only where the row
names no message [RES-RST-004].

**A failed recovery reports once** [ARC-TIM-022]. The step raises one `RecoveryFailed` carrying
`rounds_called`, each as core names it (`RoundsFailed`, `framework/models/recovery.py`), for the
sweep's line to name (`test_a_round_that_cannot_be_recovered_is_reported_and_the_others_still_are`).

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord", which lays out the four handlers. Every post
results makes is a job of a change, and every function that posts carries `posts_in_a_job`.

| Post | Kind | Channel | May mention | Found again by | The switch-off |
|---|---|---|---|---|---|
| A session's results table, or its "cancelled" line | standing post | the division's results channel | as text, the drivers it names; as a picture, nobody | `session_results_posts`, with the channel it was posted in, saved in the job's `record` (`_record_session_post`) | takes it down, from the channel it was posted in |
| A round's standings | standing post | the division's standings channel | as for a table | `round_standings_posts`, with each championship's channel, saved in the job's `record` (`set_standings_message_id_on`) | takes it down, from the channel it was posted in |
| The opening and final classifications | standing post | the division's standings channel | as for a table | `classification_posts`, with each championship's channel, written in the record that marks the posting done; where a posting fails part-way, the job keeps what was already posted for the other championship and any message of the refused one that could not be taken down, and its next try removes them | takes the opening one down, from the channel it was posted in; a final classification belongs to a completed season, which the switch-off never reads |
| A verdict | notice | the division's verdicts channel | the driver it names, and no role (`_VERDICT_MENTIONS`) | `penalty_records` or `appeal_records`, announcement columns, every message of it, saved in the job's `record` (`verdict_store.record_announcement`) | takes every message down |
| The heading over a round's verdicts | notice, through `send_notice`, its picture drawn by `ImageDrawing.draw_banner` | the verdicts channel | — | `verdict_banner_messages`, saved in the job's `record` | takes it down, but where it heads a sanction card |
| An attendance sanction card | notice | the verdicts channel | the driver it names | kept in no table; the job's result alone, for its next try to remove or a Discard to name; the round's banner above it is marked `heads_sanctions`, where one heads it, and none where the heading raised for it was discarded (which banner: [RES-VER-009, RES-AMD-084, RES-VER-026]; `_sanction_heading_on` holds the cases, and `_round_banner_stands_last_on` judges whether the round's banner stands last) | leaves it, as attendance's |
| The called-off note | notice, silent, through core's `post_cancellation_message` | the division's results channel, and the standings channel for a round's second note | nobody | `called_off_notes`, saved in the job's `record` (`record_note_on`), one row for each channel | takes both down |
| The line told where a reply, or a refusal, went with its channel | notice, a follow-on `channel.tell` of the framework's queue | the interaction channel | nobody (the presser, or a refused amendment's opener, is named, not pinged) | not kept | leaves it |
| The batch notice (not posted where its channel is gone) | notice | the submission or amendment channel | nobody | the job's result, read by `delete_batch_notice` | goes with the channel |
| A submission or amendment channel | bot-owned channel | beside the interaction channel | — | `round_submission_channels.channel_id`, `round_amend_channels.channel_id`, saved in the job's `record` | takes it down |
| The submission's opening line | in a bot-owned channel | the submission channel | the manager role | the job's result | goes with the channel |
| The locked channel's warning | in a bot-owned channel | the submission channel | the member who typed | `review_lock_warnings` | goes with the channel |
| The message saying that a round waits | in a bot-owned channel | the submission channel | nobody | `waiting_message_id`, saved in the job's `record` (`_record_waiting`) | goes with the channel |
| A prompt, an acknowledgement, a refusal, the resubmission's announcement | in a bot-owned channel | the dialogue's channel | nobody | the job's result; the announcement on `resubmit_prompt_message_id`; an amendment's prompt's moment on `prompt_posted_at`, which its lapse timer reads | goes with the channel |
| The review's prompt, the appeals prompt, the approval question | in a bot-owned channel | the submission channel | nobody | `prompt_message_ids`, `appeals_prompt_message_ids`, `approval_message_ids`, each the list of every part in the order posted, and the column without the *s* the part carrying the buttons; an amendment's are held on the review in memory and in the payloads that take them down | goes with the channel |
| A log line | log line | the log channel | nobody, the router wrapping its mentions | the change's lines, saved with its step | — |

Which of results' posts the switch-off takes down is the results specification's switch-off rule
[RES-MOD-020], and each it takes down has its id kept [ARC-PST-006].
`results_purge_service.erase_season_on` reads every id first, from the rows the same save then
erases, and hands one take-down item to each `take_down` job (its docstring). The one case left
standing, and why, is that module's docstring's.

**Who a table may notify.** A table written out as text notifies the drivers it names and no role
(`_TABLE_MENTIONS`), and a table drawn as a picture carries no mention text, so it notifies nobody.
A verdict notifies the driver it names, whether drawn or written [RES-VER-006]. Every prompt in a
submission or amendment channel mentions nobody; a dialogue line mentions only the roles and members
its payload names (`submission_steps.post_step`).

**A private panel of results' is a `OneShotView`** (`framework.md`, "A private panel that offers one
decision"): config remove's confirmation and the points amendment's review (both
`AskOnConfirmView`s), and the rounds amend session picker, which offers a choice of sessions and
Continue and so stays a `OneShotView`. Each is handed the cog's queue and router. The base writes a
lapse through the router it was handed and notes the panel open and ended through the queue; a
cancel is recorded by `ConfirmOrKeepView`'s `_record_cancel`, or by the picker's own handler, so a
lapse is recorded wherever the command that opened it is. No panel keeps a take-down of its own: an
edit Discord refuses leaves the outcome standing and the base writes one line to the log channel.
Each names what it is about: the config removal's the configuration, the amend review's the season,
the session picker's the round. The picker stops on a Cancel, a lapse and a replacement as on a
Continue, with its ticked sessions standing, so its command goes on only where Continue set
`continued`. *Rejected:* going on wherever sessions are ticked and nothing says cancelled, which
starts the amendment from a picker a newer one replaced.

### Posting and reposting a batch

A republication is a run of jobs planned by `review_posting` (`plan_posts`, `plan_division_posts`):
one for each session's table and one for each round's standings, each followed by a `delete_message`
job for the messages it replaces in each channel, bracketed by the batch notice's pair of jobs. Its module
docstring holds the shape:

- **A replacement is posted before what it replaces is deleted** [ARC-CHG-020]. *Rejected:* deleting
  the old message before posting the new one, which leaves the channel empty where Discord refuses
  the post (`review_posting`'s docstring;
  `test_a_replacement_is_posted_before_the_old_message_is_deleted`).
- **A post's ids** are saved in the job's `record` [ARC-CHG-018].
- **The job reads its channel when it runs** [ARC-PST-015].
- **A division is rebuilt whole and in round order**, a repost landing at the bottom of a
  channel (`plan_division_posts`'s docstring); where the league keeps only the latest round's
  standings, whole means every round's results and the latest raced round's standings alone. A
  round still awaiting its results is passed over [RES-SUB-062]: `plan_division_posts` plans
  nothing for it, and neither it nor `final_round_on` counts it as the latest raced.
- **Where only the latest round's standings are kept, the planners plan one standings job**, for
  the latest raced round, wherever a round's own or a later round's would have been planned.
  `plan_posts` reads it through `final_round_on`, the reading of "the last round with results";
  `plan_division_posts` takes the last raced round of the rounds it plans, which is the same round.
  **What it supersedes is decided when the job runs**, not when it is
  planned: `_post_standings` reads the setting and the posts then standing, and plans one
  `delete_message` after its new post for each channel holding the table's old messages or any other
  round's standings of the division or the opening classification, never for the final
  classification, which stands beside the last round's. The job carries the ids it deletes
  (`_deletes_by_channel`), and a retry deletes only those the stopped try left. A reading at planning could be stale by the time the lane
  reaches the job, and one reading in the job serves the sync, a correction and the apply alike
  (`_superseded_standings`'s docstring). The job's result names what it superseded, and
  `_record_standings_post` clears those ids from the result alone, with no read of its own, so that
  the switch-off never reaches for a message already gone. A refused deletion stops the queue with
  the old messages standing, and a discarded one is named for deletion by hand, as any replaced
  message is [RES-OUT-034]. A withdrawn round that leaves no raced round
  plans none [RES-STA-058].
- **A cancellation plans one standings job of its own**, `REDRAW_STANDINGS` (`standings_redraw`),
  for the latest raced round of each division it tells, run by the same `_post_standings` made
  afresh: the new standings are posted and the old messages taken down after, never edited in place,
  so that a stop leaves both standing. It is planned only where a standings channel is set and that
  round has standings posted [RES-STA-069]. The job puts no
  aspect gate on whether it runs, being the module's own posting step, `_post_standings`, which
  still asks `aspect_wanted` for the picture. What a
  discard is named by is in its payload, read by core without naming results: `picture_target`, `redo`
  and, under a season's cancellation, the flag `earlier_post_stands` for the job, `division_name` and `deletion_target` for each job deleting old messages it hands
  back. `redo` is chosen when the job is planned, by the cancellation's scope and the season's stage
  (`standings_redraw`'s docstring). A round ended as not held plans it through the same hook, and
  `end_round` drops it where the later-rounds repost it also plans already posts that round.
- **Where no round is raced, the cancellation plans the opening classification's job instead**,
  `REDRAW_OPENING_STANDINGS`, where one stands recorded with a message
  [RES-STA-071]. It posts through `post_opening`, the function the season's approval
  posts it with, and plans the old messages' deletions after, one for each channel. It is a job of
  its own name, its payload naming no round, because a round ended as not held filters
  `REDRAW_STANDINGS` jobs by their round (`standings_redraw`'s docstring). Its payload always
  carries `earlier_post_stands`, whatever the scope (`standings_redraw`'s docstring).
- **A late review recomputes the rounds after it under "only the latest"** (`open_review`, through
  `cascade_recompute_from_round_on`): the latest round's stored standings are the ones posted, and
  a round reviewed late is not it, so they must count it before they are posted. Under "every
  round" the opening posts only the round's own standings, and the report and appeals approvals
  recompute and repost the rounds after it, so the opening does not recompute them.
- **A moved channel's posts are carried by the same plan**, `plan_division_posts` limited to the
  tables or to the standings, so that a carry posts and deletes as a sync does
  (`results.channel.carry`, under "What starts each change").

**A table too long for one message is divided by the standing-post handler** [ARC-PST-020], which
sends its messages one after another, with nothing pacing the posts but the lane, one job at a time.
**Every message's id is recorded** [ARC-PST-005], the anchor first, and a deletion takes down
exactly the messages recorded, through the shared bulk delete (`framework.md`, "Posting to Discord")
with the delete pair of the post's kind (`DELETES`) and no fetch of each message first: only a
refused delete leaves a message. *Rejected:* finding a posting's later chunks by walking forward
from its anchor, which cannot tell one posting's continuation from the next posting down
(`_delete_posting`'s docstring; `test_nothing_that_merely_follows_the_posting_is_deleted`). **A
posting is whole or absent** [ARC-PST-022]: the handler takes down the messages of a table refused
part-way, and what it could not take down is noted on the failure for the next try to remove first
(`test_a_later_message_refused_takes_down_those_already_sent_and_raises_what_discord_raised`,
`test_a_message_that_cannot_be_taken_down_is_noted_on_the_failure`). Where a picture gave way to
text, a table of the other championship already sent is noted with it
(`_produce_standings_sections`).

**The text standings are edited in place** where the new text fits in one message, the job is not
a fresh repost and the standings channel is still the one they were posted in; a shorter table
hands back the messages it no longer fills for deletion (`produce_standings`). A longer text is
posted afresh, as is one whose message is gone, and either takes down what still stands of the old
posting [RES-OUT-053]. Where the channel has moved they are posted afresh in the present one and the
old message is handed back for deletion from where it stands, as the results specification has it
[RES-OUT-028].

### Pictures and their fallbacks

The image module draws (below, "How modules and core fit together"). **A picture is tried on a job's
first try alone**; a picture Discord refuses goes out as text in the same try [RES-OUT-029], and a
job tried again after a stop posts text [ARC-PST-013]
(`test_a_post_discord_refuses_stops_the_queue_and_is_tried_again_as_text`). Where a picture cannot
be drawn, the table, the standings or the verdict goes out as text and the job returns the fault as
a line of the log channel, worded by `picture_fallback_line`, as the image specification asks
[IMG-PST-007, IMG-PST-014]. The three catch-alls that do it, in `produce_session_results`,
`produce_standings` and `_send_verdict`, are of the fifth place [ARC-ERR-019], each returning the
fault on what it hands back (`PostedTable.fault`, `SentVerdict`)
(`test_a_results_picture_that_fails_posts_the_table_as_text_and_says_why_in_the_log`,
`test_a_standings_picture_that_fails_posts_the_standings_as_text_and_says_why_in_the_log`,
`test_a_sync_s_sanction_card_whose_picture_fails_is_posted_as_text_and_says_why`).
Every job that drew a picture keeps what it said across a stop (`DrawnKept`, the framework's): its
notices, why it was not drawn and what became of its text. A job that ends with nothing to post
hands back what the log is still owed; one stopped because the earlier try's copy cannot be removed,
the heading's among them, keeps them on that stop.

**A picture's notices are the job's to frame and keep** (`framework.md`, "How a change is carried
out"). The jobs that draw a table, the standings, a verdict or a banner frame and keep theirs, and
the reply of an approval, an amendment or a sync, `/results standings sync` among them, ends with
the section that lists them (`with_image_notices`, the framework's). The changes that draw after
the reply that asked for them add the section to it (`tell_image_notices`):
`results.standings.kept_apply` and `results.channel.carry` to their setting's, and
`results.review.open` to the points button's, where a choice of configuration entered the round's
last session, to the reply of an approval whose `apply` was discarded, where the review opened again
posts the tables, and, for a round that waited, to that of the `/round cancel` or `/round amend`
that ended its wait. A round ended as not held holds no reply, and an appeals approval has by then
deleted the channel its own stood in, unless that deletion was discarded, so the notices of a round
either frees stay in the log channel alone. `results.resubmission.swap` draws nothing, and declares
the hook only so that the queue lends it the button's reply to pass on to the review
(`framework.md`, "How a change is carried out").

**Three presses delete the channel they were answered in:** the appeals approval, an amendment's
appeals stage and Cancel Amendment. Each gives its change type a `reply_taken_down` hook, which
reads the steps and, once `review_posting.channel_taken_down` finds the `delete_channel` job done,
answers with that channel's id and a line taken from what the steps' results hold; what the line
says is the results specification's [RES-REV-126, RES-AMD-060, RES-AMD-068], and the mechanism is
the framework's (`ChangeType.reply_taken_down`, `architecture.md`, "One queue"). A discarded
deletion leaves the channel standing, so the hook answers nothing and the reply is updated as for
any change. The hooks read what the steps' results hold and post nothing, so no post of results' is
made off the queue for it. A stop after the deletion leaves the reply alone, its notice going to the
log channel as any stop's does, and the change tells its line once it ends, whichever way it does
(Retry, Discard or a try of the bot's own). What follows the deletion differs by change: the appeals approval's
`close` follows it and cannot be discarded, so a stop at it ends only through Retry or one of the
bot's own tries, a restart's included; the amendment's appeals stage's `close` follows it and can be
discarded; Cancel Amendment has no job after it.

`results.amend.close`, the close of an amendment ending itself on a refusal, deletes its channel
too, and answers no press: it holds no reply, and the refusal said in the channel is what goes. Its
hook takes the line from its own payload (`told`), which `judge`'s refusal and stage one's put
there and `end_amendment` carries. The deletion is its last job, and nothing is told while the
channel stands. What the line says, and when, is the results specification's
[RES-AMD-043].

**Results' posts off the queue** are the exceptions of [ARC-PST-004] alone: its replies, the
configuration picker's edit of the message pressed (`_ConfigSelectView`), and the log lines the
router delivers.

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### The channels results keeps while it is off

`division_channels._CHANNELS` is the one table of the three channels: each one's column, its
setting, its label, its command and what the review shows where it is unset. The review's lines, the
confirmation's faults, the registry's answer and the switch-on's reader (`kept_channels`) are all
read from it, so that a channel added to it is judged by all four. `channel_uses` asks the module's
switch, which is how the channels yield while it is off. The switch-on's save clears a taken channel
through the function that sets it, audited as the setting's own change, and the reader asks
`channel_needs` as the check runs, not as the switch-on is built. `core.md`, "Core's change types",
and `architecture.md`, "Turning a module on and off", give the arrangement; core_specification.md
[COR-CHN-011, COR-REV-022], the rules, among them what the review lines of an off module show.

### The hooks results signs up to

Results declares no hook, and calls none of core's list hooks: where results ends a round as not
held or turns itself off, it hands core's writer the hook (`cancellation_notices`,
`rounds_made_final`), and the writer calls it. The hooks results joins, and what it does at each:

| Hook | Results' function | What results does |
|---|---|---|
| `starting` | `wiring.start_up_steps` | its four start-up steps (above) |
| `confirmation_refused` | `season_points_service.confirmation_refusals` | refuses a season's confirmation for its own settings |
| `cancellation_refused` | `result_submission_service.cancellation_refusal` | refuses a cancellation of a round whose submission accepted results |
| `rounds_called_off` | `result_submission_service.close_called_off_on` | closes the empty submissions of the rounds called off |
| `cancellation_notices` (twice) | `cancellation_notice.notices_on`, then `standings_redraw.redraw_on` | plans the called-off notes: a round's two at once only where its start has passed, otherwise its kept timer's change posts them; then the latest raced round's standings, or the opening classification where no round is raced, posted again, after the division's other modules' jobs and before its calendar |
| `cancellation_steps` (three times) | `review_posting.cancellation_steps`, `cancellation_notice.notify_results_steps`, `standings_redraw.redraw_steps` | defines the deletion of a submission channel, the notes' jobs (`NOTIFY_RESULTS`, `NOTIFY_STANDINGS`), and the standings' redraws (`REDRAW_STANDINGS`, `REDRAW_OPENING_STANDINGS`) with the deletion of the old messages, one `DELETE_MESSAGE` for each channel |
| `rounds_made_final` | `result_submission_service.rounds_made_final_on` | marks the drivers who raced as former drivers |
| `amendment_judged` | `review_wait.amendment_judged` | refuses an amendment of a round whose every session is in and which core would still allow |
| `division_rounds_changed` | `review_wait.wait_follow_ons_on` | hands back, inside the save that cancels a round or renumbers the division, the opening of the round now free and the messages now out of date |
| `season_approved` | `season_points_service.snapshot_configs_to_season_on` | copies the attached configurations onto the season |
| `placements_confirmed`, `placements_confirmed_steps` | `season_standings_posts.placements_confirmed_on`, `opening_steps` | plans and defines the opening classification |
| `season_completed`, `season_completed_steps` | `season_standings_posts.season_completed_on`, `final_steps` | plans and defines the final classification |
| `final_round_read` | `season_standings_posts.final_round_on` | reads a division's last round with results, passing over one still awaiting its results [RES-SUB-062] |
| `season_standing_read` | `season_standings_posts.season_standing_on` | reads a driver's standing for the season's history |
| `season_end_refused` | `amendment_writes.season_end_refusal` | refuses a season's end while a round is being amended |
| `divisions_raced_read` | `results_purge_service.divisions_raced_on` | reads the divisions a driver's accounts raced in |
| `test_mode_turned_on` | `season_points_service.seed_test_configs_on` | seeds the test configurations where the core specification's [COR-TST-009] says, whatever results' switch, through the writers `/results config` uses, and hands back the names and the audit entries as a `TestModePart` |
| `review_sections_read` | `season_points_service.review_section` | results' section of a season review |
| `division_lines_read`, `division_channel_faults_read`, `channel_uses_read`, `setting_channels_read` | `division_channels.division_lines`, `division_channel_faults`, `channel_uses`, `setting_channels` | a division's channels, read for the reviews, the channel registry (answering nothing while results is off) and the factory reset and the test-mode purge |
| `held_messages_read` | `results_purge_service.held_messages` | the ids of every post results holds, in any season and whatever the switch (tables, standings, classifications, verdicts and banners, notes, prompts, the messages saying that a round waits, points-configuration pickers, review warnings, and the amendment announcements superseded), which the test-mode purge leaves |
| `picture_channels_read` | `division_channels.picture_channels` | a division's channels for the results, standings, verdicts and verdict banner outputs asked (the verdicts and the banner share the verdicts channel), counted as pictures (needing Attach Files), answering nothing while results is off |
| `fingerprint_areas_read` | `fingerprint_areas.fingerprint_areas` | results' configuration in the season's fingerprint |
| `round_leads_read` | `round_start.submission_leads` | answers the submission's lead for every round, whatever results' switch ("The round's `results` job") |
| `round_armed` | `round_start.round_armed` | answers the submission's lead for an amended round, whatever results' switch |
| `pending_steps_read` | `test_mode_steps.pending_steps` | a round's submission for `/test-mode advance`, and with results off each round not yet run's start |
| `round_progress_read` | `round_progress.round_progress` | hands, for each round, "Results" with the round's stage and, from the submission's opening, each session's state, read from `session_results` alone; before the opening the submission is the one step; with results off, each round's start alone (what a league reads is the core specification's [COR-ONG-009]) |
| `in_memory_state_cleared` | `review_state.clear_held_reviews` | the reviews held in memory |
| the six delete and pack hooks | see "The database" | — |

Results' switch is the keyed hook `ModuleService.register_switch` under `"results"`, read by
`module_switch_settings.results_enabled_on` from `results_module_config`. A hook's subscriber that
needs the switch reads it itself [ARC-MOD-013].

### Attendance, through `AttendanceAfterReview`

What a round's review asks of attendance is the protocol results declares, `AttendanceAfterReview`
(`results/services/module/attendance_hook.py`), as `architecture.md`'s "A module and one that
depends on it" designs; attendance implements it, and the builder hands it to results' change types
as `attendance`. Its writers write on the save they are handed and commit nothing, so the round's
attendance lands with the penalties and points or not at all; its posting methods raise
`StepFailedOnDiscord` for the queue to stop on. Which methods act whatever attendance's switch says
is the protocol's docstring's, and `architecture.md`'s in the same place. Through it, results reads
a not-held round's check-in (`check_in_read_on`), an amendment's snapshot of the round's pardons and
their return (`pardons_of_on`, `put_back_pardons_on`), a driver's attendance row, a division's
latest scored round, a round's recorded pardons (`recorded_pardons`, and `recorded_pardons_on` on
the save of an approval, which records them) and the drivers called to a round's check-in
(`called_to_check_in`), so that results reads and writes none of attendance's tables. The one job of
results' own that serves attendance alone, the heading over the sanction cards, asks `enabled` and
is dropped while attendance is off (`review_verdicts`' docstring).

**Results passes the subject round and places the warning; attendance judges.** A change that may
sanction hands `sanction_candidates` the round it concerns (`subject_round_id`: the round a report
approval approves, an amendment corrects, a points amendment's latest round), carried in the
`PLAN_SANCTIONS` payload by `review_verdicts`, and attendance decides who is owed and at which round
(its design file, "Whom a change sanctions"), so that no sanction rule is restated here. The warning
is asked of the hook's `sanction_warnings`, which gives the lines and none while attendance is off.
Results supplies the division's latest approved round (`latest_round_reached`, in `review_state`,
for a review; `approval_divisions_on` for the points panel), the mode (a report approval's first
pass, an amendment's last stage or a points amendment's review) and the pardons staged. It places
the lines on the review's prompt, its approval question, an amendment's appeals prompt and its appeals
approval question, and the `/results amend review` panel, and none on an amendment's report stage, which sanctions nobody
[RES-REV-028, RES-REV-080, RES-AMD-053, RES-CHG-024]. The panel, a private reply, is sent through
`chunk_message`, the view on its last part. The warning is read when the message is drawn, so it is
advisory: every change judges again when it runs.

Turning results off takes attendance with it where the league confirmed it: the builder hands
`register_change_types` attendance's switch-off as `attendance_off_on`, which `switch_off` calls on
its own connection [ARC-MOD-023]. What it gives back, with whether attendance was on, is the
follow-on attendance asks of its own switch-off (the withdrawal of its standing check-in calls,
which attendance's design file holds): `switch_off` asks it as given after the save, where cascaded
and attendance was on, and builds no kind of attendance's, so results still imports none of
attendance. Where the switch-off does not cascade, nothing of attendance's is asked.

### The dependency table and the image module

Results needs no module. Attendance needs results (`NEEDS`, `core.md`, "The dependency table"),
which is why results' switch-off offers the cascade above.

Results imports no module but image (the `results-uses-no-other-module-but-image` contract). The
image module draws results' pictures and posts none of them: the posting jobs are handed its drawing
by the builder. For a session's table and for the two standings they ask the drawing's gate whether
each template is wanted, compose what is wanted into the models the image module declares
(`results_drawing_composer`, `standings_drawing_composer`: the values worked out here, by results'
own formatter and from results' own tables) and hand them to the drawing. For a verdict and the
heading over a round's verdicts they hand it what it draws, the sanction's wording included. They
post what it hands back themselves. Results also implements its share of the image module's
`PreviewSources` (`preview_sources`: sample sessions, rows and the points its rule confers on them,
a session's results drawing, tyre compounds, standings and the sanction's wording), which the
builder joins with attendance's share and hands in. A session's table and the two standings go through the standing-post handler, and a
picture Discord refuses goes out as its text in the same try. A verdict and the heading go through
the notice handler (`send_notice`), and a picture Discord refuses stops the queue, so that the retry
posts the text. What the drawing had to report comes back as lines of the job, in every case. The
repost's check that a channel can use what it posts reads results' stated needs for the channel
(`division_channels.channel_needs`, below) and so asks the drawing whether the aspect attaches
files (`ImageDrawing.aspect_attaches_files`). A retry asks for no picture (above, "Pictures and their
fallbacks").

### What results' channels need of the bot

`division_channels.channel_needs` states it [ARC-MOD-028]; the results specification says what each
channel needs [RES-CHN-006]. The one thing the statement asks of the image module is whether a
channel's pictures could attach a file, which the drawing answers by its switches (`results`,
`standings`, and `verdicts` or `verdict_banner` for the verdicts channel, where attendance's
sanction cards go too). The confirmation's faults (`division_channel_faults`) and the repost gate
(`results_post_service.repost_channel_faults`) both read it, as does attendance's recalculation for
the verdicts channel, and so does the check of the command setting the channel
(`channel_registry_service.unusable_refusal`). They do not share a reader: the confirmation finds a
channel in the cache or by a fetch (`approval_checks.channel_presence`), where the repost and
recalculation gates read the cache alone and also refuse a channel that is not a text channel
(`results_post_service.channel_fault`). `manage_messages` is not asked: the bot deletes only its own
posts. Where it holds the permission, which it does in a round's submission and amendment channels,
which it creates with it, several messages go in one request (`framework.md`, "Posting to Discord"),
and one at a time otherwise.

### The `/results` group

| Subgroup | Class | Commands |
|---|---|---|
| `config` | `ConfigCommands` | `add`, `remove`, `session`, `fl`, `fl-plimit`, `append`, `detach`, `list`, `view`, `bulk-session`, `xml-import` |
| `amend` | `PointsAmendCommands` | `toggle`, `revert`, `session`, `fl`, `fl-plimit`, `bulk-session`, `review` |
| `reserves` | `ReservesCommands` | `toggle` |
| `standings` | `StandingsCommands` | `sync`, `keep` |
| `rounds` | `RoundsCommands` | `sync`, `amend` |
| `channel` | `ChannelCommands` | `results`, `standings`, `verdicts` |

No results command sits under a group of core's or of another module's. Results' switch is asked by
core's `/module enable` and `/module disable` by kind (`module.on:results`, `module.off:results`),
and `/test-mode advance` reaches results through the step results registers.

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures", which names each failure path and every stated
exception, results' among them.

| Starting point | Results' part |
|---|---|
| A command, button or form | the base classes and `report_failure`; no cog or view of results' has an error handler. The cog catches by name only what it turns into a refusal (`ConfigNotFoundError`, `UnicodeDecodeError`), and `points_settings.run_xml_import` an `XmlImportError`; a panel's edit that Discord refuses leaves the outcome standing and writes one line to the log channel (`framework.md`, "A private panel that offers one decision") |
| A change | its check refuses a member's request and drops the bot's where the work is no longer due; a job that fails stops its lane, with the stop notice, Retry and Discard |
| A timed job | the scheduler's job runner (`framework.md`, "Errors and failures"); the sweep catches each lapse it cannot ask, logs it on the host and goes on, so one amendment stuck stops none of the rest |
| A start-up step | `RecoveryFailed`, raised once a recovery has gone through every round, which the start-up sweep reports in one line |
| A picture | the fallback to text and its line, above |

**What a stop leaves.** Every job of a review, an approval, an amendment's stage, a sync or the
switch-off is a job like any other, and a failure stops its lane (`review_verdicts`' docstring holds
that no job of the review's announcements swallows one). The `close` of a change of a resubmission
runs after whatever was discarded before it. A step results marks undiscardable is one
whose discard would leave a round never opened, never final, without its prompt or judged by the
wrong seats, or a resubmission unrecorded: the opening's `start_round` and `create_channel`, the
new lineup's `record`, the restart's `clear`, the not-held
end's `end_round`, the three jobs of a deleted channel's replacement, the review's `close`, the
prompt change's `close`, `results.appeals.open`'s
`open` and `close`, both approvals' `close`, the resubmission's `mark`, and the `close` of a
resubmission's start, turns, configuration choice and swap (each reader says what
dropping it would leave). The results specification says what each discard leaves a league
[RES-REV-022].

**A resubmission fails on a Discard** [RES-REV-069]: of its swap, or of a request for a session. The
change that carried the job ends with a `close` that asks the review back as failed
(`resubmission_failure`). The swap's change has a check that always goes, the swap's `still_due`
judging whether its resubmission stands: a check that raises stops a change before it starts, and a
Discard then drops it whole, `close` included [COR-QUE-062], leaving the round being resubmitted
with no prompt. *Rejected:* judging it in the check; asking the return from
`ChangeType.on_discarded`, which serves members' changes only; and handing the last paste's mark to
the return, which a Cancel ahead of it drops, mark and all.

**A discarded heading, verdict, sanction card, sheet or lineup that left a message standing is
told as posted.** `review_verdicts.not_done` words those lines from what the job left
(`StepView.left_standing`) as well as from its name, so that "not posted" and "not announced" are
said in them only where nothing stands [RES-VER-030, ATT-SHT-035, ATT-SAN-047]. So every job of
the announcements keeps its messages under `new`, the heading's included, and a try that removes an
earlier one's copy takes it out of there (`standing_posts.remove_kept`)
(`test_a_review_post_sent_but_not_recorded_is_named_as_standing_once_discarded`,
`test_a_heading_a_retry_took_down_is_named_as_not_posted_once_discarded`). The tables keep their
own wording (`review_posting.not_done`).

**Refusals by name.** A change's refusals are its check's, worded where the check is written. Two
are raised inside a save and caught by name there: `StagedPointsNotApprovable`, which refuses a
points amendment's save having written nothing (`points_amendment_change`'s docstring), and
`AmendmentWouldOrphanVerdictError`, which rolls stage one back to its savepoint and ends the
amendment as a refused paste does (`amend_stage_one_change`'s docstring). A removal or a negative
sanction that would leave more time taken back than penalties, and an amendment's stage holding one,
are refused by their change's check, so nothing is saved and no lane stops [RES-REV-045,
RES-REV-047, RES-AMD-087].

**The stated exceptions** of results' are `architecture.md`'s, each with its docstring:
`amend_end_changes._names_step` (an amendment's lapse and cancel go ahead with no names),
`points_amendment_faults.approval_faults` (an attendance switch that cannot be read never refuses
an amendment), `_ConfigSelectView._put_back` (a put-back after a press already answered), and
`verdict_announcement_service.team_name_for_entry` and `team_key_for_entry` (a verdict's team that
cannot be read is left off its picture, an optional field not being worth a failed picture).
`CATCH_ALLS_ALLOWED` names them with the three picture fallbacks.

**What a restart does to interrupted work** (the core specification's [COR-RST-003], and the
results specification, say what a league sees [RES-RST-001, RES-RST-005, RES-RST-012]):

- **a change cut off** is finished by the queue from its first job not done, so an approval that
  saved finishes its posts, every verdict announced once; **a stopped job** is tried at once
  [COR-RST-004];
- **a submission channel deleted while the bot was stopped** is replaced, before anything else of
  the round is judged [RES-SUB-014, RES-REV-012, RES-RST-007, RES-RST-010];
- **a first paste cut short** is restarted (`results.submission.restart`), the sessions entered
  lost, and **a review** is put back at its stage with a fresh prompt (`recover_review`), tables
  not all posted going out with it [RES-RST-016];
- **what a review staged** is lost with the memory that held it (above, "What a restart loses");
- **a resubmission** is ended by the review's opening, the round's results standing;
- **an amendment** is lapsed, the round put back where stage one had written;
- **a round's start that passed** is opened late (above), save under test mode, and a postponed
  round's lineup still owed is taken, under test mode too;
- **the configuration picker, Cancel Amendment and the resubmission's Cancel** are not registered
  at start-up; the work they belong to is ended or restarted by the recoveries above. No view of the
  review is registered at start-up either: every button an old prompt left is answered by the
  framework's fallback. The review's put-back also deletes the old approval message
  (`withdraw_approval`, planned after the old prompt's deletion, from `old_approval_id`), since it
  speaks for what was staged before the restart, which is lost, and the appeals review's put-back
  the appeals approval question its row names.

**A points-configuration picker is a recorded post, and closes once what it offers is gone.** What a
league sees is the results specification's [RES-SUB-039, RES-REV-068]; this is the mechanism. A
first submission's and a resubmission's picker is recorded in `config_choices` with its post
(`POST_CONFIG_CHOICE`'s `record`), so that the jobs which end its purpose can find it; an
amendment's is not, its channel and its five-minute lapse ending it. The entry of a session
(`save_session`, `save_draft`, a `CANCELLED` paste included) closes every other picker of that
session with `take_down_choice`, an `EDIT` job of the round's lane; the pressed picker's row is
dropped and its message left to the press's own edit. A resubmission's end (Cancel, a failure or a restart; the
swap has none standing) comes back through `results.review.open`, whose opening plans
`take_down_choice` for each of the round's resubmission pickers beside `take_down_cancel`. That
opening reads the rows once, so a resubmission's picker is not posted once the resubmission has
ended (its post's `still_due`). One narrow race is left: a picker whose post is already under way
when the opening reads the rows lands after it, and its record is dropped (the post's `still_due`
asked again as the record is saved), so it stands untracked with live buttons. A press on it is
refused by the choice's check, which refuses any resubmission picker not recorded under the
resubmission in hand (`round_submission_channels.resubmission_change`, the change that started it),
so its paste cannot be entered into a later resubmission. The same holds for a picker whose
take-down a league admin discarded, which keeps the record of the resubmission it was posted in.
A resubmission ends by its swap, a Cancel, a failure, a restart or the deletion of its channel
[RES-REV-013], and the swap, a Cancel's request and a failure's each name the resubmission they were
asked for, so that one left waiting never acts on a later one of the round (`resubmission_failure`).
A request for the review carries that name in its key too, so that one left waiting refuses no
Cancel on the next as a repeat of itself. Each take-down is due only while its row stands, so no
picker is edited twice, a picker or channel already gone completes it, and an edit Discord refuses
stops the lane. A press on a picker whose session is entered is refused by the choice's check,
before the picker's edit, so the picker is never edited to "Config selected" for a choice that
cannot be saved; a press that passed the check and is caught by an entry made before the queue took
it closes its picker in place, since its buttons would offer a choice that can only be refused. A
round's rows are dropped as its submission is opened, closed, forgotten or moved to another channel,
by the same function of `submission_store`, and a deleted round's and a pack's with the
submission's, so none outlives its channel or blocks its round's deletion (no cascade
[ARC-DAT-020]). A first submission's pickers get no start-up take-down: a restart deletes that
channel and with it the pickers.

---

## Constraints a later reader might tune away

Each is stated where it lives and pinned by the test named.

| Constraint | Stated in | Pinned by |
|---|---|---|
| Scoring compares every row for the fastest lap, the posted holder skips the disqualified and non-starters | `track_fastest_lap_holder_id`'s docstring, beside `fastest_lap`'s module docstring | `test_a_disqualified_drivers_lowest_lap_does_not_pass_the_bonus_on` (scoring), `test_the_holder_is_marked_whether_or_not_it_scored` (its disqualified-driver case, the posted holder) |
| A fastest lap drivers share has no holder unless an `FL:` line names one: the comparison never picks among them, whatever order the rows come in [RES-PAS-054, RES-OUT-006] | `fastest_lap_setter`'s, `shared_fastest_lap_fault`'s and `track_fastest_lap_holder_id`'s docstrings | `test_a_lowest_lap_two_drivers_share_has_no_holder`, `test_a_shared_fastest_lap_with_no_fl_line_is_refused`, `test_nobody_holds_a_next_fastest_lap_that_drivers_share` (the posted holder) |
| No mistake in a results paste ends its checking: a check waits only where it would report a mistake that is not there, the `FL:` line's "not in the results" and a shared fastest lap among them [RES-PAS-059, RES-PAS-061, RES-PAS-065, RES-PAS-070] | `validate_submission_block`'s, `fl_override_fault`'s and `shared_fastest_lap_fault`'s docstrings | `test_a_badly_written_row_hides_no_mistake_of_the_others`, `test_a_repeated_driver_hides_nothing_and_counts_once_in_their_team`, `test_a_missing_position_holds_back_only_the_order`, `test_a_wrong_order_is_given_beside_a_seat_mistake`, `test_the_fl_line_s_mistake_is_listed_last_among_the_others` (its unreadable-row cases), `test_a_shared_fastest_lap_names_every_driver_who_shares_it` (its unreadable-line case) |
| A paste is judged by the lineup its round started with, never by the seats held now | `_build_division_validation_data`'s docstring | `test_a_first_submission_accepts_a_driver_seated_as_the_round_started`, `test_a_first_submission_refuses_what_the_round_s_lineup_does_not_hold`, `test_an_amendment_accepts_a_driver_seated_as_the_round_started` |
| The lineup is saved with the round's start, and an opening run again by a restart records nothing | the comment in `submission_open_change`'s `start_round` | `test_starting_a_round_records_its_lineup_in_the_same_save`, `test_a_start_run_again_by_a_restart_leaves_the_first_lineup_alone` |
| A replacement is posted before the message it replaces is deleted | `review_posting`'s docstring | `test_a_replacement_is_posted_before_the_old_message_is_deleted` |
| An approval question is refused while a penalty or a correction is staged on its stage, a staged pardon holding neither back, and the check is asked again as the change comes up to run, so neither question lists a staged penalty or correction [RES-REV-072, RES-REV-115] | `review_confirm_change`'s docstring | `test_a_confirm_queued_behind_a_staging_is_refused_in_its_turn` |
| Switching results on or off upserts the switch's column and never replaces the row, which also holds the standings setting | `results_settings_store`'s docstrings | `test_turning_results_off_and_on_keeps_the_standings_kept_setting` |
| Under "only the latest" the standings post decides what it supersedes when it runs, takes it down after its own post and clears its ids from its result alone, and never takes the final classification | `review_posting`'s `_superseded_standings` and `_record_standings_post` | `test_with_only_the_latest_kept_a_round_s_standings_replace_the_previous_round_s`, `test_with_only_the_latest_kept_the_final_classification_is_left_standing` |
| The standings apply leaves a division with an amendment open to its rebuild | `standings_kept_apply`'s docstring | `test_a_division_with_an_amendment_open_is_left_to_its_rebuild_and_the_log_says_so` |
| A session's posting is kept on its own row, never on its `session_results` row, so a resubmission leaves it standing | `results_post_store`'s docstring, the baseline's comment on `session_results_posts` | `test_a_resubmission_leaves_where_each_table_stands_untouched` |
| A round's standings posting is kept on its own row, never on a snapshot | `set_standings_message_id_on`, `_drop_superseded_driver_rows` | `test_a_recomputation_that_reorders_a_round_leaves_its_standings_posting_found` |
| A posting's messages are the ids recorded; nothing that follows it is deleted | `_delete_posting` | `test_nothing_that_merely_follows_the_posting_is_deleted` |
| The opening re-judges the round as it comes up to run; nothing holds it back | `ask_round_start`, `submission_changes`' docstring | `test_a_round_whose_amendment_stopped_across_the_restart_moves_its_start_ahead_is_not_opened`, `test_the_late_job_and_the_catch_up_both_firing_open_the_round_once` |
| Under test mode a start that passed before the bot came up is left to the advance | `ask_round_start` | `test_under_test_mode_a_missed_round_start_is_left_to_the_advance` |
| The amendment sweep is a standing interval job, not a timer per amendment nor one that re-arms itself | `amendment_writes.schedule_amendment_sweep` | `test_the_sweep_is_re_armed_by_the_scheduler_not_by_its_own_callback` |
| Turning results off removes the sweep turning it on arms | `results_off_change`'s docstring | `test_turning_results_off_removes_the_amendment_sweep` |
| Amendments are recovered before submissions, and missed starts after both | the comments in `wiring.start_up_steps` | `test_the_builder_orders_the_start_up_steps`, `test_a_restart_brings_a_review_back_while_another_round_is_amended` |
| Another round's amendment holds a returning review's tables back as judged in the opening's save, never as the bot's request is asked [RES-REV-133, RES-RST-016] | `review_open_change`'s module docstring and the comments in its `check` and `open` | `test_a_restart_brings_a_review_back_while_another_round_is_amended`, `test_tables_held_back_by_an_amendment_are_posted_once_it_has_ended` |
| A failed recovery stops none of the other rounds and is reported once | `recover_orphaned_submission_channels`, `RecoveryFailed` | `test_a_round_that_cannot_be_recovered_is_reported_and_the_others_still_are` |
| A staging against a prompt a restart replaced is no longer due, and stages nothing | `review_stage_change`'s docstring | `test_a_staging_against_a_replaced_prompt_is_not_due` |
| A removal is measured, and a negative sanction measured again, as the staging's turn comes, on the list the stage works on alone [RES-REV-045, RES-REV-047] | `review_stage_change`'s docstring | `test_a_removal_that_would_leave_more_taken_back_than_penalties_is_refused`, `test_a_removal_that_leaves_no_more_taken_back_than_penalties_is_carried_out`, `test_a_removal_is_measured_again_when_its_turn_comes`, `test_a_negative_sanction_is_measured_again_when_its_turn_comes` |
| An amendment's stage is measured as it is approved, whether or not anything in it was touched [RES-AMD-087] | `amendment_stage_changes`' docstring | `test_a_stage_is_not_approved_while_a_driver_has_more_taken_back_than_penalties` |
| An approval's writes are one save | `report_approval_change`'s and `points_amendment_change`'s docstrings | `test_penalties_and_attendance_are_saved_in_one_save`, `test_the_points_rescoring_standings_and_attendance_are_saved_in_one_save` |
| A deleted channel's replacement judges the round's stage as it runs | `channel_replacement`'s docstring | `test_a_reports_approval_waiting_ahead_finishes_and_its_appeals_stand_in_the_fresh_channel`, `test_an_appeals_approval_waiting_ahead_ends_the_round_and_no_channel_is_created` |
| A change on the lane of a channel the row no longer names refuses no Approve and keeps no restart from putting the review back | `staging_in_hand`'s and `review_recovery`'s docstrings | `test_a_staging_stopped_in_the_deleted_channel_does_not_refuse_approve_in_the_fresh_one`, `test_a_job_left_stopped_in_a_deleted_channel_never_keeps_the_review_from_coming_back` |
| A retry posts text, the picture tried on the first try alone | `review_posting`'s docstring | `test_a_post_discord_refuses_stops_the_queue_and_is_tried_again_as_text` |
| A verdict notifies its driver and no group | `_VERDICT_MENTIONS` | `test_the_textual_verdict_notifies_drivers_and_no_group` |
| An approval that applies attendance (stage one, an amendment's rebuild, a points amendment) posts its tables after its sheet and sanctions, and after its verdicts where it has any, so that the tables draw the seats as the sanctions leave them | `report_approval_change`'s, `amendment_stage_changes`' and `points_amendment_change`'s docstrings; [RES-REV-096, RES-AMD-077, RES-CHG-058] | `test_an_approval_posts_its_tables_after_its_verdicts_and_the_sanctions_they_trigger`, `test_the_rebuild_goes_in_the_order_a_league_reads_it`, `test_every_division_s_sheet_and_sanctions_go_before_any_repost_at_its_latest_approved_round` |
| Whether a round's banner stands last is judged from the recorded banners' message ids, never by asking Discord | `_round_banner_stands_last_on`'s docstring | `test_a_round_s_banner_stands_last_only_where_no_later_banner_stands_in_its_channel` |
| A sanction card marks the banner over it, which is then never taken down | the baseline's comment on `verdict_banner_messages` | `test_a_sanction_card_marks_exactly_its_banner`, `test_a_banner_heading_a_sanction_card_is_kept`, `test_a_banner_over_a_sanction_card_stays` |
| The picker claims a choice before its edit and releases it once the message is put back | `_ConfigSelectView`'s docstring | `test_the_picker_s_claim_is_held_until_it_is_put_back` |
| A press caught by the entry of its session closes its picker in place instead of putting its buttons back | `_ConfigSelectView`'s docstring; [RES-SUB-041] | `test_a_press_caught_by_the_entry_closes_its_picker` |
| A review form's driver list reads the server's member cache and never fetches a member, so the form is sent within the press's three seconds | `review_driver_choices`' docstring | `test_a_driver_the_member_cache_lacks_is_shown_by_user_id_and_never_fetched` |
| An amendment names its sessions as the round does, through `format_session_label` (wrapped by `label_of` or by `session_label`) wherever it speaks, never by the stored code | `label_of`'s docstring | `test_an_amendment_put_back_at_a_restart_is_recorded_as_a_lapse` |
| `/results rounds amend`'s session suggestions carry the round's own name as their value, mapped back through the round's format, so that a stored code names no session; the refusal itself is the results specification's [RES-AMD-008] | `_amend_session_autocomplete`'s and `session_named`'s docstrings | the stored-code cases of `test_a_session_option_that_names_no_session_is_refused` |
| `/results`' subgroups are imported in the order a league sees them | the comment in `results_cog.py` | `test_the_results_subgroups_are_sent_in_their_listed_order` |
| An approved amendment reads its snapshot and the round's pardons before it drops the one and rewrites the other [RES-LOG-014] | the comments in `amendment_stage_changes`' `apply_appeals` | `test_an_approved_amendment_is_audited_with_the_results_before_and_after` |
| A pardon not written is not audited as granted: the approval records what the round carries | the comment in `report_approval_change`'s `apply` | `test_pardons_not_written_with_attendance_off_are_not_audited` |
| The resubmission swap's check always goes, and its `still_due` judges whether the resubmission stands | `resubmission_swap_change`'s docstring | `test_a_swap_that_cannot_read_its_round_brings_the_review_back_once_discarded` |
| A change of account is no change of result | `results_record.changed_lines`' docstring | `test_a_driver_who_changed_account_is_no_change` |
| An approval of a points amendment installs only what its panel listed | `points_amendment_change`'s docstring | `test_the_press_is_refused_at_once_in_today_s_words` (staged since drawn), `test_a_refusal_found_when_the_approval_runs_updates_the_reply_and_the_queue_goes_on` |
| `/results amend review` asks for an approval in hand once its panel is drawn, ahead of the amendment-mode refusal | `amend_review`'s docstring | `test_an_approval_pressed_while_another_review_is_drawn_refuses_that_review` (once drawn), `test_a_review_run_while_the_approval_is_in_hand_is_refused_naming_its_job` (ahead of the mode's) |
| The session picker's command goes on only on Continue | `_AmendSessionsView`'s docstring | `test_a_replaced_session_picker_starts_no_amendment_even_with_sessions_ticked` |
