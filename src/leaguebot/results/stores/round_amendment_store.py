"""Every write to the amendments of a round's results: the amendment itself (`round_amend_channels`), with its channel,
the round as it stood before and the deadline it is undone at, and the pastes it holds until the last is in
(`amend_drafts`).

An amendment is closed in two ways, each by a function of its own. One that ends unfinished, cancelled, lapsed or
refused, is closed by its id, only where it is still open, and loses its drafts; one carried through is closed by its
round and channel, its drafts going with its row once the channel is deleted.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.results.models.points_config import SessionType

# ── Opened, and pasted into ─────────────────────────────────────────────────────────────────────


async def open_amendment(
    db: aiosqlite.Connection, round_id: int, channel_id: int, session_types: Sequence[str],
    created_at: datetime, started_by: int | None,
) -> None:
    """Record an amendment of a round, in place of a finished one that still stands there."""
    await db.execute(
        "DELETE FROM round_amend_channels WHERE round_id = ? AND closed_at IS NOT NULL",
        (round_id,),
    )
    await db.execute(
        "INSERT INTO round_amend_channels "
        "(round_id, channel_id, session_types, created_at, started_by) VALUES (?, ?, ?, ?, ?)",
        (round_id, channel_id, json.dumps(list(session_types)), created_at.isoformat(), started_by),
    )


async def record_prompt_posted(
    db: aiosqlite.Connection, channel_id: int, posted_at: datetime
) -> None:
    """Record when an amendment's prompt, for a paste or for a choice of configuration, was posted in its channel:
    its five minutes run from then."""
    await db.execute(
        "UPDATE round_amend_channels SET prompt_posted_at = ? WHERE channel_id = ?",
        (posted_at.isoformat(), channel_id),
    )


async def save_draft(
    db: aiosqlite.Connection, amend_id: int, session_type: SessionType, rows: Sequence[Any],
    fl_override: int | None, config_name: str | None,
) -> None:
    """Hold one session's paste, in place of the one held before."""
    await db.execute(
        "INSERT OR REPLACE INTO amend_drafts (amend_id, session_type, rows_json, config_name) "
        "VALUES (?, ?, ?, ?)",
        (
            amend_id, session_type.value,
            json.dumps({"rows": rows, "fl_override": fl_override}),
            config_name,
        ),
    )


# ── The round as it stood before, and the deadline ──────────────────────────────────────────────


async def record_snapshot(
    db: aiosqlite.Connection, round_id: int, snapshot: dict[str, Any], expires_at: str
) -> None:
    """Record the round as it stood before the amendment, and when the amendment is undone unless it is carried
    through."""
    await db.execute(
        "UPDATE round_amend_channels SET pre_amendment_state = ?, expires_at = ? "
        "WHERE round_id = ?",
        (json.dumps(snapshot), expires_at, round_id),
    )


async def replace_snapshot(
    db: aiosqlite.Connection, round_id: int, snapshot: dict[str, Any]
) -> None:
    """Record the round as it stood before afresh, the deadline left as it is."""
    await db.execute(
        "UPDATE round_amend_channels SET pre_amendment_state = ? WHERE round_id = ?",
        (json.dumps(snapshot), round_id),
    )


async def drop_snapshot(db: aiosqlite.Connection, round_id: int) -> None:
    """Drop the round as it stood before, and the deadline: the amendment is carried through, or already undone, and
    can no longer be undone. In the save that settles it, as an amendment still holding them would be undone under
    channels already showing it."""
    await db.execute(
        "UPDATE round_amend_channels SET pre_amendment_state = NULL, expires_at = NULL "
        "WHERE round_id = ?",
        (round_id,),
    )


async def claim(db: aiosqlite.Connection, round_id: int, expires_at: str) -> bool:
    """Take the deadline of an amendment about to be undone; False where another save took it first. The sweep
    looks for a deadline, so it finds a claimed amendment no more."""
    cursor = await db.execute(
        "UPDATE round_amend_channels SET expires_at = NULL "
        "WHERE round_id = ? AND expires_at = ?",
        (round_id, expires_at),
    )
    return cursor.rowcount == 1


async def keep_superseded_announcements(
    db: aiosqlite.Connection, round_id: int, announcements: Sequence[dict[str, Any]]
) -> None:
    """Keep the verdict announcements an amendment replaces, for them to be taken down at its end. The first capture
    stands, a later one reading what the first had already cleared; none given is no capture."""
    await db.execute(
        "UPDATE round_amend_channels SET superseded_announcements = ? "
        "WHERE round_id = ? AND superseded_announcements IS NULL",
        (json.dumps(list(announcements)) if announcements else None, round_id),
    )


# ── Approved and closed ─────────────────────────────────────────────────────────────────────────


async def approve_reports(
    db: aiosqlite.Connection, round_id: int, approved_at: datetime, approved_by: int | None
) -> bool:
    """Record that an amendment's report stage is approved, and who approved it; False where it was already, or where
    the amendment is no longer open. The deadline is kept, never extended."""
    cursor = await db.execute(
        "UPDATE round_amend_channels SET reports_approved_at = ?, reports_approved_by = ? "
        "WHERE round_id = ? AND expires_at IS NOT NULL AND reports_approved_at IS NULL",
        (approved_at.isoformat(), approved_by, round_id),
    )
    return cursor.rowcount == 1


async def close_unfinished(db: aiosqlite.Connection, amend_id: int, closed_at: datetime) -> None:
    """Close an amendment that ends without being carried through, and drop its drafts. One already closed keeps the
    moment it was closed at."""
    await db.execute("DELETE FROM amend_drafts WHERE amend_id = ?", (amend_id,))
    await db.execute(
        "UPDATE round_amend_channels SET closed_at = ? WHERE id = ? AND closed_at IS NULL",
        (closed_at.isoformat(), amend_id),
    )


async def close_in_channel(
    db: aiosqlite.Connection, round_id: int, channel_id: int, closed_at: datetime
) -> None:
    """Close the amendment of a round held in that channel, as its appeals are approved."""
    await db.execute(
        "UPDATE round_amend_channels SET closed_at = ? WHERE round_id = ? AND channel_id = ?",
        (closed_at.isoformat(), round_id, channel_id),
    )


async def delete_in_channel(db: aiosqlite.Connection, round_id: int, channel_id: int) -> None:
    """Delete the amendment of a round held in that channel, its drafts with it, as the channel goes. Another
    amendment of the round may by now be open in a channel of its own, and is left alone."""
    await db.execute(
        "DELETE FROM round_amend_channels WHERE round_id = ? AND channel_id = ?",
        (round_id, channel_id),
    )


async def delete_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete every amendment of *round_ids*, their drafts with them."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM round_amend_channels WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )
