"""The rounds of the active season as core reads them, for the hooks that ask modules about them.

`ActiveRound` is a round's own columns of core's, its race time read as a moment; core hands them
to each module through the `pending_steps_read` and `round_progress_read` hooks. `read_active_rounds`
reads them, from `/test-mode advance`'s pending steps and from the season's status alike.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from leaguebot.core.models.round import read_scheduled_at
from leaguebot.framework.db.database import get_connection


@dataclass(frozen=True)
class ActiveRound:
    """A round of the active season as core reads it, handed to each module through the
    `pending_steps_read` and `round_progress_read` hooks: core's own columns of it alone, its race
    time read as a moment."""

    round_id: int
    round_number: int
    division_id: int
    division_name: str
    format: str
    track_name: str | None
    scheduled_at: datetime
    status: str
    not_held: bool = False


_ROUND_COLUMNS = """
    SELECT r.id AS round_id, r.round_number, r.division_id, r.format, r.track_name,
           r.status, r.not_held, r.scheduled_at, d.name AS division_name
    FROM rounds r
    JOIN divisions d ON d.id = r.division_id
    JOIN seasons   s ON s.id = d.season_id
    WHERE s.status    = 'ACTIVE'
"""


async def read_active_rounds(
    db_path: str, condition: str, order: str, *, cancelled_divisions: bool = False
) -> list[ActiveRound]:
    """The rounds of the active season's live divisions that meet *condition*, as core reads
    them, in *order*. The season's status reads those of a cancelled division too, with
    *cancelled_divisions*: it keeps the rounds it had raced and lists the rest as called off,
    where `/test-mode advance` offers nothing of it."""
    live = "" if cancelled_divisions else " AND d.status != 'CANCELLED'"
    async with get_connection(db_path) as db:
        cursor = await db.execute(f"{_ROUND_COLUMNS}{live} AND {condition} ORDER BY {order}")
        return [
            ActiveRound(
                round_id=row["round_id"],
                round_number=row["round_number"],
                division_id=row["division_id"],
                division_name=row["division_name"],
                format=row["format"],
                track_name=row["track_name"],
                scheduled_at=read_scheduled_at(row["scheduled_at"]),
                status=row["status"],
                not_held=bool(row["not_held"]),
            )
            for row in await cursor.fetchall()
        ]
