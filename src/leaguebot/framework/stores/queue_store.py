"""Every write to the change queue's own records: the changes asked for (`queued_changes`) and their jobs
(`queued_change_steps`).

What is written as a change is asked for and carried out, and in which save, is the queue's to decide
(`ChangeQueue`); what is dropped, emptied or numbered is a pack's, a restore's or a factory reset's, through
`queue_records`. Where a write says whether it was made, the row may no longer be there or be open to it: the
change was ended, or a factory reset replaced the database under the worker.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.db.database import inserted_id
from leaguebot.framework.models.change import ChangeOrigin, ChangeState, JobColumns
from leaguebot.framework.models.fault import FaultKind

# ── Asked for ───────────────────────────────────────────────────────────────────────────────────


async def insert_change(
    db: aiosqlite.Connection,
    *,
    kind: str,
    dedup_key: str,
    payload: Mapping[str, Any],
    origin: ChangeOrigin,
    actor_id: int | None,
    actor_name: str | None,
    actor_display: str | None,
    what: str,
    lane: str,
    job: JobColumns,
) -> int:
    """Queue a change, with no job yet (`insert_job`); its id. A save has no turn until it is given
    one (`give_turns`)."""
    cursor = await db.execute(
        "INSERT INTO queued_changes (kind, dedup_key, payload, origin, actor_id, "
        "actor_name, actor_display, what, lane, work, name, holds_up, due_at, place, part, "
        "waits_for, needed_by, about, called) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            kind, dedup_key, json.dumps(payload), origin.value, actor_id, actor_name, actor_display,
            what, lane, job.work.value, job.name, int(job.holds_up), job.due_at, job.place,
            job.part, json.dumps(job.waits_for) if job.waits_for else None,
            job.needed_by, job.about, job.called,
        ),
    )
    return inserted_id(cursor)


def waiting(change: str) -> str:
    """SQL true where the change of the alias *change* still waits: for a job it names, one of that
    name being unfinished and holding something up, as work on Discord does for what names it; or
    for the work on Discord it needs first, unfinished. A save also waits for a job it names while
    that job is being tried, whatever it holds up: so the record of a deletion waits for the edit
    whose own deletion it may have heard of."""
    return (
        f"(EXISTS (SELECT 1 FROM json_each({change}.waits_for) n JOIN queued_changes w "
        f"ON w.name = n.value WHERE w.id <> {change}.id AND w.state IN ('QUEUED', 'RUNNING') "
        "AND (w.holds_up = 1 OR w.work = 'DISCORD' "
        f"OR ({change}.work = 'SAVE' AND w.state = 'RUNNING'))) "
        f"OR EXISTS (SELECT 1 FROM queued_changes f WHERE f.needed_by = {change}.id "
        "AND f.state IN ('QUEUED', 'RUNNING')))"
    )


async def first_work(db: aiosqlite.Connection, save_id: int) -> list[aiosqlite.Row]:
    """The work on Discord asked for the save *save_id* to be done before it: each one's id, kind,
    payload and state, and what its job came to (`result`)."""
    cursor = await db.execute(
        "SELECT c.id, c.kind, c.payload, c.state, s.result FROM queued_changes c "
        "JOIN queued_change_steps s ON s.change_id = c.id WHERE c.needed_by = ? ORDER BY c.id",
        (save_id,),
    )
    return list(await cursor.fetchall())


async def drop_first_work(db: aiosqlite.Connection, save_id: int, *, failed: int | None) -> None:
    """Drop the work on Discord of the save *save_id* that has not begun, and the piece *failed*
    whose failure ends the save. A piece another worker is doing is left to finish. A save
    waiting for a dropped piece by name gets its turn."""
    await db.execute(
        "UPDATE queued_changes SET state = 'DROPPED' "
        "WHERE needed_by = ? AND (state = 'QUEUED' OR (state = 'RUNNING' AND id = ?))",
        (save_id, failed),
    )
    await give_turns(db)


async def change_row(db: aiosqlite.Connection, change_id: int) -> aiosqlite.Row | None:
    """The change *change_id*, or None where it is no longer there."""
    cursor = await db.execute("SELECT * FROM queued_changes WHERE id = ?", (change_id,))
    return await cursor.fetchone()


async def give_turns(db: aiosqlite.Connection) -> None:
    """Give each save that has become ready the next turn, in the order asked. Run where a save is
    asked and in the save that ends a job, so that none asked later gets ahead of it."""
    cursor = await db.execute(
        "SELECT c.id FROM queued_changes c WHERE c.work = 'SAVE' AND c.state = 'QUEUED' "  # noqa: S608
        f"AND c.turn IS NULL AND NOT {waiting('c')} ORDER BY c.id"
    )
    for row in await cursor.fetchall():
        await db.execute(
            "UPDATE queued_changes SET turn = (SELECT COALESCE(MAX(turn), 0) + 1 "
            "FROM queued_changes) WHERE id = ?",
            (row["id"],),
        )


async def waiting_post(db: aiosqlite.Connection, name: str) -> int | None:
    """The id of the job that waits for the post *name*, not yet being tried; None where none
    does."""
    cursor = await db.execute(
        "SELECT id FROM queued_changes WHERE work = 'POST' AND name = ? AND state = 'QUEUED'",
        (name,),
    )
    row = await cursor.fetchone()
    return None if row is None else int(row["id"])


async def unfinished_save(db: aiosqlite.Connection, name: str) -> bool:
    """Whether a save of the name *name* is still to be done."""
    cursor = await db.execute(
        "SELECT 1 FROM queued_changes WHERE work = 'SAVE' AND name = ? "
        "AND state IN ('QUEUED', 'RUNNING')", (name,))
    return await cursor.fetchone() is not None


async def free_post(
    db: aiosqlite.Connection, change_id: int, *, bound_for: int | None, at: datetime
) -> bool:
    """Make the failed post *change_id* due at *at*, where it was last tried for another channel
    than *bound_for*, the one it would go to now. Whether it was."""
    cursor = await db.execute(
        "UPDATE queued_change_steps SET next_try_at = ? WHERE change_id = ? AND done_at IS NULL "
        "AND failing_since IS NOT NULL AND json_type(result, '$.bound_for') IS NOT NULL "
        "AND json_extract(result, '$.bound_for') IS NOT ?",
        (at.isoformat(), change_id, bound_for),
    )
    return cursor.rowcount == 1


async def add_waits_for(db: aiosqlite.Connection, change_id: int, name: str) -> None:
    """Have the change *change_id* wait for the job *name* too, where it does not already."""
    await db.execute(
        "UPDATE queued_changes SET waits_for = json_insert(COALESCE(waits_for, '[]'), '$[#]', ?) "
        "WHERE id = ? AND NOT EXISTS (SELECT 1 FROM json_each(queued_changes.waits_for) "
        "WHERE value = ?)", (name, change_id, name))


async def add_tell(db: aiosqlite.Connection, change_id: int, save_id: int) -> None:
    """Have the reply of the save *save_id* speak of the post *change_id*."""
    await db.execute(
        "UPDATE queued_changes SET tell = json_insert(COALESCE(tell, '[]'), '$[#]', ?) "
        "WHERE id = ? AND NOT EXISTS (SELECT 1 FROM json_each(queued_changes.tell) "
        "WHERE value = ?)",
        (save_id, change_id, save_id),
    )


async def told_saves(db: aiosqlite.Connection, change_id: int) -> list[int]:
    """The saves whose replies speak of the post *change_id*."""
    cursor = await db.execute(
        "SELECT t.value FROM queued_changes c, json_each(c.tell) t WHERE c.id = ?", (change_id,)
    )
    return [int(row["value"]) for row in await cursor.fetchall()]


async def posts_told_to(db: aiosqlite.Connection, save_id: int) -> list[aiosqlite.Row]:
    """The posts the reply of the save *save_id* speaks of, in the order of their queue: each
    change with its job's mark (`job_done_at`, `job_result`) and stop (`failing_since`,
    `fault_kind`, `tries`, `last_failure`)."""
    cursor = await db.execute(
        "SELECT c.*, s.done_at AS job_done_at, s.result AS job_result, s.failing_since, "
        "s.fault_kind, s.tries, s.last_failure FROM queued_changes c "
        "JOIN queued_change_steps s ON s.change_id = c.id "
        "WHERE EXISTS (SELECT 1 FROM json_each(c.tell) WHERE value = ?) "
        "ORDER BY c.due_at, c.place, c.part, c.id",
        (save_id,),
    )
    return list(await cursor.fetchall())


async def posts_in_order(db: aiosqlite.Connection, lane: str) -> list[aiosqlite.Row]:
    """The unfinished posts of *lane* that hold up those behind them, in the order they go up
    (`queue_order.QueueOrder.next_in_queue`): each change with its job's number (`job_id`) and stop
    (`failing_since`, `fault_kind`, `tries`)."""
    cursor = await db.execute(
        "SELECT c.*, s.id AS job_id, s.failing_since, s.fault_kind, s.tries FROM queued_changes c "
        "JOIN queued_change_steps s ON s.change_id = c.id AND s.done_at IS NULL "
        "WHERE c.lane = ? AND c.work = 'POST' AND c.holds_up = 1 "
        "AND c.state IN ('QUEUED', 'RUNNING') ORDER BY c.due_at, c.place, c.part, c.id",
        (lane,),
    )
    return list(await cursor.fetchall())


async def told_saves_of(db: aiosqlite.Connection, lane: str) -> list[int]:
    """The saves whose replies speak of any unfinished post of *lane*."""
    cursor = await db.execute(
        "SELECT DISTINCT t.value FROM queued_changes c, json_each(c.tell) t "
        "WHERE c.lane = ? AND c.work = 'POST' AND c.state IN ('QUEUED', 'RUNNING') "
        "ORDER BY t.value",
        (lane,),
    )
    return [int(row["value"]) for row in await cursor.fetchall()]


async def insert_job(
    db: aiosqlite.Connection, change_id: int, position: int, name: str, payload: Mapping[str, Any]
) -> int:
    """Give a change the job *name* at *position*; its number."""
    cursor = await db.execute(
        "INSERT INTO queued_change_steps (change_id, position, name, payload) "
        "VALUES (?, ?, ?, ?)",
        (change_id, position, name, json.dumps(payload)),
    )
    return inserted_id(cursor)


async def make_room(
    db: aiosqlite.Connection, change_id: int, positions: Sequence[int], places: int
) -> None:
    """Move the jobs of a change at *positions* on by *places*. They are given from the last to the first and
    moved one at a time, since a primary key is checked as each row is updated and not once all are."""
    for position in positions:
        await db.execute(
            "UPDATE queued_change_steps SET position = position + ? "
            "WHERE change_id = ? AND position = ?",
            (places, change_id, position),
        )


async def record_acknowledged(db: aiosqlite.Connection, change_id: int, *, at: datetime) -> None:
    """Record that the member who asked for a change was told so, at *at*."""
    await db.execute(
        "UPDATE queued_changes SET acknowledged_at = ? WHERE id = ?", (at.isoformat(), change_id)
    )


# ── Run ─────────────────────────────────────────────────────────────────────────────────────────


async def start_change(db: aiosqlite.Connection, change_id: int, *, overtaking: bool) -> bool:
    """Mark a change still queued as running, *overtaking* where it runs past its lane's stopped head; whether
    it was marked."""
    cursor = await db.execute(
        "UPDATE queued_changes SET state = 'RUNNING', overtook_a_stop = ? "
        "WHERE id = ? AND state = 'QUEUED'",
        (int(overtaking), change_id),
    )
    return cursor.rowcount == 1


async def wait_again(db: aiosqlite.Connection, change_id: int, name: str) -> None:
    """Have the post *name*, whose try in change *change_id* failed, wait once more. A job asked
    for it while it was tried is dropped, as the one that failed does its work; the saves it was to
    tell are told by that one."""
    cursor = await db.execute(
        "SELECT t.value FROM queued_changes c, json_each(c.tell) t "
        "WHERE c.work = 'POST' AND c.name = ? AND c.state = 'QUEUED' AND c.id <> ?",
        (name, change_id),
    )
    for row in await cursor.fetchall():
        await add_tell(db, change_id, row["value"])
    await db.execute(
        "UPDATE queued_changes SET state = 'DROPPED', tell = NULL "
        "WHERE work = 'POST' AND name = ? AND state = 'QUEUED' AND id <> ?",
        (name, change_id),
    )
    await db.execute(
        "UPDATE queued_changes SET state = 'QUEUED' WHERE id = ? AND state = 'RUNNING'",
        (change_id,),
    )
    await give_turns(db)


async def set_state(db: aiosqlite.Connection, change_id: int, state: ChangeState) -> bool:
    """Set how a change stands, whatever it was; whether there was one to set."""
    cursor = await db.execute(
        "UPDATE queued_changes SET state = ? WHERE id = ?", (state.value, change_id)
    )
    changed = cursor.rowcount == 1
    await give_turns(db)
    return changed


async def discard_change(db: aiosqlite.Connection, change_id: int) -> bool:
    """Discard a change still queued; whether it was."""
    cursor = await db.execute(
        "UPDATE queued_changes SET state = ? WHERE id = ? AND state = 'QUEUED'",
        (ChangeState.DISCARDED.value, change_id),
    )
    changed = cursor.rowcount == 1
    await give_turns(db)
    return changed


async def finish_job(
    db: aiosqlite.Connection, change_id: int, position: int, result: Mapping[str, Any] | None, *, at: datetime
) -> bool:
    """Mark the job at *position* of a change done, at *at*, with what it gave; whether it was still to do."""
    cursor = await db.execute(
        "UPDATE queued_change_steps SET done_at = ?, result = ? "
        "WHERE change_id = ? AND position = ? AND done_at IS NULL",
        (at.isoformat(), json.dumps(result), change_id, position),
    )
    return cursor.rowcount == 1


async def discard_job(
    db: aiosqlite.Connection, job_id: int, result: Mapping[str, Any], *, at: datetime
) -> bool:
    """Mark a job done by its Discard, at *at*, with what is kept of it; whether it was still to do."""
    cursor = await db.execute(
        "UPDATE queued_change_steps SET done_at = ?, result = ? "
        "WHERE id = ? AND done_at IS NULL",
        (at.isoformat(), json.dumps(result), job_id),
    )
    return cursor.rowcount == 1


# ── Stopped on a failure ────────────────────────────────────────────────────────────────────────


async def record_failed_try(
    db: aiosqlite.Connection,
    job_id: int,
    *,
    tries: int,
    failing_since: datetime,
    failure: str,
    fault_kind: FaultKind,
    next_try: datetime | None,
    partial: Mapping[str, Any] | None,
    fix: str | None,
    notice: str,
    logged: str,
) -> bool:
    """Record a job's failed try: how many it has had, since when it fails, on what and of which
    kind, what puts it right (*fix*), the *notice* that speaks of it, the digest of the failure the
    host's log has had in full (*logged*), and when the bot tries it next, None where it does not.
    *partial* is what the try did before it failed; empty or None keeps what an earlier one left.
    Whether the job was still to do."""
    cursor = await db.execute(
        "UPDATE queued_change_steps SET tries = ?, failing_since = ?, "
        "last_failure = ?, fault_kind = ?, fix = ?, notice = ?, logged = ?, next_try_at = ?, "
        "result = COALESCE(?, result) "
        "WHERE id = ? AND done_at IS NULL",
        (
            tries,
            failing_since.isoformat(),
            failure,
            fault_kind.value,
            fix,
            notice,
            logged,
            None if next_try is None else next_try.isoformat(),
            json.dumps(partial) if partial else None,
            job_id,
        ),
    )
    return cursor.rowcount == 1


async def keep_result(db: aiosqlite.Connection, change_id: int, result: Mapping[str, Any]) -> None:
    """Keep *result* on the job of change *change_id* not yet done, for its next try to read."""
    await db.execute(
        "UPDATE queued_change_steps SET result = ? WHERE change_id = ? AND done_at IS NULL",
        (json.dumps(dict(result)), change_id),
    )


async def start_tries_afresh(db: aiosqlite.Connection, job_id: int) -> None:
    """Clear a job's stop, so that a failure of it from now is a first one, with a notice of its own."""
    await db.execute(
        "UPDATE queued_change_steps SET tries = 0, failing_since = NULL, "
        "last_failure = NULL, fault_kind = NULL, fix = NULL, notice = NULL, logged = NULL, "
        "next_try_at = NULL "
        "WHERE id = ? AND done_at IS NULL",
        (job_id,),
    )


