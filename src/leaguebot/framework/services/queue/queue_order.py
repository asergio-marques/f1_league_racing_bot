"""Which change is next on each lane of the change queue (#1206). It reads only: what is saved of
the choice is the queue's.

A lane is a queue: the league's, a division's, the hub's or a conversation's, known by its name. It
holds changes with a chain of steps and jobs (`job_kinds`), each chosen apart from the other.

A lane's changes run one at a time, in the order asked. Its head is its RUNNING change, or else
the QUEUED one with the lowest id, and nothing on the lane overtakes it, save a change of a kind
marked `ChangeType.overtakes_a_stop` once the head is stopped. The kind itself says whether it is
marked so: no list of kinds is kept.

**Saves** are one line across every lane, oldest turn first (`next_save`); one that waits for a try
steps aside. One marked `SaveJob.gives_way` that has failed is tried only behind the saves not
failed, so that what they change is judged first: a timed step's moment may have moved. One that
still waits for a job it names has no turn, and gets it once it is ready
(`queue_store.give_turns`).

**A post that waits for a job it names steps aside** (`queue_store.waiting`): it holds nothing
while it waits, so that it never blocks the one it waits for, wherever that one is.

**A lane's posts go up by the time each was due, then the place of its kind, then its part**
(`next_in_queue`), all saved with the job, so that a restart changes nothing. One stopped on a
failure and not yet due holds the later posts of its lane. An edit, a deletion and work on Discord
(`holds_up` false) neither hold a post nor are held by one.

The jobs of a change, and the jobs the queue is stopped at, are read here too (`read_steps`,
`stopped_jobs`): the queue and its stop notices both read them.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import WorkKind
from leaguebot.framework.services.queue.change_types import ChangeType
from leaguebot.framework.services.queue.job_kinds import JobType, SaveJob
from leaguebot.framework.stores import queue_store


async def read_steps(db: aiosqlite.Connection, change_id: int) -> list[aiosqlite.Row]:
    """The jobs of the change *change_id*, in the order they run, read on *db*, each with where
    its stop notice stands (`notice_channel_id`, `notice_message_id`), empty where it has none."""
    cursor = await db.execute(
        "SELECT s.*, n.channel_id AS notice_channel_id, n.message_id AS notice_message_id "
        "FROM queued_change_steps s LEFT JOIN stop_notices n "
        "ON n.name = COALESCE(s.notice, 'job:' || s.id) "
        "WHERE s.change_id = ? ORDER BY s.position",
        (change_id,),
    )
    return list(await cursor.fetchall())


#: The name of the one worker that does every save, whichever lane it was asked in.
SAVES = "saves"


def worker_of(change: aiosqlite.Row) -> str:
    """The worker that carries *change* out, by name: `SAVES` for a save, else its lane's."""
    return SAVES if change["work"] == WorkKind.SAVE.value else str(change["lane"])


