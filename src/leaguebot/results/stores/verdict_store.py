"""Every write to the verdicts of a round's review: the penalties (`penalty_records`), the appeals' corrections
(`appeal_records`), and the banners that head their announcements (`verdict_banner_messages`).

A verdict names neither its driver nor its session, only the driver's row in one of the two result tables, and that
link has no cascade: a row goes only once its verdicts are deleted, or are let go of to be pointed at another. Where
the penalties and the appeals take the same write its table is named at run time, and any other table is refused.

The two tables, their links to the drivers' rows and the scope a deletion takes are here for `verdict_records`,
which reads by the same.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import inserted_id
from leaguebot.results.models.points_config import SessionType

#: The two tables a verdict is recorded in.
VERDICT_TABLES: tuple[str, str] = ("penalty_records", "appeal_records")

#: Each verdict points at one driver's result row, through the column naming its table.
RESULT_LINKS: tuple[tuple[str, str], ...] = (
    ("race_result_id", "race_session_results"),
    ("qual_result_id", "qualifying_session_results"),
)


def verdict_scope(
    round_id: int | None,
    session_types: Iterable[Any] | None,
    session_result_id: int | None,
) -> tuple[str, list[Any]]:
    """The WHERE clause over ``sr`` for one session, or a round narrowed to some session types."""
    if session_result_id is not None:
        return "sr.id = ?", [session_result_id]
    if round_id is None:
        raise ValueError("a verdict query needs a round or a session")
    clause, params = "sr.round_id = ?", [round_id]
    if session_types is not None:
        values = [getattr(st, "value", st) for st in session_types]
        clause += f" AND sr.session_type IN ({', '.join('?' for _ in values)})"
        params += values
    return clause, params


def _refuse_other_tables(table: str) -> None:
    if table not in VERDICT_TABLES:
        raise ValueError(f"not a verdict table: {table}")


def _link_to(session_type: SessionType) -> str:
    """The column of a verdict that points at *session_type*'s drivers' rows."""
    return "qual_result_id" if session_type.is_qualifying else "race_result_id"


# ── The verdicts ────────────────────────────────────────────────────────────────────────────────


async def record_penalty(
    db: aiosqlite.Connection, *, race_result_id: int | None, qual_result_id: int | None,
    penalty_type: str, time_seconds: int | None, description: str, justification: str,
    applied_by: str, applied_at: str,
) -> int:
    """Record a verdict of a penalty review, announced nowhere yet; its id."""
    cursor = await db.execute(
        """
        INSERT INTO penalty_records (
            race_result_id, qual_result_id,
            penalty_type, time_seconds,
            description, justification, applied_by, applied_at,
            announcement_channel_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)
        """,
        (
            race_result_id,
            qual_result_id,
            penalty_type,
            time_seconds,
            description,
            justification,
            applied_by,
            applied_at,
        ),
    )
    return inserted_id(cursor)


async def record_appeal(
    db: aiosqlite.Connection, *, race_result_id: int | None, qual_result_id: int | None,
    penalty_type: str, time_seconds: int | None, description: str, justification: str,
    submitted_by: str, submitted_at: str,
) -> int:
    """Record an appeal's correction, upheld, as announced nowhere yet; its id."""
    cursor = await db.execute(
        """
        INSERT INTO appeal_records (
            race_result_id, qual_result_id,
            status, penalty_type, time_seconds,
            description, justification, submitted_by, submitted_at,
            announcement_channel_id
        ) VALUES (?, ?, 'UPHELD', ?, ?, ?, ?, ?, ?, NULL)
        """,
        (
            race_result_id,
            qual_result_id,
            penalty_type,
            time_seconds,
            description,
            justification,
            submitted_by,
            submitted_at,
        ),
    )
    return inserted_id(cursor)


async def record_announcement(
    db: aiosqlite.Connection, table: str, record_id: int, message_ids: Sequence[int],
    channel_id: int | None,
) -> None:
    """Record every message that carries a verdict, in order, and the channel they were posted in. Written with
    the job's done mark, so that where a verdict went is never lost to a stop between the post and the mark
    (#189)."""
    _refuse_other_tables(table)
    await db.execute(
        f"UPDATE {table} SET announcement_message_id = ?, "  # noqa: S608
        "announcement_message_ids = ?, announcement_channel_id = ? WHERE id = ?",
        (str(message_ids[0]), json.dumps(list(message_ids)),
         str(channel_id) if channel_id is not None else None, record_id),
    )


