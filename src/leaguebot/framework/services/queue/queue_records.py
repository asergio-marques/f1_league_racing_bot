"""The queue's bookkeeping: what is in hand, what was ever asked, and the numbering of its jobs.

Module-level functions over the queue's own tables, `queued_changes`, `queued_change_steps`,
`stop_notices` and `ending_marks`, which read none of `ChangeQueue`'s state: a change type's check,
a restart's recovery, a restore and a factory reset call them without a queue. `empty_queue_in` and
`carry_job_numbering` write, on a staged file nothing else holds open, so each commits and is named
in the write check's allowance (`SAVES_ALLOWED`) as the queue's own record. The decision that
governs the reads is below, pinned by a test in `tests/framework/test_change_queue.py`.
`pending_job_on`, `in_hand_on` `step_done_at_on` and `still_waiting` read, and `drop_queued_on`,
`mark_ending` and `clear_ending` write, on the caller's connection, inside the caller's transaction,
for a caller that asks the queue while it saves.

**What is still in hand is read, not remembered** (`unfinished`). A module-level read gives the
payloads of the changes of the kinds asked that are QUEUED or RUNNING, a stopped one included
(its state stays as it was) and the one named in *excluding* left out, which a check handed its own
`change_id` uses to leave itself out. A check uses it to refuse a press while the same approval is
already in hand, and a restart's recovery and a sweep use it to leave alone what the queue is still
carrying out. It gives what the repeat rule of `change_queue` does not: that refuses a repeat only while the
first has not started, where a specification may ask for the refusal while the first is still being
applied, whatever its position.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.posts import Work
from leaguebot.framework.stores import ending_mark_store, queue_store, stop_notice_store
from leaguebot.framework.services.posting.open_confirmations import clear_open_confirmations_sync

if TYPE_CHECKING:
    import aiosqlite


def empty_queue_in(path: str | os.PathLike[str]) -> None:
    """Delete every change, and its steps, every stop notice, every mark of an ending and every
    confirmation left open, from the league database at *path*.

    Synchronous, for the restore: it runs at start-up before the swap, on the staged file, when
    nothing holds a connection. Where the tables are not there (a file
    from before the queue) it does nothing. The confirmations left open go in the same commit: the
    restored league brings back none, and one open at the swap is never recorded as lapsed.
    """
    db = sqlite3.connect(str(path))
    try:
        tables = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name IN ('queued_changes', 'queued_change_steps', 'stop_notices', "
                "'ending_marks')"
            )
        }
        queue_store.empty_sync(db, tables)
        if "stop_notices" in tables:
            stop_notice_store.clear_sync(db)
        if "ending_marks" in tables:
            ending_mark_store.clear_sync(db)
        clear_open_confirmations_sync(db)
        db.commit()
    finally:
        db.close()


async def clear_stop_notices_on(db: aiosqlite.Connection) -> None:
    """Delete, on *db*, every stop notice recorded, for a caller that clears the league's records
    while no job is held. Written on the caller's connection and transaction."""
    await stop_notice_store.clear(db)


async def clear_ending_marks_on(db: aiosqlite.Connection) -> None:
    """Delete, on *db*, every mark of an ending, for a caller that clears the league's records
    while no job is held. Written on the caller's connection and transaction."""
    await ending_mark_store.clear(db)


async def mark_ending(db: aiosqlite.Connection, name: str, words: str) -> None:
    """Mark *name* as being ended, on *db*: from then on a save about it is refused with *words*,
    unless its kind works while ending (`job_kinds.SaveJob`). Saved with the caller's change."""
    await ending_mark_store.record(db, name, words)


async def clear_ending(db: aiosqlite.Connection, name: str) -> None:
    """Lift the mark of *name*, on *db*."""
    await ending_mark_store.forget(db, name)


@dataclass(frozen=True)
class WaitingPost:
    """A post still to go up: what the lines call it, its job's number, and a link to its stop
    notice, None where it has none."""

    called: str
    job_id: int
    notice_link: str | None


