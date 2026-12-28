"""Every write to what weather holds of its posts: where each forecast and notice stands
(`forecast_messages`), and whether a round's two one-off notices have been given
(`rounds.mystery_notice_given`, `rounds.cancellation_note_given`).
"""
from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from datetime import datetime

import aiosqlite

log = logging.getLogger(__name__)


async def record_forecast(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    phase_number: int,
    message_id: int,
    *,
    now: datetime,
    channel_id: int | None = None,
    message_ids: Sequence[int] | None = None,
) -> None:
    """Record *message_id* as the forecast of *phase_number* of *round_id*: the post job's record writes it
    in the save that marks the post done.

    *channel_id* is the channel it was posted in, which its deletion goes to even after
    ``/weather channel`` has moved the division's forecasts elsewhere; a row without one is
    deleted from the division's channel as it stands.

    A forecast or notice too long for one message is posted as several: *message_ids* is every
    one of them, in order, and *message_id* the last, the one the next phase supersedes. Left out,
    it is the one message.

    Uses ``INSERT OR REPLACE`` so re-running a phase (e.g. after an amendment)
    transparently updates the stored ID without leaving stale rows.
    """
    await db.execute(
        """
        INSERT OR REPLACE INTO forecast_messages
            (round_id, division_id, phase_number, message_id, posted_at, channel_id, message_ids)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (round_id, division_id, phase_number, message_id, now.isoformat(), channel_id,
         json.dumps([int(each) for each in (message_ids or [message_id])])),
    )
    log.debug(
        "Stored forecast message: round=%s div=%s phase=%s msg=%s",
        round_id, division_id, phase_number, message_id,
    )


async def forget_forecast(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    phase_number: int,
    message_id: int | None,
) -> None:
    """Drop the record of the forecast of *phase_number* of *round_id*. Only the row holding *message_id*
    goes, so that a newer forecast recorded for the phase is never dropped with the one it replaced; with no
    *message_id* the phase's row goes whatever it holds."""
    if message_id is None:
        await db.execute(
            "DELETE FROM forecast_messages "
            "WHERE round_id = ? AND division_id = ? AND phase_number = ?",
            (round_id, division_id, phase_number),
        )
        return
    await db.execute(
        "DELETE FROM forecast_messages "
        "WHERE round_id = ? AND division_id = ? AND phase_number = ? AND message_id = ?",
        (round_id, division_id, phase_number, message_id),
    )


async def delete_round_forecasts(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete the record of every forecast and notice of *round_ids*."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        f"DELETE FROM forecast_messages WHERE round_id IN ({marks})", tuple(round_ids)  # noqa: S608
    )


async def delete_all_forecasts(db: aiosqlite.Connection) -> None:
    """Delete the record of every forecast and notice, as the bot leaves the server."""
    await db.execute("DELETE FROM forecast_messages")


async def set_mystery_notice_given(db: aiosqlite.Connection, round_id: int, given: bool) -> None:
    """Mark whether the round has been given its mystery round's notice: one marked not given is owed it."""
    await db.execute(
        "UPDATE rounds SET mystery_notice_given = ? WHERE id = ?", (int(given), round_id)
    )


async def record_cancellation_note(db: aiosqlite.Connection, round_id: int) -> None:
    """Mark the note of a round called off as given, so that the round is owed none."""
    await db.execute("UPDATE rounds SET cancellation_note_given = 1 WHERE id = ?", (round_id,))
