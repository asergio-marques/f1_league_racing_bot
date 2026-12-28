"""Every write to a round's check-in as it stands on Discord: where its call, its last notice and its reserve
announcement were posted, and whether its deadline has run (`rsvp_embed_messages`); and whether the round's
check-in is over (`rounds.checkin_cleared`). What the drivers answered is `attendance_record_store`'s.
"""
from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from datetime import datetime

import aiosqlite

#: The columns a check-in message is recorded in, each with the one naming the channel it was posted
#: in, so that a message deleted is forgotten by the column that held it.
MESSAGE_COLUMNS = {
    "message_id": "channel_id",
    "last_notice_msg_ids": "last_notice_channel_id",
    "distribution_msg_ids": "distribution_channel_id",
}


async def record_call(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    message_id: str,
    channel_id: str,
    *,
    posted_at: datetime,
) -> None:
    """Record the call of a round in a division, posted at *posted_at*. A call replacing one recorded for the
    pair takes its record in this one statement, its last notice and distribution announcement cleared: they
    were the earlier call's, and the new one has none yet."""
    await db.execute(
        """
        INSERT INTO rsvp_embed_messages (round_id, division_id, message_id, channel_id, posted_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(round_id, division_id)
        DO UPDATE SET message_id = excluded.message_id,
                      channel_id = excluded.channel_id,
                      posted_at  = excluded.posted_at,
                      last_notice_msg_ids = NULL,
                      last_notice_channel_id = NULL,
                      distribution_msg_ids = NULL,
                      distribution_channel_id = NULL,
                      deadline_run_at = NULL
        """,
        (round_id, division_id, message_id, channel_id,
         posted_at.isoformat()),
    )


async def record_last_notice(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    message_ids: Sequence[int],
    channel_id: str | None,
) -> None:
    """Record every message of a call's last notice."""
    await db.execute(
        "UPDATE rsvp_embed_messages SET last_notice_msg_ids = ?, last_notice_channel_id = ?"
        " WHERE round_id = ? AND division_id = ?",
        (json.dumps(list(message_ids)), channel_id, round_id, division_id),
    )


async def record_announcement(
    db: aiosqlite.Connection,
    round_id: int,
    division_id: int,
    message_ids: Sequence[int],
    channel_id: str | None,
) -> None:
    """Record every message of a call's reserve distribution announcement."""
    await db.execute(
        "UPDATE rsvp_embed_messages SET distribution_msg_ids = ?, distribution_channel_id = ?"
        " WHERE round_id = ? AND division_id = ?",
        (json.dumps(list(message_ids)), channel_id, round_id, division_id),
    )


async def record_deadline_run(
    db: aiosqlite.Connection, round_id: int, division_id: int, *, at: datetime
) -> None:
    """Mark the deadline of a call as run, at *at*."""
    await db.execute(
        "UPDATE rsvp_embed_messages SET deadline_run_at = ? "
        "WHERE round_id = ? AND division_id = ?",
        (at.isoformat(), round_id, division_id),
    )


async def forget_message(
    db: aiosqlite.Connection, round_id: int, division_id: int, column: str, recorded: str
) -> None:
    """Forget one message of a call, by the *column* of `MESSAGE_COLUMNS` that held it: the call's own drops
    the call's record, the others clear their ids and channel from it. *recorded* is the column's value as
    it was read, so that a post made since is not forgotten with it."""
    channel_column = MESSAGE_COLUMNS[column]
    where = f"round_id = ? AND division_id = ? AND {column} = ?"
    args = (round_id, division_id, recorded)
    if column == "message_id":
        await db.execute(f"DELETE FROM rsvp_embed_messages WHERE {where}", args)  # noqa: S608
        return
    await db.execute(  # noqa: S608 — the column is one of the three above
        f"UPDATE rsvp_embed_messages SET {column} = NULL, {channel_column} = NULL "
        f"WHERE {where}",
        args,
    )


async def forget_call(db: aiosqlite.Connection, round_id: int, division_id: int) -> None:
    """Drop the record of a round's call in a division, and with it that of its last notice and announcement,
    which cannot be taken down from it again."""
    await db.execute(
        "DELETE FROM rsvp_embed_messages WHERE round_id = ? AND division_id = ?",
        (round_id, division_id),
    )


async def forget_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Drop the record of every call of *round_ids*."""
    marks = ",".join("?" * len(round_ids))
    await db.execute(
        f"DELETE FROM rsvp_embed_messages WHERE round_id IN ({marks})", tuple(round_ids)  # noqa: S608
    )


async def forget_all_calls(db: aiosqlite.Connection) -> None:
    """Drop the record of every call, as the bot leaves the server."""
    await db.execute("DELETE FROM rsvp_embed_messages")


async def close_check_in(db: aiosqlite.Connection, round_id: int) -> None:
    """Mark a round's check-in over: no call or notice is owed it any more."""
    await db.execute("UPDATE rounds SET checkin_cleared = 1 WHERE id = ?", (round_id,))


async def give_up_check_in(
    db: aiosqlite.Connection, round_id: int, statuses: Collection[str]
) -> bool:
    """Mark a round's check-in over where it is not over yet and the round is in one of *statuses*; whether it
    was marked, nothing being written otherwise."""
    cursor = await db.execute(
        "UPDATE rounds SET checkin_cleared = 1 WHERE id = ? AND checkin_cleared = 0 "
        f"AND status IN ({', '.join('?' for _ in statuses)})",
        (round_id, *statuses),
    )
    return cursor.rowcount == 1


async def reopen_check_in(db: aiosqlite.Connection, round_id: int) -> None:
    """Mark a round's check-in open again."""
    await db.execute("UPDATE rounds SET checkin_cleared = 0 WHERE id = ?", (round_id,))
