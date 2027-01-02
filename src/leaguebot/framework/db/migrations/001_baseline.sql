-- The schema the bot starts from: every table, in one file. Each table carries the comments
-- SQLite keeps inside its CREATE statement.
--
-- Until go-live, which is release v1.0.0, this file may be edited in place. What changes at
-- go-live is listed under "At go-live" in the docstring of `run_migrations`.

-- server_configs
-- At most one row: a fresh database holds none, and `/bot init` writes it. `server_id` is the
-- claim on the league's server and is NULL while the bot serves none: `/bot pack` clears it and
-- the four settings, and keeps the rest.
CREATE TABLE server_configs (
    id                     INTEGER PRIMARY KEY CHECK (id = 1),
    server_id              INTEGER UNIQUE,
    manager_role_id        INTEGER,
    interaction_channel_id INTEGER,
    log_channel_id         INTEGER
, test_mode_active INTEGER NOT NULL DEFAULT 0, weather_module_enabled INTEGER NOT NULL DEFAULT 0, signup_module_enabled INTEGER NOT NULL DEFAULT 0, league_admin_role_id INTEGER,
    -- The league's two roles: who its members are and who its drivers are. Core's,
    -- not the signup module's, so disabling signup keeps them; a pack clears them.
    base_role_id           INTEGER,
    driver_role_id         INTEGER,
    -- The hub: the channel every member may use, and the panel posted in it, whose
    -- id is kept so the panel is edited in place. The server's, so a pack clears both.
    hub_channel_id         INTEGER,
    hub_message_id         INTEGER);

-- sessions
CREATE TABLE sessions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id            INTEGER NOT NULL,
    session_type        TEXT    NOT NULL,
    phase2_slot_type    TEXT,   -- 'rain' | 'mixed' | 'sunny'
    FOREIGN KEY (round_id) REFERENCES rounds(id)
);
CREATE INDEX idx_sessions_round ON sessions(round_id);

-- phase_results
CREATE TABLE phase_results (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id      INTEGER NOT NULL,
    phase_number  INTEGER NOT NULL CHECK (phase_number IN (1, 2, 3)),
    payload       TEXT    NOT NULL,  -- JSON blob: inputs + outputs
    status        TEXT    NOT NULL DEFAULT 'ACTIVE'
                      CHECK (status IN ('ACTIVE', 'INVALIDATED')),
    created_at    TEXT    NOT NULL,
    FOREIGN KEY (round_id) REFERENCES rounds(id)
);
CREATE INDEX idx_phase_results_round ON phase_results(round_id);
-- A phase has one standing draw: a withdrawn one is kept beside it, as many as were withdrawn.
CREATE UNIQUE INDEX uq_phase_results_standing
    ON phase_results(round_id, phase_number) WHERE status = 'ACTIVE';

-- forecast_withdrawals
-- What a round's latest amendment changed, for the notice that its forecasts no longer stand. `notice`
-- counts the notices owed for the round, so that a later amendment's is a new post. `draw_mark` is the
-- round's newest draw and `amended_at` the time, as the amendment was saved: a forecast drawn after
-- it, or a mystery round's notice first up from then on, takes the notice down.
CREATE TABLE forecast_withdrawals (
    round_id   INTEGER PRIMARY KEY REFERENCES rounds(id),
    notice     INTEGER NOT NULL,
    changes    TEXT    NOT NULL,  -- JSON: [field, old, new], in the values stored
    draw_mark  INTEGER NOT NULL,
    amended_at TEXT    NOT NULL
);

-- forecast_messages
CREATE TABLE "forecast_messages" (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id     INTEGER NOT NULL REFERENCES rounds(id),
    division_id  INTEGER NOT NULL REFERENCES divisions(id),
    phase_number INTEGER NOT NULL CHECK (phase_number IN (0, 1, 2, 3, 4)),
    message_id   INTEGER NOT NULL,
    posted_at    TEXT    NOT NULL,
    channel_id   INTEGER,
    message_ids  TEXT
);
CREATE UNIQUE INDEX uq_forecast_messages_round_div_phase
    ON forecast_messages(round_id, division_id, phase_number);

-- driver_season_assignments
CREATE TABLE driver_season_assignments (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_profile_id    INTEGER NOT NULL REFERENCES driver_profiles(id),
    season_id            INTEGER NOT NULL REFERENCES seasons(id),
    division_id          INTEGER NOT NULL REFERENCES divisions(id),
    team_seat_id INTEGER REFERENCES team_seats(id), committed INTEGER);

-- team_instances
CREATE TABLE team_instances (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    division_id INTEGER NOT NULL REFERENCES divisions(id),
    -- The team's shorthand: what a league types to name it, and what its artwork is found by.
    -- Copied from the server's list with the full name, so a season keeps the names it ran
    -- under.
    name        TEXT    NOT NULL,
    -- What every post and graphic shows.
    full_name   TEXT    NOT NULL,
    max_seats   INTEGER NOT NULL DEFAULT 2,
    is_reserve  INTEGER NOT NULL DEFAULT 0,
    UNIQUE(division_id, name)
);

-- team_seats
CREATE TABLE team_seats (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    team_instance_id  INTEGER NOT NULL REFERENCES team_instances(id),
    seat_number       INTEGER NOT NULL,
    driver_profile_id INTEGER REFERENCES driver_profiles(id),
    UNIQUE(team_instance_id, seat_number)
);

-- division_results_config
CREATE TABLE division_results_config (
    division_id          INTEGER PRIMARY KEY
                             REFERENCES divisions(id),
    results_channel_id   INTEGER,
    standings_channel_id INTEGER,
    reserves_in_standings INTEGER NOT NULL DEFAULT 1
, penalty_channel_id TEXT);

-- season_points_links
CREATE TABLE season_points_links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id   INTEGER NOT NULL
                    REFERENCES seasons(id),
    config_name TEXT    NOT NULL,
    UNIQUE (season_id, config_name)
);

-- points_config_entries
CREATE TABLE points_config_entries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    config_id    INTEGER NOT NULL
                     REFERENCES points_config_store(id)
                     ON DELETE CASCADE,
    session_type TEXT    NOT NULL,
    position     INTEGER NOT NULL,
    points       INTEGER NOT NULL DEFAULT 0,
    UNIQUE (config_id, session_type, position)
);

-- points_config_fl
CREATE TABLE points_config_fl (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    config_id         INTEGER NOT NULL
                          REFERENCES points_config_store(id)
                          ON DELETE CASCADE,
    session_type      TEXT    NOT NULL,
    fl_points         INTEGER NOT NULL DEFAULT 0,
    fl_position_limit INTEGER,
    UNIQUE (config_id, session_type)
);

-- season_points_entries
CREATE TABLE season_points_entries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id    INTEGER NOT NULL
                     REFERENCES seasons(id),
    config_name  TEXT    NOT NULL,
    session_type TEXT    NOT NULL,
    position     INTEGER NOT NULL,
    points       INTEGER NOT NULL DEFAULT 0,
    UNIQUE (season_id, config_name, session_type, position)
);

-- season_points_fl
CREATE TABLE season_points_fl (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id         INTEGER NOT NULL
                          REFERENCES seasons(id),
    config_name       TEXT    NOT NULL,
    session_type      TEXT    NOT NULL,
    fl_points         INTEGER NOT NULL DEFAULT 0,
    fl_position_limit INTEGER,
    UNIQUE (season_id, config_name, session_type)
);

-- season_amendment_state
CREATE TABLE season_amendment_state (
    season_id        INTEGER PRIMARY KEY
                         REFERENCES seasons(id),
    amendment_active INTEGER NOT NULL DEFAULT 0,
    modified_flag    INTEGER NOT NULL DEFAULT 0
);

-- season_modification_entries
CREATE TABLE season_modification_entries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id    INTEGER NOT NULL
                     REFERENCES seasons(id),
    config_name  TEXT    NOT NULL,
    session_type TEXT    NOT NULL,
    position     INTEGER NOT NULL,
    points       INTEGER NOT NULL DEFAULT 0,
    UNIQUE (season_id, config_name, session_type, position)
);

-- season_modification_fl
CREATE TABLE season_modification_fl (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id         INTEGER NOT NULL
                          REFERENCES seasons(id),
    config_name       TEXT    NOT NULL,
    session_type      TEXT    NOT NULL,
    fl_points         INTEGER NOT NULL DEFAULT 0,
    fl_position_limit INTEGER,
    UNIQUE (season_id, config_name, session_type)
);

-- session_results
CREATE TABLE session_results (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id           INTEGER NOT NULL
                           REFERENCES rounds(id),
    division_id        INTEGER NOT NULL
                           REFERENCES divisions(id),
    session_type       TEXT    NOT NULL,
    status             TEXT    NOT NULL DEFAULT 'ACTIVE',
    config_name        TEXT,
    submitted_by       INTEGER,
    submitted_at       TEXT,
    fl_driver_override INTEGER,
    UNIQUE (round_id, session_type)
);

