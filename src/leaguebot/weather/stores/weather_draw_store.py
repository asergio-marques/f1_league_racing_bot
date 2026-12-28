"""Every write to the draws of a round's three phases: what each drew (`phase_results`), whether each is done
(`rounds.phase1_done` and the two after it), and the slot type Phase 2 drew for each session
(`sessions.phase2_slot_type`).
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.weather.models.forecast import PhaseResultStatus

#: What marks each phase done, or not, on its round. Each names its column rather than have it spliced in, so
#: that the linter can read which of core's columns weather writes.
_MARK_DONE = {
    1: "UPDATE rounds SET phase1_done = ? WHERE id = ?",
    2: "UPDATE rounds SET phase2_done = ? WHERE id = ?",
    3: "UPDATE rounds SET phase3_done = ? WHERE id = ?",
}


async def record_draw(
    db: aiosqlite.Connection, round_id: int, phase: int, payload: Mapping[str, Any], *, now: datetime
) -> None:
    """Record what *phase* drew for the round, made at *now*, and mark the phase done."""
    await db.execute(
        "INSERT INTO phase_results (round_id, phase_number, payload, status, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (round_id, phase, json.dumps(payload), PhaseResultStatus.ACTIVE.value, now.isoformat()),
    )
    await db.execute(_MARK_DONE[phase], (1, round_id))


async def set_slot_type(db: aiosqlite.Connection, session_id: int, slot_type: str) -> None:
    """Keep the slot type Phase 2 drew for a session, which Phase 3 draws from."""
    await db.execute(
        "UPDATE sessions SET phase2_slot_type = ? WHERE id = ?", (slot_type, session_id)
    )


async def withdraw_draw(db: aiosqlite.Connection, round_id: int, phase: int) -> None:
    """Mark *phase* of the round not done, and what it drew withdrawn. Only a withdrawn Phase 2 clears
    session data, the slot types it chose; Phase 3's slots live in its draw alone."""
    await db.execute(_MARK_DONE[phase], (0, round_id))
    await db.execute(
        "UPDATE phase_results SET status = ? WHERE round_id = ? AND phase_number = ?",
        (PhaseResultStatus.INVALIDATED.value, round_id, phase),
    )
    if phase == 2:
        await db.execute(
            "UPDATE sessions SET phase2_slot_type = NULL WHERE round_id = ?", (round_id,)
        )


async def delete_round_draws(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete every draw of *round_ids*, withdrawn ones included."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        f"DELETE FROM phase_results WHERE round_id IN ({marks})", tuple(round_ids)  # noqa: S608
    )