async def still_waiting(db: aiosqlite.Connection, name: str) -> list[WaitingPost]:
    """Each post about *name* still to go up, a stuck one included, as read on *db*, in the order
    of its queue. An edit, a deletion, work on Discord and a job over are never among them."""
    cursor = await db.execute(
        "SELECT c.called, s.id, n.link FROM queued_changes c "
        "JOIN queued_change_steps s ON s.change_id = c.id "
        "LEFT JOIN stop_notices n ON s.failing_since IS NOT NULL "
        "AND n.name = COALESCE(s.notice, 'job:' || s.id) "
        "WHERE c.about = ? AND c.work = 'POST' AND c.holds_up = 1 "
        "AND c.state IN ('QUEUED', 'RUNNING') AND s.done_at IS NULL "
        "ORDER BY c.due_at, c.place, c.part, c.id",
        (name,),
    )
    return [WaitingPost(str(row[0]), int(row[1]), row[2]) for row in await cursor.fetchall()]


async def unfinished(
    db_path: str, kinds: Collection[str], *, excluding: int | None = None,
    before: int | None = None,
) -> list[dict[str, Any]]:
    """The payloads of the changes of *kinds* that are queued or running, a stopped one included,
    oldest first, leaving out the change whose id is *excluding*, and, with *before*, those asked
    at or after the change whose id that is: a check that holds only what was asked ahead of it.

    A change done, refused, dropped or discarded is not in hand and is not given. Read on a
    connection of its own, so a check may call it while the queue is between jobs.
    """
    async with get_connection(db_path) as db:
        return await unfinished_on(db, kinds, excluding=excluding, before=before)


async def unfinished_on(
    db: aiosqlite.Connection, kinds: Collection[str], *, excluding: int | None = None,
    before: int | None = None, for_a_member: bool = False, started: bool | None = None,
) -> list[dict[str, Any]]:
    """`unfinished`, read on *db*, the caller's connection and transaction, for a save that
    decides by what is in hand. With *for_a_member*, only those asked for a member are given: by
    one, or by the bot as what follows a member's change, which keeps its actor. *started*, where
    given, keeps only those started (True), which have passed their check, or only those still
    queued (False)."""
    kinds = list(kinds)
    if not kinds:
        return []
    marks = ", ".join("?" for _ in kinds)
    cursor = await db.execute(
        f"SELECT payload FROM queued_changes WHERE kind IN ({marks}) "  # noqa: S608 — marks only
        "AND state IN ('QUEUED', 'RUNNING') AND (? IS NULL OR id != ?) "
        "AND (? IS NULL OR id < ?) AND (NOT ? OR actor_id IS NOT NULL) "
        "AND (? IS NULL OR (state = 'RUNNING') = ?) ORDER BY id",
        (*kinds, excluding, excluding, before, before, for_a_member, started, started),
    )
    return [json.loads(row["payload"]) for row in await cursor.fetchall()]


async def ever_asked(db_path: str, kinds: Collection[str]) -> list[dict[str, Any]]:
    """The payloads of every change of *kinds* the queue has recorded, in whatever state, oldest
    first.

    Where :func:`unfinished` gives only what is in hand, this gives what was asked for at all: a
    change done, discarded, dropped or refused at its start is still a record that it was asked
    for. A change refused when it was asked is not saved, so is not given. Read on a connection of
    its own.
    """
    kinds = list(kinds)
    if not kinds:
        return []
    marks = ", ".join("?" for _ in kinds)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            f"SELECT payload FROM queued_changes WHERE kind IN ({marks}) ORDER BY id",  # noqa: S608 — marks only
            tuple(kinds),
        )
        return [json.loads(row["payload"]) for row in await cursor.fetchall()]


