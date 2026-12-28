"""Whose table each one is, which columns a module keeps on a core table, and who writes each table.

The owners and the columns are listed here. The writers are not: the design file of each table's owner
names them, and the linter reads them from there [ARC-DAT-027].
"""
from __future__ import annotations

import re

from lint.source import PACKAGE, ROOT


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


# ── Who writes each table ───────────────────────────────────────────────────────────────────────

#: The design file of each owner of tables, under `docs/design/`, which names their writers.
DESIGN_FILES = {
    "framework": "framework.md",
    "core": "core.md",
    "results": "results_module.md",
    "attendance": "attendance_module.md",
    "signup": "signup_module.md",
    "weather": "weather_module.md",
    "image": "image_module.md",
}

#: The heading of the section that names them, and the table's own heading row.
WRITERS_SECTION = "### Who writes each table"
_HEADING_ROW = ("Table", "Written by", "What it writes")

_CODE = re.compile(r"`([^`]+)`")

SUB = "results/services/submission/"
REV = "results/services/review/"
AMD = "results/services/round_amendment/"
PTS = "results/services/points/"

#: The parts whose writes are yet to move into stores, one to a table [ARC-DAT-027], and the issue that
#: moves them. The list can only get shorter.
STILL_SPREAD: dict[str, str] = {
    part: "#1162" for part in ("framework", "core", "results", "attendance", "signup", "weather", "image")
}

#: Today's writes from a file the design does not name, by what is written, the file and the function: how
#: many statements, and the issue that will move each into the one place its table is written. The list can
#: only get shorter.
KNOWN_WRITES: dict[tuple[str, str, str], tuple[int, str]] = {
    ("divisions", "core/services/rounds/division_edit_changes.py", "_rename_save.save"): (1, "#1162"),
    ("divisions", "core/services/rounds/division_edit_changes.py", "_amend_save.save"): (1, "#1162"),
    ("rounds", "core/services/rounds/round_amend_change.py", "_round_change.apply"): (3, "#1162"),
    ("rounds", "core/services/rounds/setup_round_amend_change.py", "_save.save"): (1, "#1162"),
    ("team_seats", "core/services/seasons/season_lifecycle_service.py", "_turn_down_on"): (1, "#1162"),
    ("team_seats", "core/services/seasons/season_service.py", "discard_uncommitted_placements_on"): (1, "#1162"),
    ("driver_season_assignments", "core/services/seasons/season_lifecycle_service.py", "_turn_down_on"): (1, "#1162"),
    ("driver_season_assignments", "core/services/seasons/season_service.py", "discard_uncommitted_placements_on"):
        (1, "#1162"),
    ("driver_season_assignments", "core/services/seasons/season_service.py", "commit_placements_on"): (1, "#1162"),
    ("driver_profiles", "core/services/test_mode/test_mode_former_driver_change.py", "_save"): (1, "#1162"),
    ("round_submission_channels", f"{SUB}result_submission_service.py", "close_submissions_on"): (1, "#1162"),
    ("round_submission_channels", f"{SUB}result_submission_service.py", "replace_round_results_on"): (1, "#1162"),
    ("round_submission_channels", f"{SUB}resubmission_changes.py", "resubmission_start_change.mark"): (1, "#1162"),
    ("round_submission_channels", f"{SUB}channel_replacement.py", "channel_replacement_change.ask_review"):
        (1, "#1162"),
    ("round_submission_channels", f"{REV}review_open_change.py", "_reopening"): (1, "#1162"),
    ("round_submission_channels", f"{REV}review_open_change.py", "review_open_change.open_review"): (1, "#1162"),
    ("round_submission_channels", f"{REV}review_open_change.py", "review_open_change.abandon"): (1, "#1162"),
    ("round_submission_channels", f"{REV}review_open_change.py", "close_stale_change.record_closed"): (1, "#1162"),
    ("round_submission_channels", f"{REV}appeals_approval_change.py", "appeals_approval_change.apply"): (1, "#1162"),
    ("round_submission_channels", f"{AMD}amendment_stage_changes.py", "amendment_stage_changes.apply_appeals"):
        (1, "#1162"),
    ("round_amend_channels", f"{AMD}amend_end_changes.py", "amend_cancel_change.revert"): (1, "#1162"),
    ("round_amend_channels", f"{AMD}amend_end_changes.py", "amend_lapse_change.revert"): (1, "#1162"),
    ("round_amend_channels", f"{AMD}amend_turn_change.py", "turn_steps.end_amendment"): (1, "#1162"),
    ("round_amend_channels", f"{AMD}amendment_stage_changes.py", "amendment_stage_changes.apply_reports"): (1, "#1162"),
    ("round_amend_channels", f"{AMD}amendment_stage_changes.py", "amendment_stage_changes.apply_appeals"): (1, "#1162"),
    ("round_amend_channels", f"{REV}appeals_approval_change.py", "appeals_approval_change.apply"): (1, "#1162"),
    ("resubmission_drafts", f"{REV}review_open_change.py", "review_open_change.open_review"): (1, "#1162"),
    ("resubmission_drafts", f"{REV}review_open_change.py", "review_open_change.abandon"): (1, "#1162"),
    ("season_points_links", f"{PTS}points_config_service.py", "remove_config_on"): (1, "#1162"),
    ("season_amendment_state", f"{PTS}season_points_service.py", "install_staged_points_on"): (1, "#1162"),
    ("season_modification_entries", f"{PTS}season_points_service.py", "install_staged_points_on"): (1, "#1162"),
    ("season_modification_fl", f"{PTS}season_points_service.py", "install_staged_points_on"): (1, "#1162"),
}


