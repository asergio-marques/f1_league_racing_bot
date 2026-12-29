"""A round's results as they stand, in plain data, for the audit's record of what replaced them
(#1149) [RES-LOG-012, RES-LOG-014], and what changed between two such records, in the words of
the log line [RES-LOG-009].

A record is a list of sessions, each with its header (its status, its points configuration, who
entered it and when, and its fastest-lap override), its drivers' rows whole, and the penalties
and appeals they carry, each with the driver it was given to: enough to enter the results again.
The values are those the database holds.

Reads only. The caller hands the connection of the save that replaces the results, so that both
sides are what that save found and what it wrote. The comparison reads nothing: the caller reads
the drivers' accounts and names, and the teams' names, on the same connection.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import aiosqlite

from leaguebot.core.utils.input_validator import render_lap_time
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.verdict_records import select_verdicts
from leaguebot.results.utils.results_formatter import (
    NOT_APPLICABLE,
    UNKNOWN_TEAM,
    format_session_label,
    render_time_penalty,
)

__all__ = ["changed_lines", "points_word", "round_record_on", "session_record"]

_HEADER = (
    "session_type", "status", "config_name", "submitted_by", "submitted_at",
    "fl_driver_override",
)
_QUALIFYING_ROWS = (
    "SELECT * FROM qualifying_session_results WHERE session_result_id = ? ORDER BY id"
)
_RACE_ROWS = "SELECT * FROM race_session_results WHERE session_result_id = ? ORDER BY id"
_VERDICT_COLUMNS = "v.*, r.driver_user_id AS driver_user_id"
_PENALTY_FIELDS = (
    ("in-game penalties", "ingame_time_penalties_ms"),
    ("post-race penalties", "postrace_time_penalties_ms"),
    ("appeal penalties", "appeal_time_penalties_ms"),
)


def session_record(
    header: Mapping[str, Any], drivers: list[dict[str, Any]],
    penalties: list[dict[str, Any]], appeals: list[dict[str, Any]],
) -> dict[str, Any]:
    """One session of a record: from its `session_results` row *header*, its *drivers*' rows,
    and its *penalties* and *appeals*, each already naming its driver."""
    return {
        **{column: header[column] for column in _HEADER},
        "drivers": drivers, "penalties": penalties, "appeals": appeals,
    }


async def round_record_on(
    db: aiosqlite.Connection, round_id: int,
    session_types: Iterable[SessionType] | None = None,
) -> list[dict[str, Any]]:
    """The record of *round_id*'s results, or of its *session_types* alone, in the round's running
    order, read on *db*."""
    wanted = None if session_types is None else set(session_types)
    order = list(SessionType)
    headers = await (
        await db.execute("SELECT * FROM session_results WHERE round_id = ?", (round_id,))
    ).fetchall()
    records: list[dict[str, Any]] = []
    for header in sorted(headers, key=lambda row: order.index(SessionType(row["session_type"]))):
        session_type = SessionType(header["session_type"])
        if wanted is not None and session_type not in wanted:
            continue
        cursor = await db.execute(
            _QUALIFYING_ROWS if session_type.is_qualifying else _RACE_ROWS, (header["id"],)
        )
        records.append(session_record(
            dict(header),
            [dict(row) for row in await cursor.fetchall()],
            await select_verdicts(
                db, "penalty_records", _VERDICT_COLUMNS, session_result_id=header["id"]
            ),
            await select_verdicts(
                db, "appeal_records", _VERDICT_COLUMNS, session_result_id=header["id"]
            ),
        ))
    return records


def points_word(count: int) -> str:
    """"point" or "points", as *count* takes it."""
    return "point" if count == 1 else "points"


def _time(row: Mapping[str, Any], *, is_qualifying: bool) -> str:
    """A driver's time as the line gives it: the outcome of one who did not finish, did not start
    or was disqualified; else the lap in qualifying, and in a race the laps down, or the whole
    race time with every penalty counted."""
    if row["outcome"] != "CLASSIFIED":
        return str(row["outcome"])
    if is_qualifying:
        return str(row["best_lap"] or NOT_APPLICABLE)
    if row["laps_behind"] is not None:
        return f"+{row['laps_behind']} {'Lap' if row['laps_behind'] == 1 else 'Laps'}"
    if row["base_time_ms"] is None:
        return NOT_APPLICABLE
    return render_lap_time(
        row["base_time_ms"] + sum(row[column] or 0 for _, column in _PENALTY_FIELDS)
    )


def _fields(
    row: Mapping[str, Any], team_names: Mapping[int, str], *, is_qualifying: bool
) -> tuple[str, list[str]]:
    """A row of results as the line words it: what is always given (position, time and points,
    those of the fastest lap included [RES-OUT-004]), then what is given only where it changed."""
    points = row["points_awarded"] + (0 if is_qualifying else row["fastest_lap_bonus"])
    always = (
        f"P{row['finishing_position']}, {_time(row, is_qualifying=is_qualifying)}, "
        f"{points} {points_word(points)}"
    )
    team = f"team {team_names.get(row['team_instance_id'], UNKNOWN_TEAM)}"
    if is_qualifying:
        return always, [team, f"tyre {row['tyre'] or NOT_APPLICABLE}"]
    return always, [
        team,
        f"fastest lap {row['fastest_lap'] or NOT_APPLICABLE}",
        *(
            f"{what} {render_time_penalty(row[column] or 0) or '0s'}"
            for what, column in _PENALTY_FIELDS
        ),
    ]


def changed_lines(
    before: list[dict[str, Any]], after: list[dict[str, Any]],
    current_of: Mapping[int, int], named: Mapping[int, str],
    team_names: Mapping[int, str], *, is_sprint: bool,
) -> list[str]:
    """The log lines naming each driver whose result differs between the records *before* and
    *after* of the same sessions, with what stood before and after [RES-LOG-009], session by
    session, in the order the race stood, a driver put in following.

    Drivers are matched by the account they use now (*current_of*, and *named* is keyed by it),
    as `amendment_writes._repoint_verdicts` matches them (#243), so that a change of account alone
    is no change of result."""
    was = {session["session_type"]: session["drivers"] for session in before}

    def by_driver(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
        return {
            current_of.get(row["driver_user_id"], row["driver_user_id"]): row
            for row in sorted(rows, key=lambda row: row["finishing_position"])
        }

    lines: list[str] = []
    for session in after:
        session_type = SessionType(session["session_type"])
        old = by_driver(was.get(session["session_type"], []))
        new = by_driver(session["drivers"])
        changed: list[str] = []
        for driver in [*old, *(driver for driver in new if driver not in old)]:
            sides = [
                None if rows.get(driver) is None else _fields(
                    rows[driver], team_names, is_qualifying=session_type.is_qualifying
                )
                for rows in (old, new)
            ]
            if sides[0] == sides[1]:
                continue
            differing: list[list[str]] = [[], []]
            if sides[0] is not None and sides[1] is not None:
                for one, other in zip(sides[0][1], sides[1][1], strict=True):
                    if one != other:
                        differing[0].append(one)
                        differing[1].append(other)
            standing = [
                "not in the results" if side is None else ", ".join([side[0], *extra])
                for side, extra in zip(sides, differing, strict=True)
            ]
            changed.append(f"      {named[driver]}: {standing[0]} → {standing[1]}")
        if changed:
            lines += [f"    {format_session_label(session_type, is_sprint=is_sprint)}", *changed]
    if not lines:
        return ["  results changed: none"]
    return ["  results changed, before → after:", *lines]