async def in_hand(
    db_path: str, kinds: Collection[str], *, excluding: int | None = None
) -> list[tuple[dict[str, Any], int | None]]:
    """Each change of *kinds* that is queued or running, a stopped one included, as its payload
    and the number of the job it waits on, oldest first, leaving out the change whose id is
    *excluding*.

    *excluding* is how a check reads the queue for its own kind without finding itself, as
    :func:`unfinished` does.

    The job is the change's first job not yet done, which is the stopped one where the queue is
    stopped at it, or `None` where every job is done and only the change's own close remains. It
    is the number a manager sees on the notice, and so the one a refusal names. Read as
    :func:`unfinished` is.
    """
    kinds = list(kinds)
    if not kinds:
        return []
    marks = ", ".join("?" for _ in kinds)
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT c.payload, (SELECT s.id FROM queued_change_steps s WHERE s.change_id = c.id "
            "AND s.done_at IS NULL ORDER BY s.position LIMIT 1) AS job "
            f"FROM queued_changes c WHERE c.kind IN ({marks}) "  # noqa: S608 — marks only
            "AND c.state IN ('QUEUED', 'RUNNING') AND (? IS NULL OR c.id != ?) ORDER BY c.id",
            (*kinds, excluding, excluding),
        )
        return [(json.loads(row["payload"]), row["job"]) for row in await cursor.fetchall()]


