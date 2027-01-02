# Weather — why the code is shaped as it is

This file says how the weather module's code is laid out and why: its tables and the columns it
keeps on core's, its services, its draws and its kinds of post, its timed work, what it posts,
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
| `forecast_withdrawals` | what the latest amendment of one round changed, for the notice that its forecasts no longer stand: the count of notices owed, the changes, the round's newest draw and the time of the amendment | the round as its key |
| `weather_pipeline_config` | the league's three horizons (`phase_1_days`, `phase_2_days`, `phase_3_hours`) | `CHECK (id = 1)`; every value `NOT NULL` with the packaged default as its column default |

A withdrawn draw is not deleted: its row is kept as `INVALIDATED` beside the standing one, which is
why the unique index is partial. The ordering of the three horizons (a phase 1 further out than
phase 2, and phase 2 further out than phase 3) is a rule between settings, so it is judged by the
setting's check (`weather_settings`, through `deadline_refusal`), at the ask and again as the change
starts, and not by the write or the schema [ARC-DAT-016].

**Weather keeps no table of its posts.** Each forecast, notice and note is a record of the
framework's `posts`, and each moment reached one of its `timed_steps`, so that one shared part posts,
moves and deletes them for every module.

**A phase's status is an enum, and the schema repeats it.** `PhaseResultStatus`
(`weather/models/forecast.py`) holds `ACTIVE` and `INVALIDATED`, and the schema carries it as a
`CHECK` [ARC-DAT-014] and a test ties the two (`test_phase_result_statuses_match_the_schema`). The
standing draw of a phase being one is the schema's too, as a key, not the service's:
`test_a_second_standing_draw_for_one_phase_is_refused`.

### Weather's own columns on core's tables

Four of core's tables carry six columns that are weather's alone (`OWN_COLUMNS`), and core reads
none of them: what each means for a round is weather's rule.

| Column | Meaning |
|---|---|
| `rounds.phase1_done`, `phase2_done`, `phase3_done` | a draw of the phase stands: it has been drawn and not withdrawn since |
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

**A flag says a draw stands, and nothing else has one.** `phases_drawn_on` returns each round's
three flags by phase, and is the one place they are read. A mystery round's notice is no forecast
[WTH-CON-009, WTH-AMD-004] and the note of a round called off is no draw, so neither has a column:
both are known from `posts`, and a moment reached from `timed_steps`. So a mystery round changed to
another format is judged by the forecasts drawn for it, of which there are none, and its Phase 1 is
still owed [WTH-MYS-013]. Core carries none of the three flags.

### The switch

The module's switch is `server_configs.weather_module_enabled`. `draw_guard.weather_enabled_on`
reads it on a connection, and the reader weather registers with `ModuleService` is that function
(`wiring.register_switch`). A draw and every kind of post read it as they run. **A switch-off removes
nothing and asks nothing further:** the flag is lowered in its save, and the comparing made inside
that save finds nothing of weather's owed and takes every post down [WTH-MOD-017]
(`framework.md`, "Posts kept as they should be"). What a switch-off keeps is the weather
specification's [WTH-MOD-016].

The save adds only what a league is told (`module_switch_settings._say_withdrawn_on`). Where a
forecast, a mystery round's notice or the notice that forecasts no longer stand is up in a division
of the live season, it says one note in that division's forecast channel (`say`), silent and
mentioning nobody [WTH-MOD-018, WTH-MOD-019], with the division's deletions waiting until the note is
up or discarded, and writes one "Forecasts withdrawn" line to the log channel [WTH-LOG-017]. A
division with no channel set gets no note, and the line names it with the command that sets one. A
round's note alone up brings neither, and the reply says the forecasts will be replaced only where
something is up. *Rejected:* a change of weather's own asked as a follow-on, planning its note and
deletions, which had to be kept in step with every sort of post.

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
| `forecast_withdrawals` | `withdrawal_store` | what an amendment changed, in the amendment's save; a deleted round's row; every row when the bot is packed |
| `weather_pipeline_config` | `weather_settings_store` | one horizon, in a setting's save |
| `rounds.phase1_done`, `rounds.phase2_done`, `rounds.phase3_done` | `weather_draw_store` | raised with the phase's draw, lowered with its withdrawal |
| `sessions.phase2_slot_type` | `weather_draw_store` | written with Phase 2's draw; cleared with its withdrawal |
| `divisions.forecast_channel_id` | `weather_settings_store` | the channel, in the setting's save; cleared at a switch-on, where another setting took the channel meanwhile |
| `server_configs.weather_module_enabled` | `weather_settings_store` | the flag, naming only it |