-- session_results_posts: where a session's results table, or its cancelled line, stands, one row
-- for each session of a round that has something posted. The ids sit here, not on a
-- session_results row, because a resubmission deletes those rows and writes them again; hence no
-- key to session_results, so that the record outlives the row.
CREATE TABLE session_results_posts (
    round_id     INTEGER NOT NULL
                     REFERENCES rounds(id),
    division_id  INTEGER NOT NULL
                     REFERENCES divisions(id),
    session_type TEXT    NOT NULL,
    results_message_id INTEGER NOT NULL,
    -- results_message_ids: JSON array of *every* message the posting occupies, the
    -- anchor first. A table past 2000 characters is split across consecutive messages,
    -- and deletion takes down exactly the messages named here. NULL where no list was
    -- recorded; the posting is then deleted by results_message_id alone, and nothing
    -- guesses at the messages after it.
    results_message_ids TEXT,
    -- results_message_channel_id: the channel the posting was made in, so that a results channel
    -- moved afterwards never sends its deletion to the wrong one. NULL where none was recorded;
    -- the present results channel is then taken.
    results_message_channel_id INTEGER,
    PRIMARY KEY (round_id, session_type)
);

-- driver_standings_snapshots
CREATE TABLE driver_standings_snapshots (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id            INTEGER NOT NULL
                            REFERENCES rounds(id),
    division_id         INTEGER NOT NULL
                            REFERENCES divisions(id),
    driver_user_id      INTEGER NOT NULL,
    standing_position   INTEGER NOT NULL,
    total_points        INTEGER NOT NULL DEFAULT 0,
    finish_counts       TEXT    NOT NULL DEFAULT '{}',
    first_finish_rounds TEXT    NOT NULL DEFAULT '{}',
    driver_profile_id   INTEGER REFERENCES driver_profiles(id),
    UNIQUE (round_id, division_id, driver_user_id)
);
CREATE INDEX idx_dss_driver_profile
    ON driver_standings_snapshots(division_id, driver_profile_id);

-- round_standings_posts: the standings a round posted, one row for the posting whoever leads the
-- round. The ids sit here, not on a snapshot row, because a recomputation reorders and drops
-- those rows and the posting would be lost with them.
CREATE TABLE round_standings_posts (
    round_id    INTEGER PRIMARY KEY
                    REFERENCES rounds(id),
    division_id INTEGER NOT NULL
                    REFERENCES divisions(id),
    -- The message carrying each championship, and the chunk list of every message it occupies,
    -- as session_results_posts' above.
    standings_message_id              INTEGER,
    constructor_standings_message_id  INTEGER,
    standings_message_ids             TEXT,
    constructor_standings_message_ids TEXT,
    -- The channel each championship was posted in, as session_results_posts' above.
    standings_message_channel_id             INTEGER,
    constructor_standings_message_channel_id INTEGER
);

-- classification_posts: the opening and final classifications a division's standings channel was
-- posted, one row for each occasion, so that switching results off can take down the opening one
-- (a final classification belongs to a completed season, which the purge never reads). Neither
-- classification replaces a round's standings or is reached by a standings sync, and neither has
-- a round to key it by: the row is keyed by the division and the occasion. The ids are kept as
-- round_standings_posts' are.
CREATE TABLE classification_posts (
    division_id INTEGER NOT NULL
                    REFERENCES divisions(id),
    occasion    TEXT NOT NULL
                    CHECK (occasion IN ('SEASON_OPENING', 'SEASON_FINAL')),
    standings_message_id              INTEGER,
    constructor_standings_message_id  INTEGER,
    standings_message_ids             TEXT,
    constructor_standings_message_ids TEXT,
    standings_message_channel_id             INTEGER,
    constructor_standings_message_channel_id INTEGER,
    PRIMARY KEY (division_id, occasion)
);

-- called_off_notes: the note results posted of a round or a division called off, kept so that
-- switching results off can take it down. One row for the posting, keyed by what was called off:
-- a division's (round_id NULL) or a round's (both set), and by the kind of channel it was posted
-- in: the results channel or the standings channel. A season's note is not recorded, the purge
-- reading the live season alone.
CREATE TABLE called_off_notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    division_id INTEGER NOT NULL
                    REFERENCES divisions(id),
    round_id    INTEGER
                    REFERENCES rounds(id),
    channel_id  TEXT    NOT NULL,
    message_id  TEXT    NOT NULL,
    channel_kind TEXT   NOT NULL  -- 'results' | 'standings': the channel the note was posted in
);

-- One note for each thing called off in each kind of channel: the posting replaces an earlier row
-- of its own.
CREATE UNIQUE INDEX uq_called_off_notes_target
    ON called_off_notes(division_id, IFNULL(round_id, 0), channel_kind);

-- team_standings_snapshots
CREATE TABLE team_standings_snapshots (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id            INTEGER NOT NULL
                            REFERENCES rounds(id),
    division_id         INTEGER NOT NULL
                            REFERENCES divisions(id),
    team_instance_id    INTEGER NOT NULL REFERENCES team_instances(id),
    standing_position   INTEGER NOT NULL,
    total_points        INTEGER NOT NULL DEFAULT 0,
    finish_counts       TEXT    NOT NULL DEFAULT '{}',
    first_finish_rounds TEXT    NOT NULL DEFAULT '{}',
    UNIQUE (round_id, division_id, team_instance_id)
);

-- round_submission_channels
CREATE TABLE round_submission_channels (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id   INTEGER NOT NULL
                   REFERENCES rounds(id),
    channel_id INTEGER NOT NULL,
    created_at TEXT    NOT NULL,
    closed     INTEGER NOT NULL DEFAULT 0, in_penalty_review INTEGER NOT NULL DEFAULT 0, results_posted   INTEGER NOT NULL DEFAULT 0, prompt_message_id INTEGER, resubmitting               INTEGER NOT NULL DEFAULT 0, resubmit_prompt_message_id INTEGER, resubmit_started_by INTEGER,
    -- appeals_prompt_message_id: the appeals review's prompt in the submission channel, saved with
    -- its post, so that a prompt put back after a restart takes the old one down.
    appeals_prompt_message_id INTEGER,
    -- approval_message_id: the report stage's approval question in the submission channel, saved
    -- with its post, so that a staging on a review built afresh withdraws it.
    approval_message_id INTEGER,
    -- prompt_message_ids, appeals_prompt_message_ids, approval_message_ids: every message of the
    -- prompt, of the appeals prompt and of the approval question, as a JSON list in the order
    -- posted, since each runs to as many messages as its text needs. The column without the "s"
    -- holds the LAST part, the one carrying the buttons (not the first, as results_message_ids
    -- does), which a button's refusal on a replaced message compares.
    prompt_message_ids TEXT,
    appeals_prompt_message_ids TEXT,
    approval_message_ids TEXT,
    -- resubmission_change: the change that started the round's latest resubmission, which each of
    -- its pickers is recorded under, so that a picker an earlier resubmission left cannot choose
    -- in a later one.
    resubmission_change INTEGER,
    -- waiting_message_id: the message saying that the round's initial results cannot be posted
    -- yet, saved with its post, so that it is taken down or replaced.
    waiting_message_id INTEGER,
    -- waiting_for: the numbers of the rounds that message names, such as '2,3'. Numbers, not ids,
    -- so that a renumbering replaces the message too.
    waiting_for TEXT,
    UNIQUE (round_id)
);

-- config_choices: each points-configuration picker standing in a submission channel, saved with
-- its post, so that entering its session takes down every other picker for it, and the end of a
-- resubmission takes down its own. Results deletes its rows itself, with no cascade.
CREATE TABLE config_choices (
    message_id   INTEGER PRIMARY KEY,
    channel_id   INTEGER NOT NULL,
    round_id     INTEGER NOT NULL
                     REFERENCES rounds(id),
    session_type TEXT    NOT NULL,
    resubmission INTEGER NOT NULL DEFAULT 0,
    -- resubmission_change: for a resubmission's picker, the change that started that resubmission
    -- (round_submission_channels.resubmission_change as the picker was recorded).
    resubmission_change INTEGER
);

-- tracks
CREATE TABLE tracks (
    id       INTEGER PRIMARY KEY NOT NULL,
    name     TEXT    NOT NULL UNIQUE,
    gp_name  TEXT    NOT NULL,
    location TEXT    NOT NULL,
    country  TEXT    NOT NULL,
    mu       REAL    NOT NULL,
    sigma    REAL    NOT NULL
);