async def detach(
    db: aiosqlite.Connection, table: str, session_type: SessionType, verdict_ids: Sequence[int]
) -> None:
    """Let go of the drivers' rows that *verdict_ids* point at, so that the rows can be deleted. A verdict left
    so is found by no read: `point_at` follows in the same save."""
    _refuse_other_tables(table)
    marks = ", ".join("?" for _ in verdict_ids)
    await db.execute(
        f"UPDATE {table} SET {_link_to(session_type)} = NULL WHERE id IN ({marks})",  # noqa: S608
        tuple(verdict_ids),
    )


async def point_at(
    db: aiosqlite.Connection, table: str, session_type: SessionType, verdict_id: int, row_id: int
) -> None:
    """Point a verdict at a driver's row in a session of that type."""
    _refuse_other_tables(table)
    await db.execute(
        f"UPDATE {table} SET {_link_to(session_type)} = ? WHERE id = ?",  # noqa: S608
        (row_id, verdict_id),
    )


async def put_back(db: aiosqlite.Connection, table: str, row: Mapping[str, Any]) -> None:
    """Write a verdict back whole, its id included, as it was read before an amendment."""
    _refuse_other_tables(table)
    columns, marks = ", ".join(row), ", ".join("?" for _ in row)
    await db.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({marks})",  # noqa: S608
        tuple(row.values()),
    )


async def delete_verdicts(
    db: aiosqlite.Connection,
    *,
    round_id: int | None = None,
    session_types: Iterable[Any] | None = None,
    session_result_id: int | None = None,
) -> None:
    """Delete the penalties and the appeals of one session, or of a round narrowed to some session types: those
    `verdict_records.select_verdicts` reads for the same scope. No scope is refused, as it would delete every
    verdict there is."""
    clause, params = verdict_scope(round_id, session_types, session_result_id)
    for table in VERDICT_TABLES:
        for fk_col, result_table in RESULT_LINKS:
            await db.execute(
                f"""
                DELETE FROM {table}
                WHERE {fk_col} IN (
                    SELECT r.id FROM {result_table} r
                    JOIN session_results sr ON sr.id = r.session_result_id
                    WHERE {clause}
                )
                """,  # noqa: S608 — every name is a constant above
                params,
            )


async def delete_rounds(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete every penalty and appeal of *round_ids*. Their banners are `delete_rounds_banners`', since an erased
    season keeps the record of them."""
    marks = ", ".join("?" for _ in round_ids)
    race_scope = f"""
        SELECT rsr.id FROM race_session_results rsr
        JOIN session_results sr ON sr.id = rsr.session_result_id
        WHERE sr.round_id IN ({marks})
    """
    qual_scope = f"""
        SELECT qsr.id FROM qualifying_session_results qsr
        JOIN session_results sr ON sr.id = qsr.session_result_id
        WHERE sr.round_id IN ({marks})
    """
    for table in VERDICT_TABLES:
        await db.execute(
            f"DELETE FROM {table} WHERE race_result_id IN ({race_scope}) "  # noqa: S608
            f"OR qual_result_id IN ({qual_scope})",
            (*round_ids, *round_ids),
        )


# ── The banners ─────────────────────────────────────────────────────────────────────────────────


async def record_banner(
    db: aiosqlite.Connection, round_id: int, channel_id: int | str, message_id: int,
    posted_at: datetime,
) -> None:
    """Record a banner posted over a round's verdicts. Written with the job's done mark, so that a failure here is
    the job's and the banner is sent again, not left unrecorded."""
    await db.execute(
        "INSERT INTO verdict_banner_messages "
        "(round_id, channel_id, message_id, posted_at) VALUES (?, ?, ?, ?)",
        (round_id, str(channel_id), str(message_id), posted_at.isoformat()),
    )


async def mark_banner_over_sanction(db: aiosqlite.Connection, message_id: int) -> None:
    """Note that a banner heads an attendance sanction's card, so that it is left standing over it."""
    await db.execute(
        "UPDATE verdict_banner_messages SET heads_sanctions = 1 WHERE message_id = ?",
        (str(message_id),),
    )


async def forget_banners(db: aiosqlite.Connection, message_ids: Sequence[int]) -> None:
    """Forget banners that have been taken down; none given forgets none."""
    if not message_ids:
        return
    marks = ", ".join("?" for _ in message_ids)
    await db.execute(
        f"DELETE FROM verdict_banner_messages WHERE message_id IN ({marks})",  # noqa: S608
        tuple(str(message_id) for message_id in message_ids),
    )


async def delete_rounds_banners(db: aiosqlite.Connection, round_ids: Sequence[int]) -> None:
    """Delete the records of every banner of *round_ids*."""
    marks = ", ".join("?" for _ in round_ids)
    await db.execute(
        f"DELETE FROM verdict_banner_messages WHERE round_id IN ({marks})",  # noqa: S608
        tuple(round_ids),
    )