async def job_waiting(db_path: str, name: str) -> bool:
    """Whether a job named *name* is still to be done by a change the queue holds, queued or
    running, a stopped one included.

    A job done does not wait, nor does any job of a change done, refused, dropped or discarded.
    Read on a connection of its own, as :func:`unfinished` is. It names no kind: the caller asks
    for the job it knows by name.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT 1 FROM queued_change_steps s JOIN queued_changes c ON c.id = s.change_id "
            "WHERE s.name = ? AND s.done_at IS NULL AND c.state IN ('QUEUED', 'RUNNING') LIMIT 1",
            (name,),
        )
        return await cursor.fetchone() is not None


async def pending_job_on(
    db: aiosqlite.Connection, *, passing_over: Collection[str] = ()
) -> tuple[int, bool, str] | None:
    """The job the queue holds, as (number, stopped, lane), or None where no lane holds one.

    **A failed edit is not held** [COR-QUE-061]: it offers Retry alone, so one stuck on a bug
    would keep a pack out for good. The pack ends it instead (`end_failed_edits_on`). An edit
    not yet tried, or being tried for the first time, is held as any job is.

    Read on *db*, the caller's connection and transaction. Every lane is read, the league's and
    each conversation's. A job *stopped* (failed, holding its lane until Retry, Discard or a try of
    the bot's own clears it) comes first; else the first job not yet done of the oldest change
    still queued or running, which is the one its lane's worker runs next.

    *passing_over* names, by the key each change was asked under, changes the caller will drop in
    the transaction it reads in (`drop_queued_on`): a change **still queued** under one of them,
    and not stopped, holds nothing. One that has started, or stopped on a failure, holds its lane
    whatever is passed over, so that nothing the caller does not drop can run after it. A change
    stopped by its check stays queued with its first job failing, so the stop is read from its
    jobs, not its state.
    """
    keys = list(passing_over)
    marks = ", ".join("?" for _ in keys)
    passed = (
        f"AND NOT (c.state = 'QUEUED' AND c.dedup_key IN ({marks}) "  # noqa: S608 — marks only
        f"AND {queue_store.unstopped('c.id')}) " if keys else ""
    )
    row = await (
        await db.execute(
            "SELECT s.id, s.failing_since IS NOT NULL, c.lane FROM queued_change_steps s "
            "JOIN queued_changes c ON c.id = s.change_id "
            f"WHERE c.state IN ('QUEUED', 'RUNNING') AND s.done_at IS NULL {passed}"
            "AND NOT (c.kind = ? AND s.failing_since IS NOT NULL) "
            "ORDER BY s.failing_since IS NULL, c.id, s.position LIMIT 1",
            (*keys, Work.EDIT.value),
        )
    ).fetchone()
    return None if row is None else (int(row[0]), bool(row[1]), str(row[2]))


async def drop_queued_on(db: aiosqlite.Connection, keys: Collection[str]) -> int:
    """Drop, on *db*, each change still queued under one of *keys*, and give how many.

    The change ends DROPPED, as one no longer due does, and is never started: the worker starts
    only a change still queued. Written on the caller's connection and transaction, and not
    committed here, as `retry_service.clear_pending_on` is; one that has started is left alone,
    as is one stopped on a failure, which holds its lane (`pending_job_on`).
    """
    keys = list(keys)
    if not keys:
        return 0
    return await queue_store.drop_waiting(db, keys)


async def end_failed_edits_on(db: aiosqlite.Connection) -> int:
    """End, on *db*, each post edit that has failed, and give how many: a pack forgets the posts,
    so such an edit is never tried again (`pending_job_on`). Written on the caller's connection and
    transaction, and not committed here."""
    return await queue_store.drop_failed(db, Work.EDIT.value)


async def in_hand_on(db: aiosqlite.Connection, kinds: Collection[str]) -> bool:
    """Whether a change of *kinds* is queued or running, a stopped one included, as read on *db*.

    Read on the caller's connection and transaction, for a check asked inside a save, where
    :func:`in_hand` would open a connection of its own. A change stopped on a failure keeps its
    state, running, so it counts as in hand; one done, refused, dropped or discarded does not.
    """
    kinds = list(kinds)
    if not kinds:
        return False
    marks = ", ".join("?" for _ in kinds)
    cursor = await db.execute(
        f"SELECT 1 FROM queued_changes WHERE kind IN ({marks}) "  # noqa: S608 — marks only
        "AND state IN ('QUEUED', 'RUNNING') LIMIT 1",
        kinds,
    )
    return await cursor.fetchone() is not None


async def notice_message_ids_on(db: aiosqlite.Connection) -> frozenset[int]:
    """The ids of the stop notices still standing, as read on *db*.

    A notice stands while its job is stopped: not done, failing, and its change queued or running
    (a stopped change keeps its state). The notice of a job since cleared, and of a change since
    discarded, dropped or done, is no longer one the queue relies on and is not given. One the log
    channel has not taken yet has no message. It only reads: a caller that must leave the queue's
    own posts alone, as a purge does, asks it which.
    """
    cursor = await db.execute(
        "SELECT n.message_id FROM stop_notices n "
        "JOIN queued_change_steps s ON n.name = COALESCE(s.notice, 'job:' || s.id) "
        "JOIN queued_changes c ON c.id = s.change_id "
        "WHERE n.message_id IS NOT NULL AND s.done_at IS NULL "
        "AND s.failing_since IS NOT NULL AND c.state IN ('QUEUED', 'RUNNING')"
    )
    return frozenset(int(row[0]) for row in await cursor.fetchall())


async def step_done_at_on(db: aiosqlite.Connection, change_id: int, name: str) -> datetime | None:
    """When the change *change_id* marked its job *name* done, as a timezone-aware time, or None
    where it has no such job or the job is not done.

    Read on *db*, the caller's connection and transaction. The time is the queue's clock, as the
    mark has it.
    """
    cursor = await db.execute(
        "SELECT done_at FROM queued_change_steps WHERE change_id = ? AND name = ?",
        (change_id, name),
    )
    row = await cursor.fetchone()
    return datetime.fromisoformat(row[0]) if row and row[0] else None


async def done_step_results_before(
    db_path: str, kind: str, step_name: str, before: int,
    matching: Mapping[str, Any] | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Each change of *kind* asked before the change whose id is *before* whose step *step_name* is
    done, as its payload and that step's saved result (an empty dict where it saved none), newest
    first. With *matching*, only the changes whose payload holds each of its values (by key, at
    the top level), filtered as the queue reads rather than after.

    For a change type whose step must know what an earlier change's step left, the queue being
    durable and the earlier change done by now: a redraw that learns from the nearest earlier
    answer to its call whether that one left the drawing to a later one, and so asks for the
    answers to its own call alone, never every answer ever queued. Read on a connection of its own,
    as :func:`unfinished` is.
    """
    wanted = dict(matching or {})
    for key in wanted:
        if not key.isidentifier():
            raise ValueError(f"cannot match a payload on {key!r}")
    where = "".join(f" AND json_extract(c.payload, '$.{key}') = ?" for key in wanted)  # noqa: S608
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT c.payload, s.result FROM queued_change_steps s "
            "JOIN queued_changes c ON c.id = s.change_id "
            "WHERE c.kind = ? AND c.id < ? AND s.name = ? AND s.done_at IS NOT NULL"
            f"{where} ORDER BY c.id DESC",  # noqa: S608 — identifiers only
            (kind, before, step_name, *wanted.values()),
        )
        return [
            (json.loads(row["payload"]), json.loads(row["result"] or "null") or {})
            for row in await cursor.fetchall()
        ]


