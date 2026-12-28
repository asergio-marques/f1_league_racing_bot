"""Whose table each one is, which columns a module keeps on a core table, and who writes each table.

The owners and the columns are listed here. The writers are not: the design file of each table's owner
names them, and the linter reads them from there [ARC-DAT-027].
"""
from __future__ import annotations


#: The module that owns each table the schema declares [ARC-DAT-007]. Core owns the driver and
#: the team (CLAUDE.md); a module owns the records of its own work, its settings, and the ids
#: of what it posts. `tables-have-an-owner` (`database.py`) holds it to the schema the migrations build.
TABLE_OWNER: dict[str, str] = {
    # core
    "server_configs": "core", "seasons": "core", "divisions": "core", "rounds": "core",
    "sessions": "core", "tracks": "core", "team_instances": "core", "team_seats": "core",
    "default_teams": "core", "team_role_configs": "core", "driver_profiles": "core",
    "driver_accounts": "core", "driver_history_entries": "core",
    "driver_season_assignments": "core", "driver_division_memberships": "core",
    "round_lineups": "core",
    "audit_entries": "framework", "pending_messages": "framework", "season_review_prompts": "core",
    "queued_changes": "framework", "queued_change_steps": "framework",
    "open_confirmations": "framework",
    # results
    "session_results": "results", "qualifying_session_results": "results",
    "race_session_results": "results", "driver_standings_snapshots": "results",
    "session_results_posts": "results", "round_standings_posts": "results",
    "called_off_notes": "results", "classification_posts": "results",
    "team_standings_snapshots": "results", "round_submission_channels": "results",
    "config_choices": "results",
    "round_amend_channels": "results", "resubmission_drafts": "results",
    "amend_drafts": "results", "review_lock_warnings": "results", "penalty_records": "results", "appeal_records": "results",
    "verdict_banner_messages": "results", "division_results_config": "results",
    "results_module_config": "results", "points_config_store": "results",
    "points_config_entries": "results", "points_config_fl": "results",
    "season_points_links": "results", "season_points_entries": "results",
    "season_points_fl": "results", "season_amendment_state": "results",
    "season_modification_entries": "results", "season_modification_fl": "results",
    # attendance
    "attendance_config": "attendance", "attendance_division_config": "attendance",
    "driver_round_attendance": "attendance", "rsvp_embed_messages": "attendance",
    "attendance_pardons": "attendance", "check_in_answers": "attendance",
    # signup
    "signup_module_settings": "signup", "signup_module_config": "signup",
    "season_signup_config": "signup", "signup_wizard_records": "signup",
    "signup_availability_slots": "signup", "signup_windows": "signup", "signup_records": "signup",
    # weather
    "weather_pipeline_config": "weather", "phase_results": "weather", "forecast_messages": "weather",
    # image
    "image_config": "image", "image_aspect_toggles": "image", "image_tier_colour": "image",
    "driver_portraits": "image", "image_season_config": "image",
}


#: A module's own columns on a core table, which that module sets itself [ARC-DAT-010]. A
#: round's status is not among them: results asks core to set it.
#: `own-columns-in-the-schema` (`database.py`) holds each to the schema the migrations build.
OWN_COLUMNS: dict[str, dict[str, frozenset[str]]] = {
    "weather": {
        "rounds": frozenset(
            {"phase1_done", "phase2_done", "phase3_done", "mystery_notice_given",
             "cancellation_note_given"}
        ),
        "sessions": frozenset({"phase2_slot_type"}),
        "divisions": frozenset({"forecast_channel_id"}),
        "server_configs": frozenset({"weather_module_enabled"}),
    },
    "attendance": {"rounds": frozenset({"checkin_cleared"})},
    "signup": {"server_configs": frozenset({"signup_module_enabled"})},
}
