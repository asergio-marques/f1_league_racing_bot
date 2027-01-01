"""Which change is next on each lane of the change queue (#1206). It reads only: what is saved of
the choice is the queue's.

A lane's changes run one at a time, in the order asked. Its head is its RUNNING change, or else
the QUEUED one with the lowest id, and nothing on the lane overtakes it, save a change of a kind
marked `ChangeType.overtakes_a_stop` once the head is stopped. The kind itself says whether it is
marked so: no list of kinds is kept.

The jobs of a change, and the jobs the queue is stopped at, are read here too (`read_steps`,
`stopped_jobs`): the queue and its stop notices both read them.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.queue.change_types import ChangeType


async def read_steps(db: aiosqlite.Connection, change_id: int) -> list[aiosqlite.Row]:
    """The jobs of the change *change_id*, in the order they run, read on *db*, each with where
    its stop notice stands (`notice_channel_id`, `notice_message_id`), empty where it has none."""
    cursor = await db.execute(
        "SELECT s.*, n.channel_id AS notice_channel_id, n.message_id AS notice_message_id "
        "FROM queued_change_steps s LEFT JOIN stop_notices n ON n.name = 'job:' || s.id "
        "WHERE s.change_id = ? ORDER BY s.position",
        (change_id,),
    )
    return list(await cursor.fetchall())


async def stopped_jobs(
    db_path: str, *, without_notice: bool = False, lane: str | None = None
) -> list[tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row]]:
    """Every job the queue is stopped at, in job order, each with its change and the change's
    steps; with *without_notice*, only those whose stop notice is not saved (not landed, or
    landed with its save failed), and with *lane*, only those on that lane."""
    missing = (
        " AND NOT EXISTS (SELECT 1 FROM stop_notices n WHERE n.name = 'job:' || s.id "
        "AND n.message_id IS NOT NULL)" if without_notice else ""
    )
    on_lane = "" if lane is None else " AND c.lane = ?"
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT c.*, s.id AS job_id FROM queued_change_steps s "
            "JOIN queued_changes c ON c.id = s.change_id "
            "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
            f"AND c.state IN ('QUEUED', 'RUNNING'){missing}{on_lane} ORDER BY s.id",
            () if lane is None else (lane,),
        )
        changes = list(await cursor.fetchall())
        found = []
        for change in changes:
            steps = await read_steps(db, change["id"])
            job = next(row for row in steps if row["id"] == change["job_id"])
            found.append((change, steps, job))
    return found


class QueueOrder:
    """The order of each lane's changes, read on a connection handed in; see the module."""

    def __init__(
        self,
        *,
        now: Callable[[], datetime],
        type_of: Callable[[str], ChangeType | None],
    ) -> None:
        self._now = now
        # The change type registered under a kind, None for one the queue does not know.
        self._type_of = type_of

    async def runnable(
        self, db: aiosqlite.Connection, lane: str | None
    ) -> list[tuple[aiosqlite.Row, aiosqlite.Row | None]]:
        """The `heads` of each lane (or of *lane* alone) whose next job does not wait for a try,
        oldest first."""
        return [
            (change, job) for change, job in await self.heads(db, lane)
            if not self.waits_for_a_try(job)
        ]

    async def heads(
        self, db: aiosqlite.Connection, lane: str | None
    ) -> list[tuple[aiosqlite.Row, aiosqlite.Row | None]]:
        """The head of each lane (or of *lane* alone), oldest first, each with its next job not
        done. A lane's head is its RUNNING change, as one resumed after a stop, else its QUEUED
        change with the lowest id, which nothing on that lane overtakes — save a change of a kind
        marked `ChangeType.overtakes_a_stop`, listed ahead of the head so it is taken
        first (the head and every ordinary change still wait behind it): a QUEUED one once the
        head is stopped and not yet due, or one already RUNNING past the stop
        (`overtook_a_stop`), whether or not the head is due by now. Looking for the latter
        whenever the head's own lane carries a RUNNING `overtook_a_stop` change, due or not,
        keeps that change from being interleaved with the head's own jobs once the head's try
        falls due in turn: the head waits for the overtaking change to finish, exactly as every
        other change behind it does."""
        on_lane = "" if lane is None else " AND c.lane = ?"
        cursor = await db.execute(
            "SELECT * FROM queued_changes c WHERE c.state IN ('RUNNING', 'QUEUED') AND c.id = ("
            "SELECT h.id FROM queued_changes h WHERE h.lane = c.lane "
            "AND h.state IN ('RUNNING', 'QUEUED') ORDER BY h.state = 'RUNNING' DESC, h.id LIMIT 1)"
            f"{on_lane} ORDER BY c.id",
            () if lane is None else (lane,),
        )
        heads = []
        for change in await cursor.fetchall():
            job = await self._next_job(db, change["id"])
            if self.waits_for_a_try(job) or await self._overtake_in_progress(db, change):
                overtaking = await self._overtaking_change(db, change)
                if overtaking is not None:
                    heads.append((overtaking, await self._next_job(db, overtaking["id"])))
            heads.append((change, job))
        return heads

    async def _overtake_in_progress(self, db: aiosqlite.Connection, head: aiosqlite.Row) -> bool:
        """Whether *head*'s lane carries a change already RUNNING past the stop
        (`overtook_a_stop`): it must be let finish before the head is tried again, so that its
        own jobs are never interleaved with the head's."""
        cursor = await db.execute(
            "SELECT 1 FROM queued_changes WHERE lane = ? AND id > ? "
            "AND state = 'RUNNING' AND overtook_a_stop = 1 LIMIT 1",
            (head["lane"], head["id"]),
        )
        return await cursor.fetchone() is not None

    async def _next_job(self, db: aiosqlite.Connection, change_id: int) -> aiosqlite.Row | None:
        cursor = await db.execute(
            "SELECT id, failing_since, next_try_at FROM queued_change_steps "
            "WHERE change_id = ? AND done_at IS NULL ORDER BY position LIMIT 1",
            (change_id,),
        )
        return await cursor.fetchone()

    async def _overtaking_change(
        self, db: aiosqlite.Connection, head: aiosqlite.Row
    ) -> aiosqlite.Row | None:
        """The oldest change behind *head*, stopped, on *head*'s lane, that is QUEUED or already
        running past the stop (`overtook_a_stop`), whose kind overtakes a stop; None where there
        is none, or its own next job also waits for a try."""
        cursor = await db.execute(
            "SELECT * FROM queued_changes WHERE lane = ? AND id > ? "
            "AND (state = 'QUEUED' OR (state = 'RUNNING' AND overtook_a_stop = 1)) "
            "ORDER BY id",
            (head["lane"], head["id"]),
        )
        for change in await cursor.fetchall():
            change_type = self._type_of(change["kind"])
            if change_type is None or not change_type.overtakes_a_stop:
                continue
            job = await self._next_job(db, change["id"])
            return None if self.waits_for_a_try(job) else change
        return None

    def waits_for_a_try(self, job: aiosqlite.Row | None) -> bool:
        """Whether a head's next job is stopped and not yet due: its lane runs nothing."""
        if job is None or job["failing_since"] is None:
            return False
        return job["next_try_at"] is None or (
            datetime.fromisoformat(job["next_try_at"]) > self._now()
        )