-- driver_round_attendance
CREATE TABLE driver_round_attendance (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id           INTEGER NOT NULL
                           REFERENCES rounds(id),
    division_id        INTEGER NOT NULL
                           REFERENCES divisions(id),
    driver_profile_id  INTEGER NOT NULL
                           REFERENCES driver_profiles(id),
    -- seat_kind: the seat the driver held in the division for the round, as settled at the
    -- check-in's deadline: recorded when the row is opened (by the call's roster, or by the
    -- driver's own answer for one placed after the call) and taken once more at the deadline,
    -- NOT_SEATED for a driver called who held no seat by then; a record of that seat, never a
    -- copy kept in step with the seats. Scoring goes by it.
    seat_kind          TEXT    NOT NULL
                           CHECK (seat_kind IN ('FULL_TIME', 'RESERVE', 'NOT_SEATED')),
    rsvp_status        TEXT    NOT NULL DEFAULT 'NO_RSVP',
    accepted_at        TEXT,
    assigned_team_id   INTEGER REFERENCES team_instances(id),
    is_standby         INTEGER NOT NULL DEFAULT 0,
    attended           INTEGER, points_awarded   INTEGER, total_points_after INTEGER,
    -- sanction: the kind of sanction applied to the driver, noted on their latest scored row up to
    -- the round it was judged at, kept so every later sheet of the division can mark it while it
    -- stands (NULL where none was noted). sanction_also: the second kind where the row carries
    -- two, a driver moved to Reserve and then sacked on the same total keeping both notes.
    sanction           TEXT    CHECK (sanction IN ('AUTORESERVE', 'AUTOSACK')),
    sanction_also      TEXT    CHECK (sanction_also IN ('AUTORESERVE', 'AUTOSACK')),
    -- total_cap: the auto-sack limit at a return after an auto-sack, less one. Written on the
    -- driver's rows in the division from their latest scored row at the return through the last
    -- round raced before it; their total through each such row is held to it, whatever re-scores
    -- it, so a round raced before the return never takes them past it. A recorded fact, never a
    -- copy of anything, and never raised once set. NULL where none.
    total_cap          INTEGER,
    -- sack_returned_at: on a row noting AUTOSACK, the moment the driver was seated again in the
    -- division, as ISO 8601 with its UTC offset. NULL while the sack stands unanswered.
    sack_returned_at   TEXT,
    UNIQUE (round_id, division_id, driver_profile_id),
    CHECK (sack_returned_at IS NULL OR sanction IS 'AUTOSACK' OR sanction_also IS 'AUTOSACK')
);
CREATE INDEX idx_dra_round_division
    ON driver_round_attendance (round_id, division_id);

-- rsvp_embed_messages
CREATE TABLE rsvp_embed_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id    INTEGER NOT NULL
                    REFERENCES rounds(id),
    division_id INTEGER NOT NULL
                    REFERENCES divisions(id),
    message_id  TEXT    NOT NULL,
    channel_id  TEXT    NOT NULL,
    posted_at   TEXT    NOT NULL,
    -- last_notice_msg_ids, distribution_msg_ids: JSON array of every message of each post, in order.
    last_notice_msg_ids TEXT, distribution_msg_ids TEXT,
    last_notice_channel_id TEXT, distribution_channel_id TEXT, deadline_run_at TEXT,
    UNIQUE (round_id, division_id)
);

-- qualifying_session_results
CREATE TABLE qualifying_session_results (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_result_id   INTEGER NOT NULL
                            REFERENCES session_results(id)
                            ON DELETE CASCADE,
    driver_user_id      INTEGER NOT NULL,
    -- The division's team the entry drove for, never its Discord role: a role is resolved
    -- to the team once, when typed, so a team given another role keeps its results.
    team_instance_id    INTEGER NOT NULL REFERENCES team_instances(id),
    finishing_position  INTEGER NOT NULL,
    outcome             TEXT    NOT NULL DEFAULT 'CLASSIFIED',
    tyre                TEXT,
    -- Absolute best-lap time string, e.g. "1:23.456".
    -- DNS/DNF/DSQ drivers carry their outcome literal here instead.
    best_lap            TEXT,
    points_awarded      INTEGER NOT NULL DEFAULT 0,
    driver_profile_id   INTEGER
);
CREATE INDEX idx_qsr_session
    ON qualifying_session_results(session_result_id);

-- race_session_results
CREATE TABLE race_session_results (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_result_id           INTEGER NOT NULL
                                    REFERENCES session_results(id)
                                    ON DELETE CASCADE,
    driver_user_id              INTEGER NOT NULL,
    -- The division's team, as in qualifying_session_results.
    team_instance_id            INTEGER NOT NULL REFERENCES team_instances(id),
    finishing_position          INTEGER NOT NULL,
    outcome                     TEXT    NOT NULL DEFAULT 'CLASSIFIED',
    -- base_time_ms: race time in ms with ingame penalties already subtracted.
    -- NULL for lapped drivers, DNF, DNS, DSQ.
    base_time_ms                INTEGER,
    -- laps_behind: populated for "+N Laps" classified drivers; NULL otherwise.
    laps_behind                 INTEGER,
    -- ingame_time_penalties_ms: time penalty applied by the game (submitted at
    -- result entry). 0 when the submitted field was "N/A".
    ingame_time_penalties_ms    INTEGER NOT NULL DEFAULT 0,
    -- postrace_time_penalties_ms: added/removed by the steward penalty wizard.
    postrace_time_penalties_ms  INTEGER NOT NULL DEFAULT 0,
    -- appeal_time_penalties_ms: added/removed by the appeals phase.
    appeal_time_penalties_ms    INTEGER NOT NULL DEFAULT 0,
    fastest_lap                 TEXT,
    fastest_lap_bonus           INTEGER NOT NULL DEFAULT 0,
    points_awarded              INTEGER NOT NULL DEFAULT 0,
    driver_profile_id           INTEGER
);
CREATE INDEX idx_rsr_session
    ON race_session_results(session_result_id);

-- penalty_records
CREATE TABLE "penalty_records" (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    race_result_id          INTEGER REFERENCES race_session_results(id),
    qual_result_id          INTEGER REFERENCES qualifying_session_results(id),
    penalty_type            TEXT    NOT NULL,
    time_seconds            INTEGER,
    description             TEXT    NOT NULL,
    justification           TEXT    NOT NULL,
    applied_by              TEXT    NOT NULL,
    applied_at              TEXT    NOT NULL,
    announcement_channel_id TEXT,
    -- announcement_message_id: the verdict announcement itself, so an amendment can
    -- replace it rather than leaving a decision that contradicts the classification it
    -- was applied to. NULL where no announcement id was recorded; such a verdict
    -- cannot be replaced, and a takedown passes over it.
    announcement_message_id TEXT,
    -- The chunk list of that announcement, as elsewhere.
    announcement_message_ids TEXT
);

-- appeal_records
CREATE TABLE "appeal_records" (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    race_result_id          INTEGER REFERENCES race_session_results(id),
    qual_result_id          INTEGER REFERENCES qualifying_session_results(id),
    status                  TEXT    NOT NULL DEFAULT 'UPHELD',
    penalty_type            TEXT    NOT NULL,
    time_seconds            INTEGER,
    description             TEXT    NOT NULL,
    justification           TEXT    NOT NULL,
    submitted_by            TEXT    NOT NULL,
    submitted_at            TEXT    NOT NULL,
    announcement_channel_id TEXT,
    -- announcement_message_id: the verdict announcement itself, so an amendment can
    -- replace it rather than leaving a decision that contradicts the classification it
    -- was applied to. NULL where no announcement id was recorded; such a verdict
    -- cannot be replaced, and a takedown passes over it.
    announcement_message_id TEXT,
    -- The chunk list of that announcement, as elsewhere.
    announcement_message_ids TEXT
);

-- verdict_banner_messages: the banner that heads a round's run of verdict announcements.
-- A banner is a message of its own, above the cards, and belongs to no verdict record — so
-- an amendment re-announcing a round could take its verdicts down and not the banner over
-- them, leaving a header above empty space and posting a fresh one below. One row per
-- banner posted; the replay deletes the round's and records what it posts in their place.
-- heads_sanctions: set once an attendance sanction card is posted beneath the banner. Those
-- cards are recorded nowhere else and no replay takes them down, so a banner heading one is
-- never taken down either (decided 2026-09-21).
CREATE TABLE verdict_banner_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id        INTEGER NOT NULL REFERENCES rounds(id),
    channel_id      TEXT    NOT NULL,
    message_id      TEXT    NOT NULL,
    posted_at       TEXT    NOT NULL,
    heads_sanctions INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_verdict_banner_round ON verdict_banner_messages(round_id);

-- attendance_pardons
CREATE TABLE "attendance_pardons" (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    attendance_id  INTEGER NOT NULL
                   REFERENCES driver_round_attendance(id) ON DELETE CASCADE,
    pardon_type    TEXT    NOT NULL CHECK (pardon_type IN ('NO_RSVP', 'ABSENT', 'NO_SHOW')),
    justification  TEXT    NOT NULL,
    granted_by     INTEGER NOT NULL,
    granted_at     TEXT    NOT NULL,
    UNIQUE (attendance_id, pardon_type)
);