async def stop_trying(db: aiosqlite.Connection, job_id: int) -> None:
    """Have the bot make no try of its own at a stopped job: it waits for Retry or Discard."""
    await db.execute("UPDATE queued_change_steps SET next_try_at = NULL WHERE id = ?", (job_id,))


async def set_next_try(db: aiosqlite.Connection, job_id: int, *, at: datetime) -> bool:
    """Have a stopped job tried at *at*; whether it was still to do."""
    cursor = await db.execute(
        "UPDATE queued_change_steps SET next_try_at = ? WHERE id = ? "
        "AND done_at IS NULL",
        (at.isoformat(), job_id),
    )
    return cursor.rowcount == 1


async def record_kept(db: aiosqlite.Connection, job_id: int, kept: Mapping[str, Any]) -> None:
    """Replace what a job still to do keeps with *kept*: the queue's mark of the reasons the log
    channel has been told."""
    await db.execute(
        "UPDATE queued_change_steps SET result = ? WHERE id = ? AND done_at IS NULL",
        (json.dumps(kept), job_id),
    )


# ── Dropped, emptied and numbered ───────────────────────────────────────────────────────────────


def unstopped(change_id: str) -> str:
    """SQL true where the change whose id is the column *change_id* has no job stopped on a
    failure."""
    return (
        "NOT EXISTS (SELECT 1 FROM queued_change_steps x WHERE x.change_id = "
        f"{change_id} AND x.done_at IS NULL AND x.failing_since IS NOT NULL)"
    )


