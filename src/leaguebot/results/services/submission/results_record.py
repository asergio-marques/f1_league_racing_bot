"""A round's results as they stand, in plain data, for the audit's record of what replaced them
(#1149) [RES-LOG-012, RES-LOG-014].

A record is a list of sessions, each with its header (its status, its points configuration, who
entered it and when, and its fastest-lap override), its drivers' rows whole, and the penalties
and appeals they carry, each with the driver it was given to: enough to enter the results again.
The values are those the database holds.

Reads only. The caller hands the connection of the save that replaces the results, so that both
sides are what that save found and what it wrote.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import aiosqlite

from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review.verdict_records import select_verdicts

__all__ = ["round_record_on", "session_record"]

_HEADER = (
    "session_type", "status", "config_name", "submitted_by", "submitted_at",
    "fl_driver_override",
)
_QUALIFYING_ROWS = (
    "SELECT * FROM qualifying_session_results WHERE session_result_id = ? ORDER BY id"
)
_RACE_ROWS = "SELECT * FROM race_session_results WHERE session_result_id = ? ORDER BY id"
_VERDICT_COLUMNS = "v.*, r.driver_user_id AS driver_user_id"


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