async def stopped_jobs(
    db_path: str, *, lane: str | None = None,
    steps_only: bool = False,
) -> list[tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row]]:
    """Every job the queue is stopped at, in job order, each with its change and the change's
    steps; with *lane*, only those on that lane, and with *steps_only*, only those of a change
    with a chain of steps."""
    on_lane = "" if lane is None else " AND c.lane = ?"
    of_steps = " AND c.work = 'STEPS'" if steps_only else ""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT c.*, s.id AS job_id FROM queued_change_steps s "
            "JOIN queued_changes c ON c.id = s.change_id "
            "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
            f"AND c.state IN ('QUEUED', 'RUNNING'){of_steps}{on_lane} ORDER BY s.id",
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
        """The head of each lane's changes with a chain of steps (or of *lane*'s alone), oldest
        first, each with its next job not done. A lane's head is its RUNNING change, as one resumed
        after a stop, else its QUEUED change with the lowest id, which nothing on that lane
        overtakes — save a change of a kind marked `ChangeType.overtakes_a_stop`, listed ahead of
        the head so it is taken first (the head and every ordinary change still wait behind it): a
        QUEUED one once the head is stopped and not yet due, or one already RUNNING past the stop
        (`overtook_a_stop`), whether or not the head is due by now. Looking for the latter whenever
        the head's own lane carries a RUNNING `overtook_a_stop` change, due or not, keeps that
        change from being interleaved with the head's own jobs once the head's try falls due in
        turn: the head waits for the overtaking change to finish, exactly as every other change
        behind it does."""
        on_lane = "" if lane is None else " AND c.lane = ?"
        cursor = await db.execute(
            "SELECT * FROM queued_changes c WHERE c.work = 'STEPS' "
            "AND c.state IN ('RUNNING', 'QUEUED') AND c.id = ("
            "SELECT h.id FROM queued_changes h WHERE h.lane = c.lane AND h.work = 'STEPS' "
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

    async def next_jobs(self, db: aiosqlite.Connection) -> list[aiosqlite.Row]:
        """The job each worker runs now: the next save (`next_save`), and the post or work on
        Discord of every lane that has one (`next_in_queue`)."""
        cursor = await db.execute(
            "SELECT DISTINCT lane FROM queued_changes WHERE work IN ('POST', 'DISCORD') "
            "AND state IN ('QUEUED', 'RUNNING')"
        )
        lanes = [row["lane"] for row in await cursor.fetchall()]
        found = [await self.next_save(db)]
        found += [await self.next_in_queue(db, lane) for lane in lanes]
        return [change for change in found if change is not None]

    async def next_save(self, db: aiosqlite.Connection) -> aiosqlite.Row | None:
        """The save to do now: the oldest turn, across every lane, among those that do not wait
        for a try, a failed one that gives way only where there is no other; None where there is
        none."""
        cursor = await db.execute(
            "SELECT c.*, s.failing_since, s.next_try_at FROM queued_changes c "
            "LEFT JOIN queued_change_steps s ON s.change_id = c.id AND s.done_at IS NULL "
            "WHERE c.work = 'SAVE' AND c.state IN ('QUEUED', 'RUNNING') AND c.turn IS NOT NULL "
            "ORDER BY c.turn, c.id"
        )
        gave_way: aiosqlite.Row | None = None
        for change in await cursor.fetchall():
            if self.waits_for_a_try(change):
                continue
            if change["failing_since"] is None or not self._gives_way(change):
                return change
            gave_way = gave_way or change
        return gave_way

    def _gives_way(self, change: aiosqlite.Row) -> bool:
        change_type = self._type_of(change["kind"])
        return (isinstance(change_type, JobType) and isinstance(change_type.job, SaveJob)
                and change_type.job.gives_way)

    async def next_in_queue(
        self, db: aiosqlite.Connection, lane: str
    ) -> aiosqlite.Row | None:
        """The post or work on Discord *lane* runs now: one whose work is done and is yet to be
        closed, else the first in the order of the queue that waits for no job it names nor for a
        try, and is not held behind one that waits for a try; None where there is none."""
        cursor = await db.execute(
            "SELECT c.*, s.failing_since, s.next_try_at, s.id AS step_id, "  # noqa: S608
            f"{queue_store.waiting('c')} AS blocked FROM queued_changes c "
            "LEFT JOIN queued_change_steps s ON s.change_id = c.id AND s.done_at IS NULL "
            "WHERE c.lane = ? AND c.work IN ('POST', 'DISCORD') "
            "AND c.state IN ('QUEUED', 'RUNNING') "
            "ORDER BY s.id IS NOT NULL, c.due_at, c.place, c.part, c.id",
            (lane,),
        )
        held = False
        for change in await cursor.fetchall():
            if change["step_id"] is not None and change["blocked"]:
                continue
            if held and change["holds_up"]:
                continue
            if self.waits_for_a_try(change):
                held = held or bool(change["holds_up"])
                continue
            return change
        return None

    async def tries_due(self, db: aiosqlite.Connection) -> list[tuple[str, datetime]]:
        """When each stopped job the bot will try again is due, with the worker that tries it. A
        post held behind an earlier stuck one of its lane is left out, as is a job that waits for
        one it names: its own time starts nothing."""
        cursor = await db.execute(
            "SELECT c.lane, c.work, c.holds_up, s.next_try_at, "  # noqa: S608
            f"{queue_store.waiting('c')} AS blocked FROM queued_change_steps s "
            "JOIN queued_changes c ON c.id = s.change_id "
            "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
            "AND c.state IN ('QUEUED', 'RUNNING') ORDER BY c.due_at, c.place, c.part, c.id"
        )
        held: set[str] = set()
        due: list[tuple[str, datetime]] = []
        for row in await cursor.fetchall():
            if row["blocked"] and row["work"] != WorkKind.SAVE.value:
                continue
            if row["work"] == WorkKind.POST.value and row["holds_up"]:
                if row["lane"] in held:
                    continue
                held.add(row["lane"])
            if row["next_try_at"] is not None:
                due.append((worker_of(row), datetime.fromisoformat(row["next_try_at"])))
        return due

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
            "SELECT * FROM queued_changes WHERE lane = ? AND id > ? AND work = 'STEPS' "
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