async def drop_waiting(db: aiosqlite.Connection, keys: Sequence[str]) -> int:
    """Drop each change asked under one of *keys* that is still queued and not stopped; how many."""
    marks = ", ".join("?" for _ in keys)
    cursor = await db.execute(
        "UPDATE queued_changes SET state = 'DROPPED' "  # noqa: S608 — marks only
        f"WHERE state = 'QUEUED' AND dedup_key IN ({marks}) "
        f"AND {unstopped('queued_changes.id')}",
        keys,
    )
    dropped = cursor.rowcount
    await give_turns(db)
    return dropped


async def drop_of_subjects(
    db: aiosqlite.Connection, kinds: Sequence[str], subjects: Collection[str]
) -> None:
    """Drop each unfinished change of *kinds*, stopped or not, whose payload's `subject` is one
    of *subjects*."""
    await db.executemany(
        "UPDATE queued_changes SET state = 'DROPPED', tell = NULL "  # noqa: S608 — marks only
        f"WHERE kind IN ({', '.join('?' for _ in kinds)}) AND state IN ('QUEUED', 'RUNNING') "
        "AND json_extract(payload, '$.subject') = ?",
        [(*kinds, subject) for subject in subjects],
    )
    await give_turns(db)


async def drop_failed(db: aiosqlite.Connection, kind: str) -> int:
    """Drop each unfinished change of *kind* whose job has failed; how many."""
    cursor = await db.execute(
        "UPDATE queued_changes SET state = 'DROPPED', tell = NULL "  # noqa: S608 — marks only
        "WHERE kind = ? AND state IN ('QUEUED', 'RUNNING') "
        f"AND NOT {unstopped('queued_changes.id')}",
        (kind,),
    )
    dropped = cursor.rowcount
    await give_turns(db)
    return dropped


def empty_sync(db: sqlite3.Connection, tables: Collection[str]) -> None:
    """Delete every job and every change, in a database about to take the live one's place. *tables*
    names those of the two it has."""
    if "queued_change_steps" in tables:
        db.execute("DELETE FROM queued_change_steps")
    if "queued_changes" in tables:
        db.execute("DELETE FROM queued_changes")


def set_job_numbering_sync(db: sqlite3.Connection, highest: int, *, counted: bool) -> None:
    """Have the next job numbered after *highest*, in a database about to take the live one's place.
    *counted* is whether it holds a count of its jobs already."""
    if not counted:
        db.execute(
            "INSERT INTO sqlite_sequence (name, seq) VALUES ('queued_change_steps', ?)",
            (highest,),
        )
        return
    db.execute(
        "UPDATE sqlite_sequence SET seq = ? WHERE name = 'queued_change_steps'",
        (highest,),
    )