The connection a store is handed [ARC-DAT-005] is the queue's save for a draw, the amendment's for an
amendment's withdrawal, the setting's for a setting's write, and core's own for a deleted round or a
pack.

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

A forecast's post record holds the draw's figures among the facts it shows (`posts.facts`), so
that a forecast moved to another channel reads as it did without the draw being read again. The
words are stored nowhere: they are composed from those facts as the post is sent ("Constraints a
later reader might tune away").

### What is deleted, and by which hook

Weather's tables link to `rounds` with no delete action, so every path that removes a round removes
weather's rows first, which is what weather signs up to core's delete hooks for.

| Hook | Function | What it does |
|---|---|---|
| `rounds_deleted` | `weather_records.rounds_deleted_on` | deletes the rounds' draws, what an amendment withdrew, and their posts, timed steps and unfinished jobs; the flags and the session columns go with the rounds and sessions core deletes |
| `bot_packed` | `weather_records.bot_packed_on` | forgets what each amendment withdrew; the posts are the pack's own to forget |

The forecast channel is a column of `divisions`, so it goes with its division. Each hook works on
the delete's own connection [ARC-DAT-019].

### What a restart loses

Nothing the database holds. A draw, its flag, a post's record and a moment reached are rows. What
fell due while the bot was stopped is found from them ("Timed work and restarts").

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out". Weather's code sits in `weather/cogs/`,
`weather/services/`, `weather/stores/`, `weather/models/` and `weather/utils/`, beside
`weather/wiring.py`. Its services are one flat folder [ARC-LAY-013].

### Services

| Service | What it owns |
|---|---|
| `weather_rounds` | the one read the kinds of post and the draw step share: the rounds of the season being raced, each with its division, what is drawn, its forecast channel, what an amendment withdrew and whether the advance command took its posts down; and the forecast channel as a post names it (`FORECAST_CHANNEL`) |
| `draw_step` | the three phases as one timed step |
| `phase1_service`, `phase2_service`, `phase3_service` | the three draws |
| `forecast_post`, `mystery_notice_post`, `withdrawn_notice_post`, `cancellation_note_post` | the four kinds of post. `withdrawn_notice_post` also records, in an amendment's save, that a notice is owed (`withdraw_on`), and `cancellation_note_post` says the notes of a cancelled division and season (`notices_on`) |
| `forecast_amendment` | weather's part of judging an amendment |
| `phase_withdrawal` | what weather does in an amendment's save |
| `forecast_leads` | the round's leads, for core's date check, and the moments every read of them uses (`forecast_moments`) |
| `weather_records` | what is deleted with a round and on a pack |
| `draw_guard` | the one reader of a round as weather judges it, the guards a draw holds to, and the switch's reader |
| `round_phases` | which phases a round has had drawn (`phases_drawn_on`), and the slot types Phase 2 drew |
| `forecast_channel` | the forecast channel's readers, and `set_division_forecast_channel`, which sets or clears it where that changes it |
| `weather_config_service` | the three horizons, their reading and ordering, and what a change of one decides |
| `weather_settings`, `module_switch_settings` | the two settings and the switch, as `Setting`s |
| `fingerprint_areas`, `test_mode_steps`, `round_progress` | what weather hands the season's fingerprint, `/test-mode advance`, and its progress of each round for `/season status` |

Services take the database's path, a connection or the queue's clock as a parameter; none looks a
service up on the bot, and none posts [ARC-PST-023]. The draws use `random` directly, so their tests
patch it.

### Stores

`weather/stores/` holds every write to weather's tables and to its columns on core's:
`weather_settings_store` the switch, the deadlines and the forecast channels, `weather_draw_store` what
each phase drew and whether it is done, and `withdrawal_store` what an amendment withdrew.

### The cog

`weather_cog` holds the `/weather` command group: `config phase-1-deadline`, `phase-2-deadline`,
`phase-3-deadline` and `view`, and `channel`. It holds no rule, and its commands take three shapes.
The three deadline setters ask their setting's change at once and leave the switch to the change's
check. `view` checks the switch, reads the horizons and replies, asking nothing of the queue.
`channel` checks the switch, finds the division the manager named and asks the setting's change.

### The wiring and the models

`wiring.py` is weather's part of the builder [ARC-LAY-019]. The models are plain data:
`PhaseResultStatus`, `Drawn` and `Withdrawal` (`forecast.py`), `WeatherPipelineConfig` and
`WeatherWindows` (`weather_config.py`), the names of the kinds of post and how a clean-up names what
it deletes (`forecast_kinds.py`), and `SWITCH_KEY` (`switch.py`), the key weather's switch is read
by. The utils are plain helpers: `math_utils` makes the random draws, and `message_builder` composes
a forecast's words.

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out".

### The draw and the posts are apart

A phase's draw changes the league's data, and what a channel shows follows from that data. So weather
has no change that draws and then posts: a timed step draws, and four kinds of post say what should
be up, which the framework compares with what is up and puts right (`framework.md`, "Posts kept as
they should be"). A draw is never held up by a post, and an event needs no code of its own for the
posts: an amendment, a cancellation, a channel changed or a switch-off saves what it changes, and the
comparing does the rest. *Rejected:* a change for each forecast, clean-up, withdrawal and
cancellation, each planning its own posts and deletions, which left a forecast up, missing or
doubled wherever nobody had written it for the event.

### The draw step

`draw_step.DrawStep` gives each phase of each round a moment at the league's horizon for it, save for
a mystery round, a round called off, a cancelled division or weather switched off. Its save draws,
records the draw, sets its flag and writes the calculation line to the log channel [WTH-LOG-001], the
line naming the round as [WTH-LOG-002] asks, through core's naming (`round_called_on`, read on the
save's connection). Nothing is drawn once the race has started. A phase whose earlier phase has not
been drawn draws the earlier first, in the same save. A Phase 1 that cannot be drawn, for a round
naming no circuit, a circuit that cannot be resolved or an impossible distribution, writes only its
BLOCKED line [WTH-DRW-016], and the later phases try it again [WTH-DRW-017]. The save touches its
division's queue, so that the comparing in it puts the forecast up. A discarded draw is made with a
later phase, an amendment or the next start (`again_at_start`) [WTH-PST-030].

### The four kinds of post

Each reads once for the queues in hand, through `weather_rounds`, and each is posted in the
division's forecast channel. None wants anything up while weather is off, once the division is
cancelled or the season is over, or from a day after the round [WTH-STD-005]. From the race's start,
and for a round ended because none of its sessions was held, what is up stays and no forecast or
mystery round's notice goes up [WTH-PST-029]. What a kind needs a new post for, and what an edit, is
the design's whole rule for a change to a post.

- **The forecast** (`forecast_post`) is that of the latest phase whose draw stands, one at a time
  [WTH-STD-001]. A new post is owed where the phase or the draw's record changes, and an edit where
  the round's number or the division's role does. So a phase drawn puts its forecast up and the one
  before comes down after it [WTH-STD-002], and a phase withdrawn leaves the latest one still drawn
  to be posted again with the figures it had. While a later phase is due and not drawn yet, what is
  up stays, so that of several phases due at once each is drawn and the latest alone posted. Nothing
  is up for a round called off.
- **A mystery round's notice** (`mystery_notice_post`) is due at the Phase 1 horizon [WTH-MYS-002].
  Once given it is kept while the round stays a mystery round, so that one moved later is posted none
  again [WTH-AMD-035, WTH-MYS-008, WTH-MYS-009]; it comes down once the round has another format
  [WTH-MYS-012], and is owed again where the round is later a mystery round once more
  [WTH-MYS-015]. Only the round's number needs an edit.
- **The notice that the forecasts no longer stand** (`withdrawn_notice_post`) is owed where an
  amendment withdraws a forecast [WTH-AMD-025], and is replaced by a later amendment that changes the
  circuit, date or format while it stands [WTH-AMD-032, WTH-AMD-033]. Both are judged and counted in
  the amendment's save (`withdraw_on`, into `forecast_withdrawals`), so that comparing sees a new
  post. It stands until a forecast drawn since the amendment, or a mystery round's notice given since
  it, has been up [WTH-STD-003], and is then answered for good. It goes up even after the race has
  started, promising nothing; what a notice said as it was posted stays [WTH-AMD-028].
- **The note of a round called off or not held** (`cancellation_note_post`) is owed at once where
  the round has a forecast or notice up, and otherwise at the moment its first forecast was due; a
  round not held gets it as it ends. With nothing of its round to replace it is never posted once
  the race has started [WTH-CAN-006, WTH-CAN-009]. The deletions of what it replaces wait until it
  is up or discarded [WTH-CAN-008].

**The order of posts due at one moment** is core's one list (`PostPlace`): the cancellation note
first, the other three with the check-in calls, and among those the order weather registers them in,
so that the notice that forecasts no longer stand goes up before a mystery round's notice. A
forecast drawn since an amendment, and a mystery round's notice owed since one, are due no sooner
than the amendment, so that the notice goes first.

**A round whose stored moment cannot be read** is left as it is by every kind, and named once, by
the forecast's alone [WTH-RST-007].

### The notes of a cancelled division and season

They are said once, in the cancellation's save, through core's `cancellation_notices` hook
(`notices_on`), and stay; the division's deletions wait for them. A division with no channel set gets
a log line naming the command that sets one [WTH-CAN-011], and nothing is said while weather is off.
A note not up when weather is switched off is not sent. *Rejected:* a kind of post, which would need
a guard against a season cancelled long ago.

### `/test-mode advance`

`test_mode_steps` answers what of each round is still to give or take down, from what is drawn and
recorded, and asks the queue for a save (`weather.advance`) that marks the moment as reached. What
follows is what the clock would have done: the draw's save, or the comparing that puts a post up or
takes it down, so a step given early is not given again at its own moment [WTH-TST-002]. A taking
down made early has a mark of its own (`TAKEN_DOWN_EARLY`), so that no other mark of the round reads
as it. Which steps are offered is the module's docstring.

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

### What must be all or nothing

A draw, its flag, its session columns and its calculation line are one save ("The stored copies";
`test_a_draw_that_cannot_be_saved_leaves_nothing_behind_and_is_made_after_a_restart`).
An amendment's withdrawal of phases, the forgetting of their moments and the record of the notice
owed are in the amendment's own save. A post's record is saved with the mark of its job by the
framework [ARC-CHG-018].

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts".

**Weather sets no timer [ARC-TIM-031] and has no start-up step.** Its times are moments the change
queue is woken for (`framework.md`, "Posts kept as they should be"): the draw step's, one for each
phase of a round, and each kind of post's own, which are Phase 1's horizon of a mystery round, the
moment the first forecast of a round called off was due, and a day after each round that has a post.
Weather still hands core its leads (`round_leads_read`), each marked `without_timer`, for the date
check at the confirmation of placements and the season's status. The advance command reads no lead:
weather answers it through `pending_steps_read`.

**A restart needs nothing of weather's own.** What fell due while the bot was stopped is marked and
done once the queue starts, and the comparison at the end of the start-up sweep puts up and takes
down whatever differs [WTH-RST-001; core specification COR-RST-012, COR-RST-014]. A draw that was
discarded is made again. Every moment is judged at the queue's clock [ARC-TIM-028].

The horizons are the league's own, placed by `forecast_moments`, which also places the leads core is
handed, so the date check, the draws and the posts cannot drift apart. *Rejected:* judging by the
packaged 5 / 2 / 2, which would have one league see one set of timings on an enable and another on a
restart.

### One shared delay for the clean-up

A round's posts come down when the weather specification says [WTH-STD-005, WTH-STD-006,
WTH-STD-007], a delay `clean_up_moment` holds once (`POST_RACE_CLEANUP_DELAY`, core's), for weather's
posts and attendance's check-in clean-up alike.

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord".

**Weather posts nothing itself [ARC-PST-023].** Its kinds of post say what should be up, and its two
said messages (the notes of a cancelled division or season, and of a switch-off) what is to be said.
The framework posts, edits, moves and deletes them, records their ids and channel, and words a
Discard from the names each kind gives its posts (`called`, `called_of`). A forecast mentions the
division's role and notifies as it first goes up, and an edit or a move notifies nobody. A mystery
round's notice and the notes mention nobody [WTH-MYS-003, WTH-CAN-001]. The notice that forecasts no
longer stand mentions the role and is always text [WTH-AMD-029, WTH-AMD-030]. A phase's calculation
and BLOCKED lines are log lines ("The draw step").

**A forecast's graphic falls back to text, and says why.** The image module draws it, from the words
weather hands it (`ForecastValues`, declared by image) and reading none of weather's tables; a
mystery round's notice is drawn as phase 0. Where `attach_forecast` returns no file, the post goes as
text. It hands back, with the file or without, the lines saying why a picture that was due was not
drawn, to which weather adds what puts it right (`forecast_picture`); which reasons those are, and
when no picture is due, the specifications say [WTH-PST-021 to 023, IMG-PST-014 to 018]. The two
switches are asked first, so that nothing is read for a picture not due. Two catch-alls of the
drawing ride here [ARC-ERR-014]: one around the drawing, and one around reading the round to name the
line of a switch that could not be read; the framework holds a third around whatever a kind's
picture raises, and turns a picture Discord refuses into text in the same try.

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### The hooks weather signs up to

Weather declares no hook of its own. It signs up through `wiring.py` [ARC-LAY-019].

| Hook | Weather's function | What weather does |
|---|---|---|
| `round_leads_read` | `weather_config_service.round_leads` | hands its forecast leads, at the league's own horizons, or none where the module is off; the season's date check judges them |
| `amendment_judged` | `forecast_amendment.amendment_judged` | weather's part of judging a round's amendment: answers the two refusals for a forecast already drawn and its note, and keeps in the part the phases it withdraws, judged by its own horizons |
| `round_amended` | `phase_withdrawal.round_amended_on` | in the amendment's save, withdraws the phases, forgets the draws' moments and records the notice owed |
| `cancellation_notices` | `cancellation_note_post.notices_on` | says the note of a cancelled division or season |
| `rounds_deleted`, `bot_packed` | `weather_records` | see "The database" |
| `division_lines_read`, `division_channel_faults_read`, `channel_uses_read`, `setting_channels_read` | `forecast_channel` | its channel, read for the reviews, the channel registry (answering nothing while weather is off) and the factory reset and the test-mode purge |
| `picture_channels_read` | `forecast_channel.picture_channels` | its forecast channels, for a forecast asked as a picture and counted as one (needing Attach Files), answering nothing while weather is off |
| `review_sections_read` | `weather_config_service.review_section` | its section of a season review |
| `fingerprint_areas_read` | `fingerprint_areas.fingerprint_areas` | its channels and horizons in the season's fingerprint, whatever its switch |
| `pending_steps_read` | `test_mode_steps.pending_steps` | a round's steps for `/test-mode advance` |
| `round_progress_read` | `round_progress.round_progress` | for each round, the "Forecasts" heading and its steps (Phases 1 to 3 or a mystery round's notice, and the clean-up), done, pending, passed over or in hand; core lays the status out |

Weather's switch is the keyed hook `ModuleService.register_switch` under `"weather"`, and its
advance steps are keyed on `bot.advance_steps` by the kind of lead (`test_mode_steps.advance_steps`).
Its timed step and four kinds of post go on the queue's `PostRegister`, and its advance save and
settings on the queue. The test-mode purge asks weather nothing of its messages: the framework
answers for every message in `posts`.

### An amendment's judgement and save

Core asks each module for its part of an amendment's judgement through `amendment_judged`, and keeps
what the parts keep for the save (`core.md`, "The hooks core declares"). Weather reads its own
horizons, on the save's connection in a save and through its own reader outside one, and answers an
`AmendmentPart`: the two refusals for a forecast already drawn, its note, and `withdrawn`. What the
note names is the weather specification's [WTH-AMD-018]. In the save weather withdraws the phases
and records the notice owed. It answers nothing when the round is armed again:
what it draws, posts and takes down follows from the data the save left.

### What weather reads of others

Core's readers [ARC-DAT-009]: a round's facts and its division (`round_facts_on`, `division_on`),
the facts of many rounds at once and the rounds of the active season (`round_facts_among_on`,
`active_season_rounds_on`, `round_number_on`), a round's sessions in id order
(`sessions_of_round_on`), a round as core names it, read on the save's connection
(`round_called_on`), a track by name (`get_track_by_name`), and, for a switch-off, the live season
and its divisions (`live_season_on`, `season_divisions_on`), each read on the connection it is
handed. The composed read of a round as weather judges it is `draw_guard.weather_round_on`, core's
half beside weather's own, and `weather_rounds_on` that of many.

### The dependency table and the image module

Weather needs no other module (no entry in `NEEDS`). Of the image module it asks the forecast's
graphic (`ImageDrawing.attach_forecast`, on the drawing the wiring hands the kinds of post) and the
discarding of a drawn attachment (`ImageDrawing.discard_attachment`), and it builds the model image
declares for the graphic
(`image.models.forecast_values`). For the faults a confirmation names, it asks whether the forecast
could attach a file (`ImageDrawing.aspect_attaches_files`). It uses no other module. Weather hands
the image module the words, composed as the text composes them (`forecast_post.forecast_values`),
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
later step needs, a draw, a horizon, a post's record, is read from the database again. A forecast's
words are composed each time they are sent, from the facts recorded with its post ("Constraints a
later reader might tune away").

### The phase model

Phase 0 is a mystery round's notice, which names no circuit and draws nothing. Phases 1 to 3 are, in
order: the chance of rain for the round, the rain, mixed or sunny assignment to each session, and
each session's slot-by-slot weather. A phase's input is the one before it, so a phase whose earlier
phase is not drawn draws the earlier one first. Each phase's horizon is the league's own and no fixed
moment [WTH-CON-002].

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures".

| Starting point | Weather's part |
|---|---|
| A command | the cog refuses through `refuse`, with weather's `NOT_ENABLED` and core's words for no season and a division not found; `config view` answers through its reply alone; a failure the cog does not catch reaches the base classes' `report_failure` |
| A change | a setting's check refuses a manager's request; the advance's save is dropped as not due where its step is no longer owed; a fault of the bot's own is raised as it is |
| A timed step or a post being worked out | the draw's guard draws nothing where none is due; a fault in working out one leaves it as it is, holds up nothing and is told once [ARC-ERR-016] |
| A post Discord refuses, or with no channel | the framework's stuck job, which holds up its own division's later posts only, with Retry and Discard; a deletion holds up nothing |
| A graphic | the fallback above: the post goes as text, and the reason reaches the log channel |

What a Discard leaves is the framework's to word, naming the post as weather's kind names it, with a
link to each message left standing [WTH-STD-017].

---

## Constraints a later reader might tune away

Each is stated where it lives and pinned by the test named.

| Constraint | Stated in | Pinned by |
|---|---|---|
| A forecast's words are composed as they are sent, never stored | `forecast_text`'s docstring | `test_the_forecast_text_is_built_from_the_recorded_draw` |
| The latest phase drawn alone is up, and of several due at once the latest alone is posted | `forecast_post`'s docstring | `test_of_several_phases_due_at_once_only_the_latest_is_posted` |
| A draw and its calculation line are one save | `draw_step`'s docstring | `test_a_draw_that_cannot_be_saved_leaves_nothing_behind_and_is_made_after_a_restart` |
| A phase has one standing draw | the schema's partial unique index | `test_a_second_standing_draw_for_one_phase_is_refused` |
| The horizons are the league's own, and no fixed moment is named | `forecast_leads`' docstring | `test_a_restart_gives_what_fell_due_by_the_league_s_own_deadlines` |
| The notice that forecasts no longer stand stays until the next forecast is up | `withdrawn_notice_post`'s docstring | `test_the_notice_stays_up_where_the_next_forecast_is_not` |
| A forecast posted again does not answer that notice | `withdrawn_notice_post`'s docstring | `test_the_notice_stays_beside_a_forecast_posted_again_until_the_next_is_given` |
| That notice goes up before a mystery round's notice due with it | `wiring.register_change_types`' comment | `test_a_round_made_a_mystery_round_within_phase_1_s_deadline_is_told_before_its_mystery_notice` |
| A mystery round moved and staying one keeps its notice | `mystery_notice_post`'s docstring | `test_a_mystery_round_moved_and_staying_one_keeps_its_notice` |
| A mystery round's notice mentions and notifies nobody | `mystery_notice_post`'s docstring | `test_a_mystery_round_gets_its_notice_and_no_forecast` |
| A note with nothing to replace is never posted once the race has started | `cancellation_note_post`'s docstring | `test_a_note_due_while_the_bot_was_off_goes_up_only_before_the_race` |
| What a note replaces comes down only once the note is up or discarded | `cancellation_note_post`'s docstring | `test_a_discarded_note_lets_what_it_replaces_come_down` |
| A draw asked while weather is off draws nothing | `draw_guard`'s docstring | `test_phase_runner_produces_nothing_while_weather_is_disabled` |