def writer_name(path: str, cls: str) -> str:
    """How a design file names a writer: its file's name, and its class where it is one."""
    stem = path.rsplit("/", 1)[-1].removesuffix(".py")
    return f"`{stem}.{cls}`" if cls else f"`{stem}`"


def _section(owner: str) -> list[tuple[str, ...]] | None:
    """The rows of *owner*'s "Who writes each table", its heading row and rule aside; None where the design
    file has no such section or its table is of another form."""
    text = (ROOT / "docs" / "design" / DESIGN_FILES[owner]).read_text(encoding="utf-8")
    _before, heading, after = text.partition(f"\n{WRITERS_SECTION}\n")
    lines = re.split(r"^#", after, maxsplit=1, flags=re.M)[0].splitlines()
    rows = [tuple(cell.strip() for cell in line.strip().strip("|").split("|")) for line in lines if line.startswith("|")]
    return rows[2:] if heading and rows and rows[0] == _HEADING_ROW else None


def writers_named(owner: str) -> tuple[dict[str, set[tuple[str, str]]], list[str]]:
    """What *owner*'s design file says of who writes each table: each table, or own column on a core table, as
    ``table.column``, to its writers, ``(file, class)``; and a line for each thing it says that names nothing,
    and each table of *owner*'s and own column it leaves out.

    A cell names what it holds in backticks; what stands in brackets after a writer, its functions, is for the
    reader. A row whose first cell is empty goes on with the table above it."""
    where = f"docs/design/{DESIGN_FILES[owner]}"
    rows = _section(owner)
    if rows is None:
        return {}, [f'{where} has no "{WRITERS_SECTION.lstrip("# ")}" with a table headed {" | ".join(_HEADING_ROW)}']
    files: dict[str, list[str]] = {}
    for path in sorted((PACKAGE / owner).rglob("*.py")):
        files.setdefault(path.stem, []).append(path.relative_to(PACKAGE).as_posix())
    wanted = {table for table, its_owner in TABLE_OWNER.items() if its_owner == owner} | {
        f"{table}.{column}" for table, columns in OWN_COLUMNS.get(owner, {}).items() for column in columns
    }
    named: dict[str, set[tuple[str, str]]] = {}
    faults: list[str] = []
    written: list[str] = []
    for row in rows:
        written = _CODE.findall(row[0]) or written
        writers = set()
        for name in _CODE.findall(re.sub(r"\([^()]*\)", "", row[1])):
            stem, _dot, cls = name.partition(".")
            if len(files.get(stem, [])) == 1:
                writers.add((files[stem][0], cls))
            else:
                faults.append(f"{where} names `{name}`, which is {'no' if stem not in files else 'more than one'} file of {owner}")
        for what in written:
            named.setdefault(what, set()).update(writers)
    faults += [f"{where} says nothing of who writes `{what}`" for what in sorted(wanted - set(named))]
    faults += [f"{where} names `{what}`, which is no table or own column of {owner}'s" for what in sorted(set(named) - wanted)]
    return named, faults