@dataclass(frozen=True)
class AskedChange:
    """A change the queue was asked for: its id and the number of its first job, which is None
    for a change with no jobs recorded."""

    change_id: int
    first_job: int | None


async def latest_change_for_round(db_path: str, kind: str, round_id: int) -> AskedChange | None:
    """The latest change of *kind* whose payload names *round_id*, whatever its state, or None
    where none was ever asked.

    For a module naming a change it has just asked of its own (results' penalty review, which says
    in the channel which job is opening it): :func:`ever_asked` and :func:`in_hand` give payloads
    only, and this gives the change's id and the number of its first job, the job a manager sees on
    the notice. Read on a connection of its own, as they are.
    """
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT c.id, (SELECT MIN(s.id) FROM queued_change_steps s WHERE s.change_id = c.id) "
            "AS first_job FROM queued_changes c WHERE c.kind = ? "
            "AND json_extract(c.payload, '$.round_id') = ? ORDER BY c.id DESC LIMIT 1",
            (kind, round_id),
        )
        row = await cursor.fetchone()
    if row is None:
        return None
    return AskedChange(
        change_id=int(row["id"]), first_job=None if row["first_job"] is None else int(row["first_job"])
    )


def highest_job_number(path: str | os.PathLike[str]) -> int:
    """The highest job number the league database at *path* has ever issued, or 0.

    Read from the database's own count of the numbers it has issued, which a deleted job does not
    lower, and from the jobs it holds. Synchronous, for a restore and a factory reset, which run
    where no connection is open. Where the table is not there, 0.
    """
    db = sqlite3.connect(str(path))
    try:
        counted = 0
        try:
            row = db.execute(
                "SELECT seq FROM sqlite_sequence WHERE name = 'queued_change_steps'"
            ).fetchone()
            counted = int(row[0]) if row else 0
            held = db.execute("SELECT COALESCE(MAX(id), 0) FROM queued_change_steps").fetchone()
            return max(counted, int(held[0]))
        except sqlite3.OperationalError:
            return counted
    finally:
        db.close()


def carry_job_numbering(path: str | os.PathLike[str], highest: int) -> None:
    """Make the next job the league database at *path* numbers come after *highest*.

    A database put in place of another (a restored state, a freshly migrated one at a factory
    reset) would otherwise begin the numbering from its own count, and a number the log channel
    already names would name a second job. Never lowers a count the database already has.
    Synchronous, as `highest_job_number`.
    """
    if highest <= 0:
        return
    db = sqlite3.connect(str(path))
    try:
        row = db.execute(
            "SELECT seq FROM sqlite_sequence WHERE name = 'queued_change_steps'"
        ).fetchone()
        if row is None or int(row[0]) < highest:
            queue_store.set_job_numbering_sync(db, highest, counted=row is not None)
        db.commit()
    finally:
        db.close()
