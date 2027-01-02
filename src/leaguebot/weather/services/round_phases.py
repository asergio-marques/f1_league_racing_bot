"""Which forecasts a round has had drawn: weather's own record of it.

`rounds.phase1_done` to `phase3_done` are the weather module's own columns on core's `rounds`
table [ARC-DAT-010]. Core does not carry them on its `Round`: where it must judge by them, as an
amendment does of the round it changes, the weather module answers for itself, and this is the
reader it answers with. It is the one place the module reads what has been drawn: a phase's flag
says a draw of that phase stands. A mystery round's notice and the note of a round called off are
no draws, and are recorded with the posts.
"""

from __future__ import annotations

from collections.abc import Sequence

import aiosqlite

from leaguebot.framework.db.database import tuple_rows_in


async def phases_drawn_on(
    db: aiosqlite.Connection, round_ids: Sequence[int]
) -> dict[int, dict[int, bool]]:
    """Whether each of Phases 1 to 3 has been drawn, by phase number, for each round in
    *round_ids*, by round id; a round that does not exist is left out.

    Reads on the connection it is handed, so that an amendment's save sees what that save has
    written and not yet committed. Reads only.
    """
    rows = await tuple_rows_in(
        db,
        "SELECT id, phase1_done, phase2_done, phase3_done FROM rounds WHERE id IN ({marks})",
        round_ids,
    )
    return {int(row[0]): {1: bool(row[1]), 2: bool(row[2]), 3: bool(row[3])} for row in rows}


async def phase2_slot_types_on(db: aiosqlite.Connection, round_id: int) -> dict[int, str | None]:
    """The slot type Phase 2 drew for each session of *round_id*, by session id, `None` for a
    session it has drawn none for.

    ``sessions.phase2_slot_type`` is the weather module's own column on core's `sessions` table,
    which Phase 3 draws from; the session itself, its id and its type, it asks core for
    (`sessions_of_round_on`). Reads on the connection it is handed. Reads only.
    """
    cursor = await db.execute("SELECT id, phase2_slot_type FROM sessions WHERE round_id = ?", (round_id,))
    return {int(row["id"]): row["phase2_slot_type"] for row in await cursor.fetchall()}
