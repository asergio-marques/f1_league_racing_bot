# Weather — why the code is shaped as it is

This file says how the weather module's code is laid out and why: its tables and the columns it
keeps on core's, its services, its changes on the queue, its timed work and start-up, what it posts,
how it meets core and the image module, how it fails, and the constraints a later reader might tune
away. Every path is under `src/leaguebot/` unless it says otherwise.

It cites the rules it rests on rather than restating them, and is corrected at close-out where it
and the code part (CLAUDE.md, the `docs/design/` row): what binds every module is
`architecture.md`'s, core's side of a seam is `core.md`'s, and what a league sees is the weather
specification's (`docs/specs/weather_module_specification.md`), cited by its rules' IDs.

---

## The database

Answers to `architecture.md`, "The database".

### Weather's tables

Weather owns three tables (`TABLE_OWNER` in `tools/lint/tables.py`), all declared in
`framework/db/migrations/001_baseline.sql`.

| Table | One row is | Held to it by |
|---|---|---|
| `phase_results` | one draw of one phase (1 to 3) of one round: the inputs and the outputs as a JSON `payload`, its `status` and when it was made | `CHECK` on the phase number and on the status; a partial unique index on `(round_id, phase_number)` where the status is `ACTIVE` |
| `forecast_messages` | one standing post of one kind (a forecast of phase 1 to 3, a mystery round's notice as 0, the invalidation notice as 4) of one round of one division: the id of its last message, the id of every message it was posted in (`message_ids`), and the channel it was posted in (`channel_id`) | a unique index on `(round_id, division_id, phase_number)` (`uq_forecast_messages_round_div_phase`), `CHECK` on `phase_number`, which a test ties to `CLEAN_UP_PHASES` |
| `weather_pipeline_config` | the league's three horizons (`phase_1_days`, `phase_2_days`, `phase_3_hours`) | `CHECK (id = 1)`; every value `NOT NULL` with the packaged default as its column default |

A withdrawn draw is not deleted: its row is kept as `INVALIDATED` beside the standing one, which is
why the unique index is partial. The ordering of the three horizons (a phase 1 further out than
phase 2, and phase 2 further out than phase 3) is a rule between settings, so it is judged by the
setting's check (`weather_settings`, through `deadline_refusal`), at the ask and again as the change
starts, and not by the write or the schema [ARC-DAT-016].

**The invalidation notice is recorded with the forecasts.** It is a row of `forecast_messages` of
its own kind (`INVALIDATION_NOTICE`, in `forecast_kinds`), beside the mystery round's notice, so
that every path taking a round's forecasts down covers it: the clean-up, its recovery and advance,
a cancellation, the switch-off, the test-mode flush and the season's end. *Rejected:* a table of
its own, which would need each of those paths written a second time.

**A phase's status is an enum, and the schema repeats it.** `PhaseResultStatus`
(`weather/models/forecast.py`) holds `ACTIVE` and `INVALIDATED`, and the schema carries it as a
`CHECK` [ARC-DAT-014] and a test ties the two (`test_phase_result_statuses_match_the_schema`). The
standing draw of a phase being one is the schema's too, as a key, not the service's:
`test_a_second_standing_draw_for_one_phase_is_refused`.

### Weather's own columns on core's tables

Four of core's tables carry eight columns that are weather's alone (`OWN_COLUMNS`), and core reads
none of them: what each means for a round is weather's rule.

| Column | Meaning |
|---|---|
| `rounds.phase1_done`, `phase2_done`, `phase3_done` | a draw of the phase stands: it has been drawn and not withdrawn since |
| `rounds.mystery_notice_given` | a mystery round's notice has been recorded; the notice is no forecast, so it raises no phase flag |
| `rounds.cancellation_note_given` | the note that no forecast is coming has been recorded for a round called off, which is what drops the kept Phase 1 timer when it fires |
| `sessions.phase2_slot_type` | the phase 2 draw for the session: `rain`, `mixed` or `sunny` |
| `divisions.forecast_channel_id` | the channel the division's forecasts are posted in |
| `server_configs.weather_module_enabled` | the module's switch |

Weather reads its own columns on core's tables only through functions of its own, each named in
`READS_OF_OWN_COLUMNS` (`tools/lint/database.py`), and a round, a division, a
season, a track or a round's sessions through core's readers (`round_facts_on`, `division_on`,
`get_track_by_name`, `sessions_of_round_on`). No weather service writes a core table's column that
is not its own. Weather hands the image module the forecast's words, composed, to draw the graphic
[ARC-MOD-014] (see "How modules and core fit together"). Phase 3's slots are held in the phase 3
draw's `payload` alone, so no column carries them.

**One flag says a draw stands, and another says a notice was given.** A mystery round's notice is no
forecast [WTH-CON-009, WTH-AMD-004], so it does not raise `phase1_done`: what weather says is drawn,
to the amendment's judgement, to the start-up recovery, to `/test-mode advance` and to `/season
status`, is read through `phases_drawn_on` alone, where `PhasesDrawn` holds the three phases and the
notice apart and `first_done` says whether a round's first post is done: its notice where it is a
mystery round, Phase 1 otherwise. So a mystery round changed to another type is judged by the
forecasts drawn for it, of which there are none, and its Phase 1 is still owed [WTH-MYS-013]. The
notice's flag is lowered as the notice's record is dropped (`forget_forecast_on`), so a round that
is mystery again is owed its notice again, except under the clean-up a day after the round, and a
division's or a season's cancellation (`keep_notice_given`): either takes the notice down and leaves
the flag set, as it leaves `phaseN_done`, so that the round is not read as one whose notice was
never given (`forget_forecast_on`'s docstring; [WTH-STD-009, WTH-MYS-015]). Core carries none of the
four flags.

### The switch

The module's switch is `server_configs.weather_module_enabled`. `draw_guard.weather_enabled_on`
reads it on a connection, and the reader weather registers with `ModuleService` is that function
(`wiring.register_switch`). A job's check and a draw read it themselves. Switching off is a save of
the flag and an audit entry, then an `After` step that removes the season's weather timers
(`cancel_all_weather`, in `module_switch_settings`, which asks core's `RoundJobs.cancel_live_rounds`
for the jobs of `WEATHER_JOB_KINDS` of the rounds of every season being set up or running): the flag
is read by every job's check, so a job that fires in between is dropped, which is why the removal
can follow the flag (`module_switch_settings`' docstring,
`tests/weather/test_weather_module_gate.py`).

A further `After` step, `WITHDRAW_FORECASTS`, asks the withdrawal of the forecasts and notices still
standing as a follow-on (`forecasts_withdrawn`, "The withdrawal of the standing forecasts"). It is a
change of its own [ARC-CHG-032], since a deletion Discord refuses must hold up the queue. Nothing
else would ever take them down: the switch-off removes the clean-up with the rest of the timers. The
save reads whether any forecast or notice of the live season stands (`standing_forecasts_on`,
through core's readers) so that the reply says so only where one does. What a switch-off keeps
beyond the forecasts and notices is the weather specification's [WTH-MOD-016].

The switch-on runs a step before its save, `kept_channels_check` (`core.md`, "Core's change types"),
handed `forecast_channel.kept_channels`, a reader that asks `channel_needs` of the drawing as the
check runs, so that a picture switched on meanwhile counts. The save raises the flag and, for a
forecast channel another setting took while weather was off, clears it through
`set_division_forecast_channel`, which takes `None` for that, with the audit entry of the channel's
own setting. `_LABEL` and `_COMMAND` are the one statement of how the channel is named and set
again, which the confirmation's faults and the check both use.

### Who writes each table

The store that holds every write to each table [ARC-DAT-027]; the linter reads this table and holds the
code to it.

| Table | Written by | What it writes |
|---|---|---|
| `phase_results` | `weather_draw_store` | a phase's draw, with its flag, in the draw's save; a withdrawn phase's rows set `INVALIDATED`, inside an amendment's save; a deleted round's rows |
| `forecast_messages` | `forecast_store` | a row as a post is recorded, dropped as its message is deleted, the withdrawal's deletions (`forecasts_withdrawn`) included; a deleted round's rows; every row when the bot is packed |
| `forecast_withdrawals` | `withdrawal_store` | what an amendment changed, in the amendment's save; a deleted round's row; every row when the bot is packed |
| `weather_pipeline_config` | `weather_settings_store` | one horizon, in a setting's save |
| `rounds.phase1_done`, `rounds.phase2_done`, `rounds.phase3_done` | `weather_draw_store` | raised with the phase's draw, lowered with its withdrawal |
| `rounds.mystery_notice_given` | `forecast_store` | raised in the save that goes before the notice's post; lowered as the notice's record is dropped, except under a clean-up and a division's or a season's cancellation (`forget_forecast_on` decides); the withdrawal's deletions lower it too, no notice being owed again with weather off for the season |
| `rounds.cancellation_note_given` | `forecast_store` | raised as the note is recorded, at once or at the kept timer's moment |
| `sessions.phase2_slot_type` | `weather_draw_store` | written with Phase 2's draw; cleared with its withdrawal |
| `divisions.forecast_channel_id` | `weather_settings_store` | the channel, in the setting's save; cleared at a switch-on, where another setting took the channel meanwhile |
| `server_configs.weather_module_enabled` | `weather_settings_store` | the flag, naming only it |

The connection a store is handed [ARC-DAT-005] is the queue's save for a draw, or for the record of a
post made or deleted, the amendment's for an amendment's withdrawal, the setting's for a setting's
write, and core's own for a deleted round or a pack.

### The stored copies

Weather keeps one thing twice that cannot be worked out again: **a draw's outputs.** Every phase is
a random draw, so its figures are not a function of any other row. The draw's `payload` in
`phase_results` is the record; `sessions.phase2_slot_type` holds phase 2's outputs where phase 3
reads them, and `rounds.phaseN_done` says the draw stands. It is a stored copy that cannot be
recomputed [ARC-DAT-018]. `weather_draw_store` holds the writes, and each of these calls it for the draw
and its copy in one save.

| Caller | Writes together | Pinned by |
|---|---|---|
| `draw_phase1_on` | the phase 1 result and `phase1_done` | `test_the_draw_writes_only_on_the_connection_it_is_handed`, in `tests/weather/test_phase1_draw.py` |
| `draw_phase2_on` | the phase 2 result, every session's slot type and `phase2_done` | `test_the_draw_writes_only_on_the_connection_it_is_handed`, in `tests/weather/test_phase2_draw.py` |
| `draw_phase3_on` | the phase 3 result and `phase3_done` | `test_the_draw_writes_only_on_the_connection_it_is_handed`, in `tests/weather/test_phase3_draw.py` |
| `withdraw_phases_on` | the rows invalidated, the flags lowered and, where phase 2 is withdrawn, the sessions' slot types cleared | `test_withdrawing_phases_writes_only_those_phases_on_the_connection_handed` |

The one case where the text a league reads is a copy, the forecast's words, is not stored at all: it
is composed from the stored payload when the forecast is sent ("Constraints a later reader might
tune away").

### What is deleted, and by which hook

Weather's tables link to `rounds` and `divisions` with no delete action, so every path that removes
one of those removes weather's rows first, which is what weather signs up to core's delete hooks
for.

| Hook | Function | What it does |
|---|---|---|
| `rounds_deleted` | `weather_records.rounds_deleted_on` | deletes the rounds' draws, what an amendment withdrew, and their posts, timed steps and unfinished jobs; the flags and the session columns go with the rounds and sessions core deletes |
| `bot_packed` | `weather_records.bot_packed_on` | forgets what each amendment withdrew and every forecast record; the posts are the pack's own to forget |
| `test_mode_flushed` | `forecast_changes.test_mode_flushed_on` | hands back the `flush_forecasts` job, which plans the deletion of every forecast or notice test mode posted, save those the same change has already planned to delete (see "The forecast change and its steps") |

The forecast channel is a column of `divisions`, so it goes with its division. Each hook works on
the delete's own connection [ARC-DAT-019].

### What a restart loses

Nothing the database holds. A draw, its flag, a posted forecast's ids and channel are rows. What a
restart leaves to be done is found from them by the start-up steps ("Timed work and restarts").

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out". Weather's code sits in `weather/cogs/`,
`weather/services/`, `weather/stores/`, `weather/models/` and `weather/utils/`, beside
`weather/wiring.py`. Its services are one flat folder [ARC-LAY-013].

### Services

| Service | What it owns |
|---|---|
| `forecast_changes` | the `weather.forecast` and `weather.forecast.clean_up` changes, their jobs, the timer handlers and `/test-mode advance`'s steps, the jobs weather defines for a season's end and the test-mode flush, the steps it plans in an amendment, and the words for weather's jobs left undone |
| `forecast_amendment` | weather's part of an amendment: its judgement, and its answer when the round is armed again |
| `forecast_leads` | the round's leads (`forecast_leads`), the moments they and weather's recovery and amendment rules all read (`forecast_moments`), and the kinds weather owns (`WEATHER_JOB_KINDS`) |
| `forecast_recovery` | the two start-up steps |
| `forecast_cleanup_service` | what dropping a forecast's record means for a mystery round's notice, the send of a forecast, and the plan to delete forecasts, of a round or of a set of rounds |
| `forecasts_withdrawn` | the `weather.forecasts_withdrawn` change, its kind, its follow-on and the note it posts, and the read of which forecasts and notices of the live season stand |
| `phase1_service`, `phase2_service`, `phase3_service` | the three draws |
| `mystery_notice_service` | the record of a mystery round's notice, which posts nothing |
| `draw_guard` | the one reader of a round as weather judges it, the guards a draw holds to, and the switch's reader |
| `round_phases` | weather's record of the phases a round has had drawn (`phases_drawn_on`), the slot types phase 2 drew, the phases, or a mystery round's notice, due at a moment and whether a round's first horizon is still ahead |
| `phase_withdrawal` | the withdrawal of phases inside an amendment's save |
| `forecast_channel` | the forecast channel's readers, and `set_division_forecast_channel`, which sets or clears it where that changes it |
| `weather_config_service` | the three horizons, their reading and ordering, and what a change of one decides |
| `weather_settings`, `module_switch_settings` | the two settings and the switch, as `Setting`s |
| `cancellation_notice` | the note that no forecast is coming |
| `fingerprint_areas`, `test_mode_steps`, `round_progress` | what weather hands the season's fingerprint, `/test-mode advance`, and its progress of each round for `/season status` |

Services take the database's path, a connection or the queue's clock as a parameter; none looks a
service up on the bot, and one that posts is handed the bot or reads it from its step's context.
The draws use `random` directly, so their tests patch it.

### Stores

`weather/stores/` holds every write to weather's tables and to its columns on core's:
`weather_settings_store` the switch, the deadlines and the forecast channels, `weather_draw_store` what
each phase drew and whether it is done, and `forecast_store` where each forecast and notice stands, with
whether a round's one-off notices were given.

### The cog

`weather_cog` holds the `/weather` command group: `config phase-1-deadline`, `phase-2-deadline`,
`phase-3-deadline` and `view`, and `channel`. It holds no rule, and its commands take three shapes.
The three deadline setters ask their setting's change at once and leave the switch to the change's
check. `view` checks the switch, reads the horizons and replies, asking nothing of the queue.
`channel` checks the switch, finds the division the manager named and asks the setting's change.

### The wiring and the models

`wiring.py` is weather's part of the builder [ARC-LAY-019]. The models are plain data:
`PhaseResultStatus` and `Drawn` (`forecast.py`), `WeatherPipelineConfig`, `RecoveryFailed` and
`SWITCH_KEY` (`switch.py`), the key weather's switch is read by. The utils are plain helpers:
`math_utils` makes the random draws, and `message_builder` composes a forecast's words.

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out".

### The forecast change and its steps

`weather.forecast` draws, posts and supersedes one phase's forecast, as three kinds of job of one
change, so that a stop between any two resumes where it stopped (a round called off is asked a
fourth, `notify_forecast`, which posts the cancellation note in place of the draw):

1. **`draw_forecast`**, a save: the phase is drawn and recorded, its flag set and its calculation
   line written to the log channel, in one save [WTH-LOG-001], the line naming the round as
   [WTH-LOG-002] asks: through core's own naming (`round_called_on`, read on the save's connection,
   handed to `phase_log_message` as `called`). A phase whose earlier phase has not been drawn plans
   the earlier phase first. A Phase 1 that cannot be drawn, for a round naming no circuit, a circuit
   that cannot be resolved or an impossible distribution, writes nothing but its BLOCKED line, which
   reaches the log channel as the specification says [WTH-DRW-016]. A mystery round's notice is this
   job too, with phase 0: it records `mystery_notice_given` and draws nothing.
2. **`post_forecast`**: the forecast is posted. Its record saves the message's ids and channel, and
   it plans the deletion of the forecast it supersedes, then of a standing invalidation notice,
   whichever phase or mystery round notice was posted, so that the notice stays up until what it
   promised is up. The picture, where one is due, is handed the forecast's words, composed here
   (`forecast_values`), and any reason one was due but not drawn comes back as a line of this job,
   written to the log channel (see "Posting to Discord").
3. **`delete_forecast`**: the deletion of one superseded or cleaned-up forecast or notice, the
   record dropping the row. A forecast posted in parts plans a `delete_forecast_part` job for each
   earlier part. That job is the shared standing-post delete under weather's own name and words
   (`DELETE_FORECAST_PART`, from `standing_posts.delete_replaced_step`), so that core's shared step
   names no forecast: a part a league admin discards is worded by weather, whether it was found at a
   season's end or in an amendment. The job deletes the last part itself and plans the others only
   then, so where Discord refuses it every part still stands: its kept result names them all, for a
   Discard to name each by its link.

**The test-mode flush is weather's job.** `flush_forecasts` plans a `delete_forecast` for each
forecast or notice test mode posted, so that a refusal of one stops the queue there. Weather hands
it back through `test_mode_flushed` (`test_mode_flushed_on`), so core names it nowhere (`core.md`,
"The hooks core declares"). Where core hands the hook a flag, weather puts it in the job's payload,
and the job clears nothing where test mode is already off as it comes up. Weather defines the step
for a season's end (`season_end_steps`), with its own words for it left undone.

The flush skips every forecast or notice, by its message, that the same change has already planned a
deletion for (`ctx.steps`): a season's cancellation plans the deletions of the forecasts and notices
of the divisions it tells with their cancellation notes, and one a league admin discards keeps its
record, so the flush would otherwise plan it again, stop the queue a second time for one message and
name it twice.

A phase draws once: the change is not repeatable, its key is `weather.forecast:<round>:<phase>`, and
its check drops a second ask as not due once the draw stands. The change's check and the steps'
own guards (`draw_still_due`, `post_still_due`) each judge whether the work is still due through one
function, `_not_due`, which adds the round's format and race time to `draw_guard.lapse`; the draw's
`round_if_due` judges no race time. What is dropped then, and what a dropped post leaves, is the
weather specification's [WTH-DRW-006, WTH-PST-029, WTH-PST-028]. Every moment is judged at the
queue's clock.

### The clean-up change

`weather.forecast.clean_up` plans a `delete_forecast` job for each of a round's phase 1 to 3
forecasts that stands, and for a mystery round's notice and an invalidation notice, at
`clean_up_moment`; the phases it reads are one set, `CLEAN_UP_PHASES` in `forecast_kinds`, which the
amendment, the recovery and the test-mode steps read too, so that none can leave either notice out.
Why a clean-up keeps the mystery round notice's flag is under "Weather's own columns on core's
tables". Which rounds are owed it is the weather specification's [WTH-STD-005, WTH-STD-006,
WTH-STD-007].

### The settings and the switch

The deadline setting (one setting for the three horizons), the forecast channel and the switch's two
directions are `Setting`s built by `setting_change`, which holds what every settings change does
with a value already held and with a fault. Their checks run as the command is answered and again as
the change starts. The forecast channel's setting is handed core's `channel_uses_read` hook, as
results' and attendance's are, so that it asks which job a channel already does without importing
the module that holds the answer. `channel_uses` asks weather's own switch, which is how the
forecast channel yields while weather is off; the switch-on's save clears it, if taken, through
`set_division_forecast_channel`, audited as that setting's change. `core.md`, "Core's change types", and
`architecture.md`, "Turning a module on and off", give the arrangement; core_specification.md
[COR-CHN-011], the rules.

### The withdrawal of the standing forecasts

`weather.forecasts_withdrawn` (`forecasts_withdrawn.FORECASTS_WITHDRAWN`, weather's own constant, so
the framework names no such kind) is asked as a follow-on by the switch-off's `WITHDRAW_FORECASTS`
step. It is a bot change with one opening step and two kinds of job:

1. **`plan_withdrawal`** opens its own connection and reads the live season, its divisions and each
   division's round ids through core (`live_season_on`, `season_divisions_on`,
   `division_rounds_on`), and weather's own `forecast_messages` by those round ids alone
   (`forecast_deletes_on(round_ids=...)`), so that no query joins core's tables. It plans, for each
   division with a forecast or notice standing, a note and then that division's `delete_forecast`
   jobs, which are the cancellation's (`cancellation_steps`), so a deletion reads its record and its
   channel as every other deletion does; each `delete_forecast` plans a `delete_forecast_part` for
   every earlier part of a forecast posted in parts. The switch-off's save reads the same
   `standing_forecasts_on` on its own connection, for the reply's line. What is taken is set by the
   weather specification's [WTH-MOD-017].
2. **`post_withdrawal_note`** sends the note to the division's forecast channel through the notice
   handler (`send_notice`), with its mentions and its silence stated by the caller, and keeps no id.
   It goes before any deletion of the division. A channel set and gone, or a refused send, raises
   `StepFailedOnDiscord` and stops the lane; a channel never set is answered "unset", the note is
   skipped and the division is named in the log, its forecasts and notices still being deleted.

A deletion Discord refuses stops the lane, and a Discard names the forecast or notice for deletion
by hand through `forecast_kept`, as a season's end does.

**Its steps read no switch, and that is deliberate.** The note could have carried the weather-on
guard (`still_due`) that the module's other posting jobs carry; it does not, because the change is
the switch-off's last act and tells the league that what weather leaves standing is void. The
deletions it takes from `cancellation_steps` never had that guard, so they run with weather off as
they always do. The check guards it instead: it is not due where weather is on again or no season
is live, neither of which can happen within a season, weather being unable to come on once
placements are confirmed. The docstring of `forecasts_withdrawn` states it, and the first test of
that file pins it (see "Constraints a later reader might tune away"). A change that gave these
steps the guard would drop every one of them.

The log line is written through the change's `finished_lines`, never through `post_log`, and only
where a forecast or notice stood. It carries the withdrawal as the command's own outcome, as the
weather specification has it [WTH-LOG-017], and its text is `WITHDRAWN` in `forecasts_withdrawn`.

### The steps weather plans for an amendment

`forecast_changes.amendment_steps` defines the steps an amendment plans through weather: the
deletion of a withdrawn forecast (`delete_forecast`), the notice that the forecasts no longer stand
(`notify_invalidation`), the draw of a phase now due (`rerun_phase`) and the clean-up a day after
the round (`clean_up_forecast`).

**A mystery round's notice is no forecast, in an amendment either** [WTH-CON-009, WTH-AMD-004]. The
notice's taking down is a `delete_forecast` job of phase 0, which `forecast_amendment.round_armed`
plans first. The deletion goes through the standing-post handler, and the record it closes is the
notice's, `mystery_notice_given` being lowered with its row. When the notice comes down, and what is
posted instead, is the specification's [WTH-MYS-012, WTH-MYS-013, WTH-MYS-014]. A notice owed is
given by a `rerun_phase` job of phase 0, planned after any invalidation notice, so that its post
takes that one down.

**The invalidation notice is a standing post** [WTH-AMD-032, WTH-AMD-033]. `round_armed` plans it
where a forecast was withdrawn, or where an earlier notice stands with no forecast beside it and
this amendment changed something. A record of a phase no longer drawn, left by a discarded deletion,
is no forecast beside it, and a mystery round that stays one and whose own notice is posted is
planned none. What changed is core's `changed`, kept with the save in the values stored and read
with an empty default, so an amendment stopped across an update raises nothing; weather words it
(`invalidation_message`). The job reads the round as it stands when it runs, so the notice bears the
number the round has after the amendment and promises a forecast only where one will still follow;
the round's label is handed to the message builder, `utils` importing no service. It posts through
`post_standing` and records every message and the channel with the job's mark, first removing a
copy left by a try whose record failed. A notice already standing is read before the send, and its
deletion planned after it, as one `delete_forecast_part` job for all its messages, so that a refused
post leaves the old one up.

### The cancellation notice

A round, division or season called off posts weather's note through `cancellation_notice`, a job of
its own on the queue, as the weather specification asks [WTH-CAN-001]. A channel never set is a line
saying so, naming the command that sets it; a channel set and gone, or a send Discord refuses, stops
the queue for Retry.

**A round called off keeps one weather timer, Phase 1's, and it carries the note.** Core's
cancellation removes the others (`RoundJobs.kept_kinds` is what weather marks as kept at its wiring:
`weather_p1`, which a mystery round's notice shares). Where no forecast or notice stands the note
waits for that timer: the forecast change asks `draw_guard.called_off` and, for a round it names,
plans the note in place of drawing, while the note is still due by the weather specification's
[WTH-CAN-006, WTH-CAN-009, WTH-CAN-010] (the round's `cancellation_note_given` records it given).
A note Discord refuses can stand stopped on the queue until the race has started, so its job judges
the start again on every try, in the job itself and not in its `still_due`, which the queue asks
again before it saves the record of a note already posted. The job planned here carries `until_race`;
one planned by the cancellation itself does not, a note that replaces a standing forecast being owed
however late it is retried [WTH-CAN-008]. One `/test-mode advance` asks for is judged by the race too,
unlike attendance's: weather's advance passes over a round already raced [WTH-TST-006, WTH-TST-007].
A note too late is `dropped`, so that the queue's line in the log channel does not read as though it
was posted, and is not marked given. Pinned by
`test_a_called_off_round_s_stopped_note_is_tried_again_only_until_its_race`.
The draw's guard (`draw_guard.lapse`) still refuses a cancelled round, so nothing is drawn for one.
Where a forecast or notice stands, the cancellation plans the note and the deletion of each at once,
the note first as attendance's is before the call's take-down, and the timer finds the note given.
Phases 2 and 3 and the clean-up are removed with the round's other timers.

**A division's or a season's cancellation deletes what stands for every round of each division
told.** It posts one note per division at once, in its own words, whether or not anything stands,
and plans after it a deletion for each forecast, mystery round's notice and invalidation notice
standing for any of that division's rounds (core's `division_rounds_on`, then weather's own
`forecast_deletes_on`), those raced or ended as not held included, their clean-up timer being
removed with the division's other timed work. A season's cancellation tells the divisions still
running, core calling `cancellation_notices` for those alone. A mystery round's notice deleted so
stays recorded as given (`keep_notice_given`), as under a clean-up. The kept timers of rounds called
off earlier are removed after the save (`unarm_called_off`).

**The deletions go on `cancellation_steps`** (`forecast_changes.cancellation_steps`). A season's
cancellation merges them after `season_end_steps`, so the deletion keeps season end's words
(`forecast_kept`), lest the cancellation's bare step replace the one that names a discarded
test-mode forecast. A deletion a cancellation's notices planned carries `call_target` ("forecast",
"mystery round notice" for phase 0, or "invalidation notice") and the division's name, by which
core's `not_notified` names one a league admin discards, since a discarded job may leave no result;
each part of a forecast posted in parts carries them too. For such a deletion `forecast_kept` and a
part's `not_done` give no line, so that it is named once.

### What must be all or nothing

A draw with its calculation line; a draw's flag, its payload and its session columns ("The stored
copies"); a posted forecast's row with the job's mark. Each is one save on the connection the step
is handed. The draw's is pinned by
`test_a_phase_s_draw_and_its_calculation_line_are_saved_together_before_its_forecast_is_posted`, the
copies' by the tests in "The stored copies", and the record with its mark is the queue's
[ARC-CHG-018].

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts".

### The kinds, and their arming

Weather has four kinds of timer: `weather_p1`, `weather_p2`, `weather_p3` and `cleanup`. A mystery
round's `weather_p1` is its notice and its two others do nothing. Weather answers them to core as
`RoundLead` records (`forecast_leads`, built from the league's own horizons), and core's round jobs
(`RoundJobs.arm_leads`) arm them, the clean-up alone where a round is armed for its clean-ups only.
Weather signs the kinds up with core's round jobs at build, each with the phase `/test-mode advance`
numbers it by (1, 2, 3 and 8), from the map its test-mode steps hold (`ADVANCE_KINDS`), and refuses
at build a set of kinds that is not the `WEATHER_JOB_KINDS` its switch-off cancels by, so that none
of the three can drift. **None of the four has a lateness limit** [ARC-TIM-006], so a timer missed
while the bot was down fires once it is back, as the core specification's [COR-RST-014] requires,
and the work's own check decides whether it is still due. Pinned by
`test_a_phase_timer_missed_while_down_and_asked_by_the_restart_draws_once` and
`test_a_past_dated_forecast_clean_up_armed_again_takes_down_once`.

A timer, the start-up sweep and `/test-mode advance` reach the same asks (`ask_forecast`,
`ask_forecast_clean_up`) and the same keys, so a phase asked by both is drawn once and a forecast
asked by both is taken down once. The advance alone lends `ask_forecast` the command's reply, which
the change adds its picture's notices to (`tell_image_notices`; `framework.md`, "How a change is
carried out").

### The two start-up steps

Weather's turn of the start-up sweep is two steps, named in `wiring.start_up_steps`, each a function
of `forecast_recovery` handed the database's path and the change queue, in the order they run:

1. **missed phases** (`recover_missed_phases`): each phase whose horizon passed while the bot was
   down, for a round whose race is still ahead, is asked; a mystery round's notice included
   ([WTH-RST-001]; core
   specification [COR-RST-012]);
2. **missed forecast clean-ups** (`recover_missed_forecast_clean_ups`): each forecast, mystery round
   notice or invalidation notice whose clean-up fell due is asked to come down.

The phases come before the clean-ups. What a recovery asks of the queue [ARC-TIM-021] runs once the
queue starts, and every moment it judges is read at the queue's clock [ARC-TIM-028]. Neither step
reads the switch, as the sweep passes a disabled module over [ARC-TIM-020].

The horizons are the league's own, placed by `forecast_moments` with the module's
`WeatherWindows`, which places the same leads `forecast_leads` hands core, so recovery and the
arming cannot drift apart, and read once for a recovery, not once for each
round. *Rejected:* judging a restart by the packaged 5 / 2 / 2, which would have one league see one
set of timings on an enable and another on a restart (`recover_missed_phases`' docstring). A round
is read through core's reader of the active season's rounds, and the clean-ups from weather's own
`forecast_messages` rows, each round asked of core through `round_facts_on`.

**A round that fails** [ARC-TIM-022]. The failures are raised as one `RecoveryFailed`, which the
start-up sweep reports to the log channel in one line, as the core specification's [COR-FLT-012]
requires. Weather owns its `RecoveryFailed`, as each module does its own. The error carries
`rounds_called`, each failed round named as core names it ("round 3 in **Pro**", or "a round no
longer there" where its rows are gone; `RoundsFailed`, `framework/models/recovery.py`), for the
sweep's line to name, and the host's log reads the same names in the message with the faults. A
start time that cannot be read is that round's failure, found by each step in its own way: the
missed phases from the ids `rounds_of_the_active_season` hands back apart from the live rounds, and
the clean-ups from `round_facts_on` raising for it. Each step records it, as it records any fault in
a round's ask. A database that cannot be read for the reads made before the rounds are gone through
is raised as it is. Pinned by `test_one_round_failing_its_recovery_stops_none_of_the_others`,
`test_a_round_whose_start_cannot_be_read_fails_its_missed_phases_alone` and
`test_a_round_whose_start_cannot_be_read_fails_its_recovery_alone`.

### One shared delay for the clean-up

The clean-up of a round falls when the weather specification says [WTH-STD-005], a delay
`clean_up_moment` holds once (`POST_RACE_CLEANUP_DELAY`, core's), for the forecast's clean-up and
attendance's check-in clean-up alike, and for the timer, the restart and the amendment's arming of
each, since each module builds its clean-up lead from it. Pinned for the forecast's restart step by
`test_the_forecast_clean_up_catch_up_reads_the_queue_s_clock`.

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord".

A forecast is a standing post: posted through the standing-post handler (`post_standing`),
superseded by the next phase's, and deleted through the same handler (`delete_standing`) from the
channel and message ids recorded when it was posted, whether it went as text or as a graphic. The
mystery notice and the invalidation notice are standing posts of the same kind, the invalidation
notice carrying the division's role mention and always text, as the weather specification has it
[WTH-AMD-029, WTH-AMD-030]. Two posts are notices, sent through the notice handler (`send_notice`,
the cancellation note through core's `post_cancellation_notice`), both silent and mentioning nobody.
The first is the note that a round, division or season was called off (`cancellation_notice`), as
[WTH-CAN-001] has it. The second is the switch-off's note that the division's forecasts are
withdrawn (`forecasts_withdrawn.post_withdrawal_note`), as [WTH-MOD-018, WTH-MOD-019] has it. It
goes through `send_notice` direct because it is not a cancellation notice, and
`post_cancellation_notice` is core's own part of a cancellation (`core.md`, "Posting to Discord").
Neither is edited or deleted later, so neither keeps its id. A phase's calculation and BLOCKED lines
are log lines ("The forecast change and its steps").

The handler divides a text forecast or invalidation notice too long for one message, gives back
the id of every message, and, where one is refused, takes down those it had sent [ARC-PST-020 to
022]; weather splits no text of its own.

A forecast is found again through `forecast_messages.message_ids` and `channel_id`: a forecast or
notice posted as several messages deletes every one, and one posted before the channel was recorded
is looked for in the division's present channel.

**The graphic falls back to text, and says why.** The image module draws the forecast's graphic, on
the first try alone, from the words weather hands it (`ForecastValues`, declared by image) and
reading none of weather's tables. Where `attach_forecast` returns no file, the forecast goes as
text. It hands back, with the file or without, the lines saying why a picture that was due was not
drawn; which reasons those are, and when no picture is due, the specifications say [WTH-PST-021 to
023, IMG-PST-014 to 018]. The two switches are asked first, so that nothing is read for a picture
not due. The graphic has three catch-alls [ARC-ERR-014] allows it. Two are of the place for a
graphic that rides on a post: one around its drawing, and one around reading its switch
(`ImageDrawing._weather_gate`, whose reason becomes the line's). The third, around reading the round
to name the line of a switch that could not be read, is the place for naming something in a line,
and leaves the line naming the phase, or the notice, alone. A line names the round, and its phase or
the notice, as the weather specification has it [WTH-PST-022], through `describe`. Weather hands the
notice's picture as phase 0, so its line names the notice without the round being read. The post job
puts the lines on its `StepResult`, so they reach the log channel in the save that records the post.
The render is given no bot, so a render's notices come back as those lines alone and are posted
once. A graphic Discord refuses stops the queue for Retry.
A post that stops, refused, unanswered or not recorded, keeps what the picture said (`DrawnKept`,
the framework's): its notices, why it was not drawn and what became of its text, for the try that
posts and for a Discard.

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### The hooks weather signs up to

Weather declares no hook of its own. It signs up through `wiring.py` [ARC-LAY-019].

| Hook | Weather's function | What weather does |
|---|---|---|
| `starting` | `wiring.start_up_steps` | its two start-up steps |
| `round_leads_read` | `weather_config_service.round_leads` | hands its forecast leads, at the league's own horizons, or none where the module is off; the season's approval arms them and its date check judges them, and a clean-ups-only re-arm arms the clean-up among them |
| `amendment_judged` | `forecast_amendment.amendment_judged` | weather's part of judging a round's amendment: the two refusals for a forecast already drawn, its note, the phases it withdraws and its own horizons, all kept in the part |
| `round_amended` | `phase_withdrawal.round_amended_on` | withdraws the phases, inside the amendment's save |
| `round_armed` | `forecast_amendment.round_armed` | answers the forecast leads the round is armed with, less the phases drawn at once, and the steps owed |
| `round_clean_ups_due` | `forecast_changes.amendment_clean_ups` | the clean-ups due |
| `amendment_steps`, `amendment_step_failure` | `forecast_changes.amendment_steps`, `forecast_failure` | the steps an amendment asks of weather, and its words for one left undone; the entry point signs the second up, weather then attendance |
| `cancellation_notices`, `cancellation_steps` | `cancellation_notice`; `forecast_changes.cancellation_steps` | its note and the note's job; `notices_on` plans the note and the deletion of each forecast and notice standing (for a round, where it is called off and one stands; for a division or a season, of every round of each division told, the note whether or not any stands), and the second hands the deletions' steps |
| `season_end_steps` | `forecast_changes.season_end_steps` | the deletion of forecasts and notices left standing at the season's end, and `flush_forecasts`, each with its words |
| `test_mode_flushed` | `forecast_changes.test_mode_flushed_on` | hands back the `flush_forecasts` job |
| `rounds_deleted`, `bot_packed` | `forecast_cleanup_service` | see "The database" |
| `division_lines_read`, `division_channel_faults_read`, `channel_uses_read`, `setting_channels_read` | `forecast_channel` | its channel, read for the reviews, the channel registry (answering nothing while weather is off) and the factory reset and the test-mode purge |
| `held_messages_read` | `forecast_cleanup_service.held_messages` | the ids of the forecasts and notices it holds, in any season and whatever the switch, which the test-mode purge leaves |
| `picture_channels_read` | `forecast_channel.picture_channels` | its forecast channels, for a forecast asked as a picture and counted as one (needing Attach Files), answering nothing while weather is off |
| `review_sections_read` | `weather_config_service.review_section` | its section of a season review |
| `fingerprint_areas_read` | `fingerprint_areas.fingerprint_areas` | its channels and horizons in the season's fingerprint, whatever its switch |
| `pending_steps_read` | `test_mode_steps` | a round's forecasts for `/test-mode advance` |
| `round_progress_read` | `round_progress.round_progress` | hands, for each round, the "Forecasts" heading and its steps (Phases 1 to 3 or a mystery round's notice, and the clean-up) each keyed by its job's kind, done, pending, passed over or in hand; core lays the status out |

Weather's switch is the keyed hook `ModuleService.register_switch` under `"weather"`.

### An amendment's judgement and arming

Core asks each module for its part of an amendment's judgement through `amendment_judged`, and keeps
what the parts keep for the save and the arming (`core.md`, "The hooks core declares"). Weather
reads its own horizons, on the save's connection in a save and through its own reader outside one,
and answers an `AmendmentPart`: the two refusals for a forecast already drawn, its note,
`withdrawn`, and `weather_windows`. It reads its horizons back from what core keeps
(`windows_kept`), reading them afresh where it finds none [ARC-CHG-007]. What the note names is the
weather specification's [WTH-AMD-018].

When the round is armed again, weather answers `round_armed` with its steps and its forecast leads,
leaving out the phases the amendment draws at once, whose timer, having no lateness limit, would
otherwise draw them again (`forecast_amendment.round_armed`). A mystery round inside its first
horizon is answered its clean-up lead alone: a notice owed is posted by the amendment's own
`rerun_phase`, so no timer has it left to post, but the clean-up must still take it down a day
after the race (`round_armed`'s docstring). This holds for a re-arming too. Core arms the leads and
holds no rule of weather's about which jobs a round owes.

### What weather reads of others

Core's readers [ARC-DAT-009]: a round's facts and its division (`round_facts_on`, `division_on`), a
round's sessions in id order (`sessions_of_round_on`), a round as core names it, read on the save's
connection (`round_called_on`), the rounds a start-up catch-up failed for, each as core names it
(`rounds_called`), a track by name (`get_track_by_name`), the rounds of the active season
(`rounds_of_the_active_season`), and, for the withdrawal, the live season (`live_season_on`), its
divisions (`season_divisions_on`) and a division's round ids (`division_rounds_on`), each read on
the connection it is handed. The composed read of a round as weather judges it is
`draw_guard.weather_round_on`, core's half beside weather's own.

### The dependency table and the image module

Weather needs no other module (no entry in `NEEDS`). Of the image module it asks the forecast's
graphic (`ImageDrawing.attach_forecast`, on the drawing the wiring hands the post job) and the
discarding of a drawn attachment (`ImageDrawing.discard_attachment`, handed to `post_phase_message`
beside the picture), and it builds the model image declares for the graphic
(`image.models.forecast_values`). For the faults a confirmation names, it asks whether the forecast
could attach a file (`ImageDrawing.aspect_attaches_files`). It uses no other module. Weather hands
the image module the words, composed as the text composes them (`forecast_changes.forecast_values`),
in a model image declares (`ForecastValues`: the phase's description, the likelihood of rain as
text, and each session's label, weather type, slots and the summary of its slots, in the order they
are run), so that image holds no second copy of weather's wording. For `/images test`, image
composes sample words of its own.

### What the forecast channel needs of the bot

`forecast_channel.channel_needs` states it [ARC-MOD-028]; the weather specification says what the
channel needs [WTH-SET-010]. The one thing the statement asks of the image module is whether the
weather pictures could attach a file. `division_channel_faults` asks it of the drawing the wiring
hands it and judges the channel by it (`approval_checks.channel_fault`, [ARC-ERR-021], and
`core.md`, "Services, and what each owns"), and so does the check of the command setting the channel
(`channel_registry_service.unusable_refusal`).

### The forecast provider

There is none outside the bot. A phase's inputs are the track's mean and spread of the chance of
rain and the previous phase's draw, and `math_utils` draws a Beta variate, a slot pool and a
weighted choice from them. A draw made is stored, not recomputed, which is why it is a copy ("The
stored copies").

Nothing is cached in memory: weather keeps no state at module level between requests, and what a
later step needs, a draw, a horizon, a posted message's ids, is read from the database again. The
one text a league reads twice, a forecast's words, is composed from the stored draw each time it is
sent ("Constraints a later reader might tune away").

### The phase model

Phase 0 is a mystery round's notice, which names no circuit and draws nothing. Phases 1 to 3 are, in
order: the chance of rain for the round, the rain, mixed or sunny assignment to each session, and
each session's slot-by-slot weather. A phase's input is the one before it, so a phase whose earlier
phase is not drawn plans the earlier phase first. Each phase's horizon is the league's own and no
fixed moment [WTH-CON-002]. `forecast_messages` numbers the invalidation notice 4, which is no
phase: nothing is drawn for it and no message names it as one.

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures".

| Starting point | Weather's part |
|---|---|
| A command | the cog refuses through `refuse`, with weather's `NOT_ENABLED` and core's words for no season and a division not found; `config view` answers through its reply alone; a failure the cog does not catch reaches the base classes' `report_failure` |
| A change | the check refuses a manager's request and drops the bot's where the work is no longer due; a job Discord refuses raises `StepFailedOnDiscord`, which stops the lane with the stop notice, Retry and Discard; a fault of the bot's own is raised as it is |
| A timed job | the timer's handler asks the change; a handler whose ask raises goes to the job runner [ARC-ERR-004] |
| A start-up step | `RecoveryFailed`, above |
| A graphic | the fallback above: the forecast goes as text, and the reason reaches the log channel |

**What a Discard leaves** of an amendment's weather jobs is worded by weather's `forecast_failure`,
handed to core's `amendment_step_failure` so that core names none of them; a season's end words its
deletions with `forecast_kept`, as does the withdrawal's, and a forecast part's with
`standing_posts.not_deleted`. A forecast posted in parts whose own `delete_forecast` is discarded is
named with every part, by the `undeleted` and `links` the refused job kept, the keys core's
`not_notified` reads. The deletions a cancellation's notices plan carry `call_target`, by
which core names them, and weather words none of those; one the test-mode flush plans is worded by
`forecast_kept` ("The cancellation notice"). What each leaves is in `forecast_failure`'s docstring,
and the notices' names are the weather specification's [WTH-STD-017]. A replaced invalidation notice
left by a Discard is named whole, never as a part of one, by a link to each message left standing.

---

## Constraints a later reader might tune away

Each is stated where it lives and pinned by the test named.

| Constraint | Stated in | Pinned by |
|---|---|---|
| A forecast's text is composed when it is sent, from the stored draw, not stored | `forecast_text`'s docstring | `test_the_forecast_text_is_built_from_the_recorded_draw` |
| A forecast is deleted from the channel it was posted in, not the division's present one | `forecast_cleanup_service`' module docstring | `test_a_forecast_is_deleted_from_the_channel_it_was_posted_in_after_the_channel_moves` |
| The deletion of a superseded forecast is a job of its own, after the post | `forecast_changes`' docstring | `test_a_phase_posts_before_the_superseded_forecast_is_deleted_by_a_job` |
| The invalidation notice stays up until the updated forecast is posted | `forecast_changes`' module docstring | `test_an_updated_forecast_discord_refuses_leaves_the_invalidation_notice_up` |
| A replaced invalidation notice is deleted only after the new one is posted | `notify_invalidation`'s docstring | `test_a_second_invalidation_notice_discord_refuses_leaves_the_first_standing` |
| A mystery round's notice tags nobody | `mystery_notice_service`'s docstring | `test_the_mystery_notice_notifies_nobody` |
| A mystery round's notice is recorded in a flag of its own, never in `phase1_done` | `round_phases`' module docstring | `test_the_notice_s_record_writes_only_on_the_connection_it_is_handed` |
| A mystery round changed to another type has its notice taken down by the amendment, and one whose date is moved keeps it | `forecast_amendment.round_armed`'s docstring | `test_a_mystery_round_changed_to_another_type_after_its_notice_takes_the_notice_down`, `test_a_mystery_round_whose_date_is_moved_keeps_its_notice` |
| A phase has one standing draw | the schema's partial unique index | `test_a_second_standing_draw_for_one_phase_is_refused` |
| A draw and its calculation line are one save | `forecast_changes`' module docstring | `test_a_phase_s_draw_and_its_calculation_line_are_saved_together_before_its_forecast_is_posted` |
| The horizons are the league's own, and no fixed moment is named | `phase1_service`'s docstring | `test_the_league_s_own_horizons_are_used_not_the_packaged_ones` |
| The four timers have no lateness limit; the work's own check judges lateness | [ARC-TIM-006], and `forecast_leads`' module docstring | `test_a_phase_timer_missed_while_down_and_asked_by_the_restart_draws_once` |
| A recovery judges every moment at the queue's clock | `forecast_recovery`'s docstring | `test_the_missed_phases_catch_up_reads_the_queue_s_clock` |
| A failed recovery stops none of the other rounds and is reported once | `forecast_recovery`'s docstring | `test_one_round_failing_its_recovery_stops_none_of_the_others` |
| A clean-up takes a mystery round's notice down and keeps `mystery_notice_given` | `forget_forecast_on`'s docstring | `test_a_clean_up_deletes_a_mystery_round_s_notice_and_keeps_it_given` |
| A mystery round moved inside its first horizon is armed its clean-up alone, and no phase's timer | `forecast_amendment.round_armed`'s docstring | `test_a_mystery_round_moved_inside_its_first_horizon_is_armed_its_results_and_clean_up` |
| A mystery round's notice that an amendment or a re-arming finds owed is posted at once, and once | `forecast_amendment.round_armed`'s and `phases_due`'s docstrings | `test_a_mystery_notice_an_amendment_finds_owed_is_posted_at_once`, `test_a_re_arming_posts_a_mystery_round_s_owed_notice_once` |
| A phase the amendment draws at once is skipped by its timer | `forecast_amendment.round_armed`'s docstring | `test_core_arms_what_a_module_s_arming_answer_hands_back` |
| A mystery round's restart still posts its notice | `recover_missed_phases`' docstring | `test_a_missed_mystery_notice_is_asked_for_when_the_bot_starts` |
| A job that fires after the switch-off's flag is saved, before its timer is removed, does nothing | `module_switch_settings`' docstring | `test_phase_runner_produces_nothing_while_weather_is_disabled` |
| The withdrawal's note and deletions run with weather off, with no weather-on guard | `forecasts_withdrawn`' docstring | `test_the_withdrawal_s_steps_run_while_weather_is_off` |
| The league's horizons are read once for a recovery, not once for each round | `recover_missed_phases`' docstring | `test_the_configuration_is_read_once` |