-- check_in_answers: every press of a check-in button by a driver holding an attendance row,
-- kept beside the earlier ones, so a manager can say what a driver answered and when (#725).
--   answer         one of attendance's CheckInAnswer; a test ties the list to the enum.
--   answered_at    the moment the button was pressed (the form's read time for a test-mode entry),
--                  ISO 8601 with its UTC offset.
--   refused        NULL where the press was recorded as the driver's answer; otherwise why it was
--                  not, as an RsvpOutcome name (UNCHANGED, LOCKED_AT_DEADLINE, LOCKED_ACCEPTED or
--                  LOCKED_AT_START). No CHECK: the values live in RsvpOutcome.
--   judged_against the moment the press was compared with, as the lock used it (the deadline, or
--                  the round's start for a reserve who had not accepted); a record of that
--                  judgement, not a copy to keep in step. NULL for a test-mode form entry, which
--                  no lock judges.
CREATE TABLE check_in_answers (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    attendance_id   INTEGER NOT NULL
                    REFERENCES driver_round_attendance(id) ON DELETE CASCADE,
    answer          TEXT    NOT NULL CHECK (answer IN ('ACCEPTED', 'TENTATIVE', 'DECLINED')),
    answered_at     TEXT    NOT NULL,
    refused         TEXT,
    judged_against  TEXT
);
CREATE INDEX idx_check_in_answers_attendance ON check_in_answers (attendance_id);

-- divisions
CREATE TABLE "divisions" (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id           INTEGER NOT NULL REFERENCES seasons(id) ON DELETE CASCADE,
    name                TEXT    NOT NULL,
    mention_role_id     INTEGER NOT NULL,
    forecast_channel_id INTEGER,
    status              TEXT    NOT NULL DEFAULT 'SETUP'
                            CHECK (status IN ('SETUP', 'ACTIVE', 'FINISHED', 'CANCELLED')),
    tier                INTEGER NOT NULL DEFAULT 1,
    lineup_channel_id   INTEGER,
    calendar_channel_id INTEGER,
    lineup_message_id   INTEGER,
    lineup_message_channel_id INTEGER,
    -- calendar_message_ids: JSON array of every message the calendar stands in, in order.
    calendar_message_ids TEXT,
    calendar_message_channel_id INTEGER,
    UNIQUE (season_id, name COLLATE NOCASE)
);

-- rounds
CREATE TABLE "rounds" (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    division_id     INTEGER NOT NULL,
    round_number    INTEGER NOT NULL,
    format          TEXT    NOT NULL,  -- NORMAL | SPRINT | MYSTERY | ENDURANCE
    track_name      TEXT,
    scheduled_at    TEXT    NOT NULL,  -- ISO 8601 UTC with its offset, e.g. 2025-06-15T18:00:00+00:00
    phase1_done     INTEGER NOT NULL DEFAULT 0,  -- weather's: 1 while a Phase 1 forecast's draw stands
    phase2_done     INTEGER NOT NULL DEFAULT 0,
    phase3_done     INTEGER NOT NULL DEFAULT 0,
    mystery_notice_given INTEGER NOT NULL DEFAULT 0,  -- weather's: 1 once a mystery round's notice is
                                                      -- recorded; it is no forecast, so no phase flag
    cancellation_note_given INTEGER NOT NULL DEFAULT 0,  -- weather's: 1 once the note of a round called
                                                         -- off is posted, or its forecasts are deleted
    checkin_cleared INTEGER NOT NULL DEFAULT 0,  -- 1 once no call is owed: the check-in cleanup has run,
                                                 -- or a restart gave up a call whose deadline had passed
    not_held        INTEGER NOT NULL DEFAULT 0,  -- 1 where the round ended CANCELLED because every session
                                                 -- was entered as not held, not because it was called off
    lineup_recorded_for TEXT,                    -- the moment (scheduled_at) round_lineups was recorded
                                                 -- for; NULL until the round starts
    status          TEXT    NOT NULL DEFAULT 'NOT_RUN'
                        CHECK (status IN ('NOT_RUN', 'AWAITING_RESULTS',
                                          'AWAITING_REPORT_VERDICTS',
                                          'AWAITING_APPEAL_VERDICTS',
                                          'FINAL', 'CANCELLED')),
    FOREIGN KEY (division_id) REFERENCES divisions(id)
);
CREATE INDEX idx_rounds_division ON rounds(division_id);

-- season_signup_config
CREATE TABLE season_signup_config (
    season_id            INTEGER PRIMARY KEY REFERENCES seasons(id),
    time_type            TEXT    NOT NULL,
    time_image_required  INTEGER NOT NULL,
    -- JSON array of {"slot_id": "Mon_19_00", "day_of_week": 1, "time_hhmm": "19:00"}
    slots_json           TEXT    NOT NULL DEFAULT '[]',
    captured_at          TEXT    NOT NULL
);

-- driver_division_memberships
CREATE TABLE driver_division_memberships (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id         INTEGER NOT NULL REFERENCES seasons(id) ON DELETE CASCADE,
    division_id       INTEGER NOT NULL REFERENCES divisions(id) ON DELETE CASCADE,
    driver_profile_id INTEGER NOT NULL REFERENCES driver_profiles(id) ON DELETE CASCADE,
    UNIQUE (season_id, division_id, driver_profile_id)
);

-- round_lineups: who held a confirmed seat of the round's division, and in which team, as the
-- round started. A record of that moment, never a copy kept in step with the seats.
CREATE TABLE round_lineups (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id          INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
    driver_profile_id INTEGER NOT NULL REFERENCES driver_profiles(id) ON DELETE CASCADE,
    team_instance_id  INTEGER NOT NULL REFERENCES team_instances(id) ON DELETE CASCADE,
    kept              INTEGER NOT NULL DEFAULT 0,  -- 1 for a driver who was in a session a restart
                                                   -- cleared: recording again leaves the row
    UNIQUE (round_id, driver_profile_id)
);

-- weather_pipeline_config
CREATE TABLE "weather_pipeline_config" (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    phase_1_days  INTEGER NOT NULL DEFAULT 5,
    phase_2_days  INTEGER NOT NULL DEFAULT 2,
    phase_3_hours INTEGER NOT NULL DEFAULT 2
);

-- attendance_config
CREATE TABLE "attendance_config" (
    id                       INTEGER PRIMARY KEY CHECK (id = 1),
    module_enabled           INTEGER NOT NULL DEFAULT 0,
    rsvp_notice_days         INTEGER NOT NULL DEFAULT 5,
    rsvp_last_notice_hours   INTEGER NOT NULL DEFAULT 24,
    rsvp_deadline_hours      INTEGER NOT NULL DEFAULT 2,
    no_rsvp_penalty          INTEGER NOT NULL DEFAULT 1,
    absent_penalty           INTEGER NOT NULL DEFAULT 1,
    no_show_penalty          INTEGER NOT NULL DEFAULT 1,
    autoreserve_threshold    INTEGER,
    autosack_threshold       INTEGER
);

-- attendance_division_config
CREATE TABLE "attendance_division_config" (
    division_id            INTEGER PRIMARY KEY
                               REFERENCES divisions(id),
    rsvp_channel_id        TEXT,
    attendance_channel_id  TEXT,
    -- attendance_message_ids: JSON array of every message the live sheet stands in, in order.
    attendance_message_ids TEXT,
    attendance_message_channel_id TEXT
);

-- image_aspect_toggles
CREATE TABLE "image_aspect_toggles" (
    aspect   TEXT    PRIMARY KEY,
    enabled  INTEGER NOT NULL DEFAULT 0
);

-- image_config
CREATE TABLE "image_config" (
    id                               INTEGER PRIMARY KEY CHECK (id = 1),
    module_enabled                   INTEGER NOT NULL DEFAULT 0,

    -- Template location. Templates have no packaged fallback tier.
    template_directory               TEXT NOT NULL DEFAULT 'resources/defaults/templates',
    calendar_template                TEXT NOT NULL DEFAULT 'calendar_template.svg',
    lineup_template                  TEXT NOT NULL DEFAULT 'lineup_template.svg',
    results_qualifying_template      TEXT NOT NULL DEFAULT 'results_qualifying_template.svg',
    results_race_template            TEXT NOT NULL DEFAULT 'results_race_template.svg',
    standings_drivers_template       TEXT NOT NULL DEFAULT 'standings_drivers_template.svg',
    standings_constructors_template  TEXT NOT NULL DEFAULT 'standings_constructors_template.svg',
    attendance_template              TEXT NOT NULL DEFAULT 'attendance_template.svg',
    rsvp_template                    TEXT NOT NULL DEFAULT 'rsvp_template.svg',
    weather_p1_template              TEXT NOT NULL DEFAULT 'weather_p1_template.svg',
    weather_p2_template              TEXT NOT NULL DEFAULT 'weather_p2_template.svg',
    weather_p3_template              TEXT NOT NULL DEFAULT 'weather_p3_template.svg',
    weather_p2_sprint_template       TEXT NOT NULL DEFAULT 'weather_p2_sprint_template.svg',
    weather_p3_sprint_template       TEXT NOT NULL DEFAULT 'weather_p3_sprint_template.svg',
    weather_mystery_template         TEXT NOT NULL DEFAULT 'weather_mystery_template.svg',
    verdicts_template                TEXT NOT NULL DEFAULT 'verdicts_template.svg',
    verdict_banner_template          TEXT NOT NULL DEFAULT 'verdict_banner_template.svg',

    -- Asset location. A league's own folder; the packaged tier answers every miss.
    track_image_directory            TEXT NOT NULL DEFAULT 'resources/league/tracks',
    team_image_directory             TEXT NOT NULL DEFAULT 'resources/league/teams',
    flag_directory                   TEXT NOT NULL DEFAULT 'resources/league/flags',
    driver_image_directory           TEXT NOT NULL DEFAULT 'resources/league/drivers',
    marker_directory                 TEXT NOT NULL DEFAULT 'resources/league/markers',
    weather_icon_directory           TEXT NOT NULL DEFAULT 'resources/league/weather',
    tyre_directory                   TEXT NOT NULL DEFAULT 'resources/league/tyres',
    division_logo_directory          TEXT NOT NULL DEFAULT 'resources/league/division-logos',

    -- Presentation preferences
    time_zone                        TEXT NOT NULL DEFAULT 'UTC',
    time_format                      TEXT NOT NULL DEFAULT '24H',
    date_format                      TEXT NOT NULL DEFAULT 'DDD_DD_MON_YYYY',
    fastest_lap_colour               TEXT NOT NULL DEFAULT '#A020F0',
    per_tier_colour_enabled          INTEGER NOT NULL DEFAULT 0,

    -- Whether a driver's nationality is accepted at all: given in the signup wizard, or set by
    -- a league manager. On by default; the league's setting whether the module is on or off.
    nationality_accepted             INTEGER NOT NULL DEFAULT 1,

    -- Driver portraits
    use_pfp                          INTEGER NOT NULL DEFAULT 0,
    pfp_prerender                    INTEGER NOT NULL DEFAULT 1,
    pfp_daily                        INTEGER NOT NULL DEFAULT 0,
    pfp_daily_time                   TEXT    NOT NULL DEFAULT '03:00'
);

-- image_season_config
-- Whether a season accepted a driver's nationality, kept when its configuration is confirmed
-- (the image module's `configuration_confirmed` subscriber) and deleted with the season. The
-- season's history: nothing reads it yet.
CREATE TABLE image_season_config (
    season_id            INTEGER PRIMARY KEY REFERENCES seasons(id),
    nationality_accepted INTEGER NOT NULL,
    captured_at          TEXT    NOT NULL
);

-- image_tier_colour
CREATE TABLE "image_tier_colour" (
    division_slug  TEXT NOT NULL,
    slot           TEXT NOT NULL,
    colour         TEXT NOT NULL,
    PRIMARY KEY (division_slug, slot)
);

-- driver_portraits
CREATE TABLE "driver_portraits" (
    discord_user_id  TEXT PRIMARY KEY,
    avatar_key       TEXT NOT NULL
);

-- results_module_config
CREATE TABLE "results_module_config" (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    module_enabled INTEGER NOT NULL DEFAULT 0,
    -- How many rounds' standings a standings channel keeps (results' StandingsKept): every
    -- round's, or only the latest. The league's setting, kept when the module is switched off.
    standings_kept TEXT    NOT NULL DEFAULT 'EVERY_ROUND'
        CHECK (standings_kept IN ('EVERY_ROUND', 'LATEST'))
);

-- points_config_store
CREATE TABLE "points_config_store" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    config_name TEXT    NOT NULL UNIQUE
);

-- round_amend_channels
CREATE TABLE "round_amend_channels" (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id     INTEGER NOT NULL REFERENCES rounds(id),
    channel_id   INTEGER NOT NULL,
    -- session_types: the sessions this amendment re-enters, as a JSON array of session-type
    -- values in running order. One amendment covers any number of a round's sessions,
    -- its reports and appeals being reviewed for them together, as a round's are.
    session_types TEXT   NOT NULL,
    created_at   TEXT    NOT NULL,
    -- pre_amendment_state: the round as it stood before stage one overwrote it, as JSON.
    -- The amendment's first stage commits the corrected classification, so an
    -- amendment abandoned before its last stage is approved leaves the round scored one way
    -- and posted another. This is what the revert puts back: for each amended session, its
    -- header, its driver rows, and its verdict records whole. NULL until stage one has
    -- written, and cleared when the amendment completes.
    pre_amendment_state TEXT,
    -- expires_at: when an unapproved amendment is reverted. The stages have no timeout of
    -- their own, so without this a manager who walks away leaves the round on "Provisional
    -- Results" for ever.
    expires_at   TEXT,
    -- closed_at: set where the amendment has finished but its channel could not be deleted,
    -- the guild or the channel being out of cache. The row is the only thing that names
    -- the channel, so restart recovery finds an orphan by no other route and it is kept for
    -- that — but it no longer describes an amendment in progress, and nothing treats it as one.
    closed_at   TEXT,
    -- superseded_announcements: the verdict announcements standing in the channel when the
    -- amendment's report stage was approved, as JSON. That stage deletes the round's
    -- verdict records and writes the approved set back, so the message ids of the announcements
    -- to be taken down are gone by the time the final stage re-announces — noted here first.
    superseded_announcements TEXT,
    -- started_by: the Discord user id of the member who opened the amendment, so that the sweep
    -- reverting one that lapsed can name them in the log channel. NULL only where a row was
    -- written without it, which the command never does.
    started_by   INTEGER,
    -- reports_approved_at: when the amendment's report stage was approved. NULL until then.
    -- The stage's approval is a change on the queue, which keeps nothing in memory, so the row
    -- is what says the report stage is done and the pardons close with it.
    reports_approved_at TEXT,
    -- reports_approved_by: the Discord user id of the member who approved the report stage, for
    -- the audit's account of the amendment once its last stage is approved. NULL until then.
    reports_approved_by INTEGER,
    -- prompt_posted_at: when the amendment's latest prompt was shown in its channel. The
    -- amendment's five minutes run from it, not from when the paste was asked for, so a prompt
    -- that waited behind other work on the queue does not use up the manager's time. NULL until
    -- the prompt is up.
    prompt_posted_at TEXT,
    -- One amendment of a round at a time; the command allows one per division besides.
    UNIQUE (round_id)
);

-- resubmission_drafts
-- A resubmission's pastes, held until the last swaps the round's results. Each paste is a
-- turn on the change queue, which keeps nothing in memory, so the session the resubmission
-- expects next is read from here: the first with no draft. status is ACTIVE, or CANCELLED where
-- the paste said the session was cancelled. config_name is NULL while the points configuration
-- is still to be chosen, and the session is then expected again.
CREATE TABLE resubmission_drafts (
    round_id     INTEGER NOT NULL REFERENCES rounds(id),
    session_type TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'ACTIVE',
    rows_json    TEXT    NOT NULL,
    config_name  TEXT,
    submitted_by INTEGER,
    PRIMARY KEY (round_id, session_type)
);

-- amend_drafts
-- An amendment's pastes, held as a resubmission's are, keyed by the amendment. The
-- amendment expects the first of its own session_types with no draft; config_name is NULL while
-- the points configuration is still to be chosen.
CREATE TABLE amend_drafts (
    amend_id     INTEGER NOT NULL REFERENCES round_amend_channels(id) ON DELETE CASCADE,
    session_type TEXT    NOT NULL,
    rows_json    TEXT    NOT NULL,
    config_name  TEXT,
    PRIMARY KEY (amend_id, session_type)
);

-- review_lock_warnings
-- The "channel locked during penalty review" warning a round's submission channel carries until
-- its eight seconds are up. The warning is a message the bot posted by a job, and the timer
-- that takes it down is armed by a job of its own, so the row is what the timer finds when it
-- fires: with the row gone, there is nothing to take down. due_at is when the timer was armed for.
CREATE TABLE review_lock_warnings (
    message_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    due_at     TEXT    NOT NULL
);

-- signup_module_settings
CREATE TABLE "signup_module_settings" (
    id                      INTEGER PRIMARY KEY CHECK (id = 1),
    time_type               TEXT    NOT NULL DEFAULT 'TIME_TRIAL',
    time_image_required     INTEGER NOT NULL DEFAULT 1
);

-- signup_module_config
CREATE TABLE "signup_module_config" (
    id                          INTEGER PRIMARY KEY CHECK (id = 1),
    signup_channel_id           INTEGER,
    signups_open                INTEGER NOT NULL DEFAULT 0,
    -- signup_button_message_id: the information message's LAST part, the one carrying the Sign Up
    -- button. signup_button_message_ids: every part of it, as a JSON list in the order posted,
    -- since the message runs to as many messages as its text needs; NULL where a row was kept
    -- before the list was, which reads as the button's message alone.
    signup_button_message_id    INTEGER,
    signup_button_message_ids   TEXT,
    selected_tracks_json        TEXT    NOT NULL DEFAULT '[]',
    signup_closed_message_id    INTEGER,
    close_at                    TEXT,
    -- The channel each of the two posts was made in, so that a signup channel moved afterwards
    -- never sends a deletion to the wrong one. NULL where none was recorded; the present signup
    -- channel is then taken.
    signup_button_message_channel_id INTEGER,
    signup_closed_message_channel_id INTEGER
);

-- signup_wizard_records
CREATE TABLE "signup_wizard_records" (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    discord_user_id             TEXT    NOT NULL UNIQUE,
    wizard_state                TEXT    NOT NULL DEFAULT 'UNENGAGED',
    signup_channel_id           INTEGER,
    -- Configuration snapshot captured at wizard start (JSON)
    config_snapshot_json        TEXT,
    -- Draft answers accumulated during collection (JSON object)
    draft_answers_json          TEXT    NOT NULL DEFAULT '{}',
    -- Index into the lap-time steps when collecting multi-track times
    current_lap_track_index     INTEGER NOT NULL DEFAULT 0,
    -- Timestamp of last wizard activity, used for inactivity timeout
    last_activity_at            TEXT    NOT NULL,
    created_at                  TEXT    NOT NULL,
    -- When the correction choices a manager asked for were posted in the driver's channel: the
    -- five minutes to choose run from then. NULL while no correction is awaited.
    correction_offered_at       TEXT,
    -- The message carrying the latest correction choices, so that a press on the choices of an
    -- earlier request is told apart. NULL while none is recorded.
    correction_choices_message_id INTEGER,
    -- When the hold on the driver's signup channel runs out: its deletion is due from then and
    -- not before. NULL while the channel is not held.
    held_until                  TEXT,
    -- The message carrying the buttons of the driver's latest review panel, so that a press on a
    -- panel a fresh one replaced is told apart. NULL while none is recorded.
    review_panel_message_id     INTEGER
);
CREATE INDEX idx_signup_wizard_channel
    ON signup_wizard_records(signup_channel_id);

-- signup_availability_slots
CREATE TABLE "signup_availability_slots" (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    day_of_week     INTEGER NOT NULL,
    time_hhmm       TEXT    NOT NULL,
    UNIQUE(day_of_week, time_hhmm)
);

-- signup_windows
CREATE TABLE "signup_windows" (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id            INTEGER NOT NULL REFERENCES seasons(id),
    selected_tracks_json TEXT    NOT NULL DEFAULT '[]',
    close_at             TEXT,
    opened_at            TEXT    NOT NULL,
    closed_at            TEXT
);
CREATE INDEX idx_signup_windows_season ON signup_windows(season_id);
-- A season has one open window at a time, so the close time and the close are written to that
-- window alone: a second is refused while one has no closing.
CREATE UNIQUE INDEX idx_signup_windows_one_open ON signup_windows(season_id) WHERE closed_at IS NULL;

-- signup_records
CREATE TABLE "signup_records" (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    season_id             INTEGER REFERENCES seasons(id),
    window_id             INTEGER REFERENCES signup_windows(id) ON DELETE SET NULL,
    discord_user_id       TEXT    NOT NULL,
    discord_username      TEXT,
    server_display_name   TEXT,
    nationality           TEXT,
    platform              TEXT,
    platform_id           TEXT,
    availability_slot_ids TEXT,       -- JSON array of durable slot ids ("Mon_19_00")
    driver_type           TEXT,
    preferred_teams       TEXT,       -- JSON array of team names in selection order
    preferred_teammate    TEXT,
    lap_times_json        TEXT,       -- JSON object: {track_id: "M:ss.mss"}
    notes                 TEXT,
    total_lap_ms          INTEGER,
    created_at            TEXT    NOT NULL,
    approved              INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_signup_records_account ON signup_records(discord_user_id);
CREATE INDEX idx_signup_records_season
    ON signup_records(season_id, discord_user_id);

-- driver_profiles
CREATE TABLE "driver_profiles" (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    discord_user_id    TEXT    NOT NULL UNIQUE,
    current_state      TEXT    NOT NULL,
    former_driver      INTEGER NOT NULL DEFAULT 0,
    is_test_driver     INTEGER NOT NULL DEFAULT 0,
    test_display_name  TEXT,
    nationality        TEXT
);

-- driver_accounts
CREATE TABLE "driver_accounts" (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_profile_id INTEGER NOT NULL REFERENCES driver_profiles(id) ON DELETE CASCADE,
    discord_user_id   TEXT    NOT NULL UNIQUE
);
CREATE INDEX idx_driver_accounts_profile ON driver_accounts(driver_profile_id);

-- driver_history_entries
CREATE TABLE "driver_history_entries" (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    discord_user_id      TEXT,
    driver_profile_id    INTEGER REFERENCES driver_profiles(id) ON DELETE SET NULL,
    season_number        INTEGER NOT NULL,
    division_name        TEXT    NOT NULL,
    division_tier        INTEGER NOT NULL DEFAULT 0,
    final_position       INTEGER NOT NULL DEFAULT 0,
    final_points         INTEGER NOT NULL DEFAULT 0,
    points_gap_to_winner INTEGER NOT NULL DEFAULT 0,
    cancelled            INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX idx_driver_history_unique
    ON driver_history_entries(driver_profile_id, season_number, division_name);
CREATE INDEX idx_driver_history_identity
    ON driver_history_entries(discord_user_id);

-- default_teams
CREATE TABLE "default_teams" (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    -- The shorthand, as on team_instances.
    name       TEXT    NOT NULL UNIQUE,
    full_name  TEXT    NOT NULL,
    max_seats  INTEGER NOT NULL DEFAULT 2,
    is_reserve INTEGER NOT NULL DEFAULT 0
);
-- The list ships holding the Reserve team alone: no change adds it, and none may remove it.
INSERT INTO default_teams (name, full_name, max_seats, is_reserve) VALUES ('Reserve', 'Reserve', -1, 1);

-- team_role_configs
CREATE TABLE "team_role_configs" (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    team_name   TEXT    NOT NULL UNIQUE,
    role_id     INTEGER NOT NULL,
    updated_at  TEXT    NOT NULL
);
-- A role belongs to one team only: a submission names a team by its role.
CREATE UNIQUE INDEX uq_team_role_configs_role_id ON team_role_configs(role_id);

-- seasons
CREATE TABLE "seasons" (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    start_date     TEXT    NOT NULL,  -- ISO date YYYY-MM-DD
    status         TEXT    NOT NULL DEFAULT 'SETUP',  -- SETUP | ACTIVE | COMPLETED | CANCELLED
    season_number  INTEGER NOT NULL DEFAULT 0,
    game_edition   INTEGER NOT NULL DEFAULT 0,
    stage          TEXT
);
CREATE UNIQUE INDEX idx_seasons_one_live
    ON seasons((1))
    WHERE status IN ('SETUP', 'ACTIVE');

-- audit_entries
CREATE TABLE "audit_entries" (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id     INTEGER NOT NULL,
    actor_name   TEXT    NOT NULL,
    division_id  INTEGER,
    change_type  TEXT    NOT NULL,
    old_value    TEXT    NOT NULL DEFAULT '',
    new_value    TEXT    NOT NULL DEFAULT '',
    timestamp    TEXT    NOT NULL
);

-- pending_messages
CREATE TABLE "pending_messages" (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id        INTEGER NOT NULL,
    content           TEXT    NOT NULL,
    failure_reason    TEXT    NOT NULL,
    enqueued_at       TEXT    NOT NULL,
    retry_count       INTEGER NOT NULL DEFAULT 0,
    last_attempted_at TEXT
);

-- open_confirmations
-- One row for each private confirmation a manager has open, noted as it is posted and deleted as
-- it ends, so that one left open when the bot stops is recorded as lapsed at the next start. `token`
-- is the panel's own; `member_named` is the member as the log channel names them, `what` the command
-- as the log names it, `detail` what the lapse says became of it. Written by the queue's
-- `confirmation.*` changes alone; a pack clears it, and a restore brings back none of it.
CREATE TABLE open_confirmations (
    token        TEXT    PRIMARY KEY,
    member_named TEXT    NOT NULL,
    member_id    INTEGER NOT NULL,
    what         TEXT    NOT NULL,
    detail       TEXT    NOT NULL
);

-- queued_changes
-- One row per change asked for, `id` being the order asked. `state` runs QUEUED -> RUNNING -> DONE,
-- or ends REFUSED, DROPPED or DISCARDED. A job that fails stops the queue at it, and the change
-- stays as it was: the stop is the job's, in its `failing_since`.
-- `actor_name` is str(member), as the audit records it; `actor_display` the display name, as the
-- log channel names a member. `what` is how the change's lines name it. `acknowledged_at` bounds
-- the update of the member's reply. `lane` is the lane the change runs on: `league`, or
-- `channel:<id>` for a conversation's own channel; each lane runs one change at a time and stops
-- alone, save `overtook_a_stop` below.
-- `overtook_a_stop` marks a change of a kind the queue lets run past its lane's own stopped head
-- (`ChangeType.overtakes_a_stop`): it is RUNNING beside that head, which stays RUNNING and
-- stopped, so the one-RUNNING-per-lane rule below is theirs alone and does not hold between them.
-- `work` says which kind of job the row is (`WorkKind`): a change with its chain of steps
-- (`STEPS`), or a save, a post or work on Discord, each with one step. `lane` is then the queue it
-- goes through, and the one-RUNNING-per-lane rule holds for `STEPS` alone. `name` is the job's own
-- name, `holds_up` whether anything waits behind it, and `due_at`, `place` and `part` a post's
-- order. One job waits for each post: a second asked while one waits adds none, and a post being
-- tried is `RUNNING`, so one asked then waits behind it. A try that fails puts the post back to
-- `QUEUED`. `turn` is a save's place in the one line of saves, across the queues, given once it is
-- ready; NULL for a save that still waits and for every other kind. `waits_for` is a JSON list of
-- the job names a save or a post waits for, NULL where it waits for none: the wait is over when no
-- unfinished post that holds its lane, save or work on Discord has such a name. `needed_by` is the
-- save a piece of work on Discord is done for, which that save waits for, and NULL for every other
-- row. `tell` is a JSON list of the saves whose replies speak of a post, NULL where none does.
-- `about` is what a post is about, and `called` what the lines call it; both are plain words to the
-- queue, NULL for every other row.
CREATE TABLE "queued_changes" (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    kind            TEXT    NOT NULL,
    dedup_key       TEXT    NOT NULL,
    payload         TEXT    NOT NULL DEFAULT '{}',
    origin          TEXT    NOT NULL CHECK (origin IN ('MEMBER', 'BOT')),
    state           TEXT    NOT NULL DEFAULT 'QUEUED' CHECK (state IN
                    ('QUEUED', 'RUNNING', 'DONE', 'REFUSED', 'DROPPED', 'DISCARDED')),
    actor_id        INTEGER,
    actor_name      TEXT,
    actor_display   TEXT,
    what            TEXT    NOT NULL,
    acknowledged_at TEXT,
    lane            TEXT    NOT NULL DEFAULT 'league',
    overtook_a_stop INTEGER NOT NULL DEFAULT 0,
    work            TEXT    NOT NULL DEFAULT 'STEPS' CHECK (work IN
                    ('SAVE', 'POST', 'DISCORD', 'STEPS')),
    name            TEXT,
    holds_up        INTEGER NOT NULL DEFAULT 1,
    due_at          TEXT,
    place           INTEGER NOT NULL DEFAULT 0,
    part            INTEGER NOT NULL DEFAULT 0,
    turn            INTEGER,
    waits_for       TEXT,
    needed_by       INTEGER,
    tell            TEXT,
    about           TEXT,
    called          TEXT
);
CREATE INDEX "queued_changes_open" ON "queued_changes" (lane, id)
    WHERE state IN ('QUEUED', 'RUNNING');
CREATE UNIQUE INDEX "queued_changes_one_running" ON "queued_changes" (lane)
    WHERE state = 'RUNNING' AND overtook_a_stop = 0 AND work = 'STEPS';
CREATE UNIQUE INDEX "queued_changes_one_waiting_post" ON "queued_changes" (name)
    WHERE work = 'POST' AND state = 'QUEUED';

-- queued_change_steps
-- A change's steps in order, each a job of its own. `id` is the job's number, never renumbered:
-- `position` moves as later jobs are planned before it. `done_at` is the mark, saved with the
-- step's own changes. `fault_kind` is the kind of the last failure (`FaultKind`), which says when
-- the next try falls, and `logged` a digest of the failure the host's log last had in full, so
-- that a try failing the same way writes one line.
CREATE TABLE "queued_change_steps" (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    change_id     INTEGER NOT NULL REFERENCES "queued_changes"(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,
    name          TEXT    NOT NULL,
    payload       TEXT    NOT NULL DEFAULT '{}',
    done_at       TEXT,
    result        TEXT,
    tries         INTEGER NOT NULL DEFAULT 0,
    next_try_at   TEXT,
    failing_since TEXT,
    last_failure  TEXT,
    fault_kind    TEXT,
    -- `fix` what puts the last failure right, where it is the league's to fix, and `notice` the
    -- name of the stop notice that speaks of this job (`stop_notices.name`).
    fix           TEXT,
    notice        TEXT,
    logged        TEXT,
    UNIQUE (change_id, position)
);
CREATE INDEX "queued_change_steps_stopped" ON "queued_change_steps" (next_try_at)
    WHERE done_at IS NULL AND failing_since IS NOT NULL;

-- stop_notices
-- One row for each problem the log channel is told of. `name` says what the notice is of
-- (`queue:<queue>` for the stuck post of a queue, `edits:<channel id>` for the failed edits of a
-- channel, `job:<id>` for any other job), `channel_id` and `message_id` where it stands (no message
-- while the log channel has not taken it), `words` what it says, and `mentioned` whether it
-- mentioned the league admins. A queue's and a channel's rows are deleted once no job of theirs is
-- stopped, so that the next problem there has a notice of its own; a job's outlives its stop, and
-- is deleted where its tries start afresh. `link` is a link to the message. A pack clears the
-- table, and a restore brings back none of it.
CREATE TABLE stop_notices (
    name       TEXT    PRIMARY KEY,
    channel_id INTEGER,
    message_id INTEGER,
    words      TEXT    NOT NULL,
    mentioned  INTEGER NOT NULL DEFAULT 0,
    link       TEXT
);

-- ending_marks
-- One row for each name being ended, with the words a save about it is refused with. Lifted when
-- the ending is over; a pack clears the table, and a restore brings back none of it.
CREATE TABLE ending_marks (
    name  TEXT PRIMARY KEY,
    words TEXT NOT NULL
);

-- posts
-- One row for each time a post is issued. `kind` and `subject` are the words its module gave it,
-- and `queue` the queue it goes through. `channel_id` and `message_ids` (a JSON list, every
-- message of it) say where it stands, `facts` (a JSON object) what it shows, `due_at` when it was
-- due and `first_up_at` when it first went up. `state` is a `PostState`. A pack clears the table.
CREATE TABLE posts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT    NOT NULL,
    subject     TEXT    NOT NULL,
    queue       TEXT    NOT NULL,
    channel_id  INTEGER,
    message_ids TEXT    NOT NULL DEFAULT '[]',
    facts       TEXT    NOT NULL DEFAULT '{}',
    due_at      TEXT,
    first_up_at TEXT,
    state       TEXT    NOT NULL CHECK (state IN
                ('WAITING', 'UP', 'DISCARDED', 'GONE', 'COMING_DOWN', 'LEFT', 'CLOSED')),
    -- Whether somebody else deleted some messages of it, `message_ids` naming those that stand.
    in_part     INTEGER NOT NULL DEFAULT 0 CHECK (in_part IN (0, 1))
);
CREATE INDEX posts_by_subject ON posts (kind, subject);

-- timed_steps
-- One row for each moment reached, of a timed step or of a kind of post: the kind, the subject and
-- the time it was due. `state` is a `StepState`. A pack clears the table.
CREATE TABLE timed_steps (
    kind    TEXT NOT NULL,
    subject TEXT NOT NULL,
    due_at  TEXT NOT NULL,
    state   TEXT NOT NULL CHECK (state IN ('REACHED', 'DONE', 'DISCARDED', 'GIVEN_UP')),
    PRIMARY KEY (kind, subject, due_at)
);

-- season_review_prompts
-- One row per standing review prompt, keyed by the prompt message: two reviews may stand at
-- once, and one ending must not clear the other's record. `review` is the command whose question
-- it is; `report_message_ids` the report above it (a JSON list), deleted with it at a restart.
-- `evidence` is what the report was computed from (a JSON object), which Approve judges the season
-- against when it is pressed. `verb` is what the review would have done ("approved" or
-- "confirmed"), for the notice that says it did not. What became of the button's last press is not
-- recorded here: it is held in memory (`season_review_changes._PRESSES`), as nothing that survives
-- a restart reads it.
CREATE TABLE "season_review_prompts" (
    message_id         INTEGER PRIMARY KEY,
    season_id          INTEGER NOT NULL,
    channel_id         INTEGER NOT NULL,
    reviewer_id        INTEGER NOT NULL,
    review             TEXT    NOT NULL,
    report_message_ids TEXT    NOT NULL DEFAULT '[]',
    posted_at          TEXT    NOT NULL,
    evidence           TEXT,
    verb               TEXT    NOT NULL DEFAULT 'confirmed'
);

-- The circuits a league can schedule, seeded once.
INSERT INTO tracks (id, name, gp_name, location, country, mu, sigma) VALUES
    (1, 'Albert Park Circuit', 'Australian Grand Prix', 'Melbourne, Australia', 'Australia', 0.1, 0.05),
    (2, 'Shanghai International Circuit', 'Chinese Grand Prix', 'Shanghai, China', 'China', 0.25, 0.05),
    (3, 'Suzuka International Racing Course', 'Japanese Grand Prix', 'Suzuka, Japan', 'Japan', 0.25, 0.07),
    (4, 'Bahrain International Circuit', 'Bahrain Grand Prix', 'Sakhir, Bahrain', 'Bahrain', 0.05, 0.02),
    (5, 'Jeddah Corniche Circuit', 'Saudi Arabian Grand Prix', 'Jeddah, Saudi Arabia', 'Saudi Arabia', 0.05, 0.03),
    (6, 'Miami International Autodrome', 'Miami Grand Prix', 'Miami, Florida, United States of America', 'United States of America', 0.15, 0.07),
    (7, 'Autodromo Internazionale Enzo e Dino Ferrari', 'Emilia Romagna Grand Prix', 'Imola, Italy', 'Italy', 0.25, 0.05),
    (8, 'Circuit de Monaco', 'Monaco Grand Prix', 'Municipality of Monaco, Monaco', 'Monaco', 0.25, 0.05),
    (9, 'Circuit de Barcelona-Catalunya', 'Barcelona-Catalunya Grand Prix', 'Montmeló, Spain', 'Spain', 0.2, 0.05),
    (10, 'Circuit Gilles Villeneuve', 'Canadian Grand Prix', 'Montreal, Canada', 'Canada', 0.3, 0.05),
    (11, 'Red Bull Ring', 'Austrian Grand Prix', 'Spielberg, Austria', 'Austria', 0.25, 0.07),
    (12, 'Silverstone Circuit', 'British Grand Prix', 'Silverstone, United Kingdom', 'United Kingdom', 0.3, 0.05),
    (13, 'Circuit de Spa-Francorchamps', 'Belgian Grand Prix', 'Stavelot, Belgium', 'Belgium', 0.3, 0.08),
    (14, 'Hungaroring', 'Hungarian Grand Prix', 'Mogyoród, Hungary', 'Hungary', 0.25, 0.05),
    (15, 'Circuit Zandvoort', 'Dutch Grand Prix', 'Zandvoort, Netherlands', 'Netherlands', 0.25, 0.05),
    (16, 'Autodromo Nazionale Monza', 'Italian Grand Prix', 'Monza, Italy', 'Italy', 0.15, 0.03),
    (17, 'Circuito de Madring', 'Spanish Grand Prix', 'Madrid, Spain', 'Spain', 0.15, 0.05),
    (18, 'Baku City Circuit', 'Azerbaijan Grand Prix', 'Baku, Azerbaijan', 'Azerbaijan', 0.1, 0.03),
    (19, 'Marina Bay Street Circuit', 'Singapore Grand Prix', 'Singapore City, Singapore', 'Singapore', 0.2, 0.07),
    (20, 'Circuit of the Americas', 'United States Grand Prix', 'Austin, Texas, United States of America', 'United States of America', 0.1, 0.03),
    (21, 'Autódromo Hermanos Rodriguez', 'Mexico City Grand Prix', 'Mexico City, Mexico', 'Mexico', 0.05, 0.03),
    (22, 'Autódromo José Carlos Pace', 'São Paulo Grand Prix', 'São Paulo, Brazil', 'Brazil', 0.3, 0.08),
    (23, 'Las Vegas Strip Circuit', 'Las Vegas Grand Prix', 'Las Vegas, Nevada, United States of America', 'United States of America', 0.05, 0.02),
    (24, 'Lusail International Circuit', 'Qatar Grand Prix', 'Lusail, Qatar', 'Qatar', 0.05, 0.02),
    (25, 'Yas Marina Circuit', 'Abu Dhabi Grand Prix', 'Abu Dhabi, United Arab Emirates', 'United Arab Emirates', 0.05, 0.03),
    (26, 'Autódromo Internacional do Algarve', 'Portuguese Grand Prix', 'Portimão, Portugal', 'Portugal', 0.1, 0.03),
    (27, 'Istanbul Park', 'Turkish Grand Prix', 'Istanbul, Turkey', 'Turkey', 0.1, 0.05),
    (28, 'Circuit Paul Ricard', 'French Grand Prix', 'Le Castellet, France', 'France', 0.25, 0.05);

-- Triggers, after the seed rows so that none fires on them.
CREATE TRIGGER driver_division_membership_on_insert
AFTER INSERT ON driver_season_assignments
WHEN NEW.committed = 1
BEGIN
    INSERT OR IGNORE INTO driver_division_memberships (season_id, division_id, driver_profile_id)
    VALUES (NEW.season_id, NEW.division_id, NEW.driver_profile_id);
END;

CREATE TRIGGER driver_division_membership_on_update
AFTER UPDATE OF committed, division_id ON driver_season_assignments
WHEN NEW.committed = 1
BEGIN
    INSERT OR IGNORE INTO driver_division_memberships (season_id, division_id, driver_profile_id)
    VALUES (NEW.season_id, NEW.division_id, NEW.driver_profile_id);
END;

CREATE TRIGGER driver_account_on_profile_insert
AFTER INSERT ON driver_profiles
BEGIN
    INSERT INTO driver_accounts (driver_profile_id, discord_user_id)
    VALUES (NEW.id, NEW.discord_user_id);
END;

CREATE TRIGGER driver_account_on_current_change
AFTER UPDATE OF discord_user_id ON driver_profiles
WHEN NOT EXISTS (
    SELECT 1 FROM driver_accounts
    WHERE discord_user_id = NEW.discord_user_id
      AND driver_profile_id = NEW.id
)
BEGIN
    INSERT INTO driver_accounts (driver_profile_id, discord_user_id)
    VALUES (NEW.id, NEW.discord_user_id);
END;

CREATE TRIGGER seasons_stage_fill_on_insert
AFTER INSERT ON seasons
WHEN NEW.stage IS NULL AND NEW.status IN ('SETUP', 'ACTIVE', 'COMPLETED', 'CANCELLED')
BEGIN
    UPDATE seasons SET stage = CASE NEW.status
        WHEN 'SETUP'     THEN 'PLACEMENTS'
        WHEN 'ACTIVE'    THEN 'ONGOING'
        WHEN 'COMPLETED' THEN 'COMPLETED'
        WHEN 'CANCELLED' THEN 'CANCELLED'
    END
    WHERE id = NEW.id;
END;

CREATE TRIGGER seasons_stage_follow_status
AFTER UPDATE OF status ON seasons
WHEN NEW.status IS NOT OLD.status
BEGIN
    UPDATE seasons SET stage = CASE
        WHEN NEW.status = 'SETUP'
             AND NEW.stage IN ('CONFIGURATION', 'WAITING', 'SIGNUPS', 'PLACEMENTS')
            THEN NEW.stage
        WHEN NEW.status = 'SETUP' THEN 'PLACEMENTS'
        WHEN NEW.status = 'ACTIVE'
             AND NEW.stage IN ('ONGOING', 'ONGOING_SIGNUPS', 'ONGOING_PLACEMENTS',
                               'PENDING_COMPLETION')
            THEN NEW.stage
        WHEN NEW.status = 'ACTIVE' THEN 'ONGOING'
        ELSE NEW.status
    END
    WHERE id = NEW.id;
END;

CREATE TRIGGER seasons_stage_matches_status
BEFORE UPDATE OF stage ON seasons
WHEN NEW.stage IS NOT NULL AND NOT (
       (NEW.status = 'SETUP'
        AND NEW.stage IN ('CONFIGURATION', 'WAITING', 'SIGNUPS', 'PLACEMENTS'))
    OR (NEW.status = 'ACTIVE'
        AND NEW.stage IN ('ONGOING', 'ONGOING_SIGNUPS', 'ONGOING_PLACEMENTS',
                          'PENDING_COMPLETION'))
    OR (NEW.status IN ('COMPLETED', 'CANCELLED') AND NEW.stage = NEW.status)
)
BEGIN
    SELECT RAISE(ABORT, 'season stage does not match its status');
END;

CREATE TRIGGER seasons_stage_matches_status_on_insert
BEFORE INSERT ON seasons
WHEN NEW.stage IS NOT NULL AND NOT (
       (NEW.status = 'SETUP'
        AND NEW.stage IN ('CONFIGURATION', 'WAITING', 'SIGNUPS', 'PLACEMENTS'))
    OR (NEW.status = 'ACTIVE'
        AND NEW.stage IN ('ONGOING', 'ONGOING_SIGNUPS', 'ONGOING_PLACEMENTS',
                          'PENDING_COMPLETION'))
    OR (NEW.status IN ('COMPLETED', 'CANCELLED') AND NEW.stage = NEW.status)
)
BEGIN
    SELECT RAISE(ABORT, 'season stage does not match its status');
END;

CREATE TRIGGER driver_season_assignments_committed_default
AFTER INSERT ON driver_season_assignments
WHEN NEW.committed IS NULL
BEGIN
    UPDATE driver_season_assignments
    SET committed = CASE
        WHEN (SELECT status FROM seasons WHERE seasons.id = NEW.season_id)
             IN ('ACTIVE', 'COMPLETED', 'CANCELLED') THEN 1
        ELSE 0
    END
    WHERE id = NEW.id;
END;
