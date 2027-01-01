"""The notices of the jobs the change queue is stopped at (#1206). `ChangeQueue` says when a job
stops and when its stop clears; `StopNotice` posts the notice of each problem, keeps where it
landed, edits, replaces and closes it, and finds the jobs a press was made on. It is made by
`make_change_queue`.

**One notice for each problem.** A job says which notice speaks of it (`name_of`): a stuck post
that holds its queue, its queue's; a failed edit, its channel's, shared with the others; every
other job, its own. A notice is closed, its buttons taken off, once no job of its name is stopped.

**A notice is one log-channel message** carrying the buttons. It is posted by the router's
`post_notice`, after the stop's save and never on the log-line retry queue (that would send it
again without its buttons), and posted again by the queue, at start-up and on each pass of the
worker, while `stop_notices` holds no message for it.

**When it is told.** The notice of a change with a chain of steps is posted at its first failure,
mentioning the admins, and never edited. A job's (`job_kinds`) is due at once, save for a temporary
fault's first failure (`Tries.notice_due`), so that a short network fault says nothing. It is edited
only where what it says changes, and a later try adds no message. The admins are mentioned once for
each problem (`Tries.mention_due`): a notice that has stood without a mention is replaced by a new
one, since Discord notifies nobody of an edit.

A notice that has landed whose save in `stop_notices` failed is kept in memory
(`_unsaved_notices`), and only that save is tried again: the notice is not posted again, and the
admins are not mentioned again. Meanwhile the notice's buttons work and it counts as standing, and
it loses its buttons when its stop clears, as a recorded one does. The memory is lost at a restart:
a restart before the save lands posts the notice again and mentions the admins again, and the first
notice's buttons are refused as those of a notice of no stop and stay on it (accepted).
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import WorkKind, reasons_of, with_reasons_told
from leaguebot.framework.models.fault import FaultKind
from leaguebot.framework.services.queue.change_types import ChangeType, StepContext
from leaguebot.framework.services.queue.job_kinds import JobType, PostJob
from leaguebot.framework.services.queue.queue_locks import QueueLocks
from leaguebot.framework.services.queue.queue_order import read_steps, stopped_jobs
from leaguebot.framework.services.queue.queue_stop_view import QueueStopView
from leaguebot.framework.services.queue.replies import Replies
from leaguebot.framework.services.queue.tries import Tries
from leaguebot.framework.stores import queue_store, stop_notice_store
from leaguebot.framework.utils.log_lines import (
    StuckJob,
    stop_line,
    stuck_edits_line,
    stuck_job_line,
)
from leaguebot.framework.utils.member_names import member_named

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.league_settings import LeagueSettings
    from leaguebot.framework.services.posting.output_router import OutputRouter

log = logging.getLogger(__name__)

#: A job the queue is stopped at, with its change and the change's steps.
_Stopped = tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row]


@dataclass(frozen=True)
class _Landed:
    """A notice that stands in the log channel: where, what it says, whether it mentioned the
    admins, and the reasons for undrawn pictures it gave, by the job that gave them."""

    channel_id: int
    message_id: int
    words: str
    mentioned: bool
    link: str | None
    reasons: tuple[tuple[int, tuple[tuple[str, str], ...]], ...] = ()


def _name(job: aiosqlite.Row) -> str:
    """The name of the notice that speaks of the stopped job *job*."""
    return job["notice"] or stop_notice_store.job_notice(job["id"])


def _in_order(found: _Stopped) -> tuple[str, int, int, int]:
    """Where a stopped job stands in its queue's order, as `QueueOrder.next_in_queue` reads it."""
    change = found[0]
    return (change["due_at"] or "", change["place"], change["part"], change["id"])


class StopNotice:
    """The notices of the jobs the queue is stopped at; see the module."""

    def __init__(
        self,
        db_path: str,
        *,
        router: "OutputRouter",
        config_service: "LeagueSettings",
        locks: QueueLocks,
        replies: Replies,
        tries: Tries,
        now: Callable[[], datetime],
        type_of: Callable[[str], ChangeType | None],
        name_job: Callable[
            [aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row], Awaitable[str]
        ],
        view: Callable[[bool], QueueStopView],
        step_context: Callable[
            [aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row], StepContext
        ],
    ) -> None:
        self._db_path = db_path
        self._router = router
        self._config = config_service
        self._locks = locks
        self._replies = replies
        self._tries = tries
        self._now = now
        # The change type registered under a kind, None for one the queue does not know.
        self._type_of = type_of
        # What the job a change is stopped at is doing, as a line names it.
        self._name_job = name_job
        # The buttons of a notice, which press the queue's Retry and, where asked, Discard.
        self._view = view
        # What the step of a job is handed, for what it says would follow without the job.
        self._step_context = step_context
        # Held while a notice is posted, edited or closed, as two lanes may share one.
        self._keeping = asyncio.Lock()
        # When each notice that could not be posted, edited or saved was last tried, by name: the
        # schedule of the next try. Lost at a restart, which tries at once.
        self._notice_tried: dict[str, datetime] = {}
        # A notice that has landed in the log channel but whose message could not be saved, by
        # name. Posted again would be a second notice, so the save is tried again instead. Lost at
        # a restart; see the module.
        self._unsaved_notices: dict[str, _Landed] = {}

    def forget(self) -> None:
        """Forget when each notice was tried, and those landed and not saved."""
        self._notice_tried.clear()
        self._unsaved_notices.clear()

    # ── Which notice, and whether one is due ────────────────────────────────────────────────────

    def is_edit(self, change: aiosqlite.Row) -> bool:
        """Whether *change* is an edit, a post that holds nothing back and deletes nothing. It is
        offered Retry alone, as discarding it would leave a post saying what is no longer true,
        whether or not its channel is known."""
        change_type = self._type_of(change["kind"])
        return (isinstance(change_type, JobType) and isinstance(change_type.job, PostJob)
                and not change["holds_up"] and not change_type.job.deletes)

    def holds_up(self, change: aiosqlite.Row) -> bool | None:
        """Whether the job of *change* holds back its queue, as the lines that follow its stop say
        it: only a post that others wait behind does. None for a change with steps, whose stop is
        its lane's."""
        if change["work"] == WorkKind.STEPS.value:
            return None
        return change["work"] == WorkKind.POST.value and bool(change["holds_up"])

    def still_stuck(self, change: aiosqlite.Row) -> str:
        """The condition a press refused while the job of *change* is tried ends with."""
        return "it still stops the queue" if self.holds_up(change) is None else "it is still stuck"

    def name_of(self, change: aiosqlite.Row, job: aiosqlite.Row) -> str:
        """The name of the notice that speaks of *job* of *change* once it stops."""
        change_type = self._type_of(change["kind"])
        if isinstance(change_type, JobType) and isinstance(change_type.job, PostJob):
            if change["holds_up"]:
                return stop_notice_store.queue_notice(change["lane"])
            channel_id = change_type.job.channel(json.loads(change["payload"]))
            if self.is_edit(change) and channel_id is not None:
                return stop_notice_store.edits_notice(channel_id)
        return stop_notice_store.job_notice(job["id"])

    def told(self, change: aiosqlite.Row, job: aiosqlite.Row | Mapping[str, Any]) -> bool:
        """Whether the log channel has been owed a notice of the stopped *job*, so that its stop
        clearing is owed a line too [COR-QUE-077]."""
        if change["work"] == WorkKind.STEPS.value or job["fault_kind"] is None:
            return True
        kind = FaultKind(job["fault_kind"])
        return self._tries.notice_due(kind, before=kind if job["tries"] > 1 else None)

    async def shared(self, db: aiosqlite.Connection, name: str, job_id: int) -> bool:
        """Whether a stopped job other than *job_id* is spoken of by the notice *name*, read on
        *db*."""
        cursor = await db.execute(
            "SELECT 1 FROM queued_change_steps s JOIN queued_changes c ON c.id = s.change_id "
            "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
            "AND c.state IN ('QUEUED', 'RUNNING') "
            "AND COALESCE(s.notice, 'job:' || s.id) = ? AND s.id <> ? LIMIT 1",
            (name, job_id),
        )
        return await cursor.fetchone() is not None

    async def closes(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, job: aiosqlite.Row
    ) -> bool:
        """Whether the stop of *job* clearing ends a problem the log channel was told of, so that a
        line says so: not where no notice was due, nor while its notice still speaks of another."""
        return self.told(change, job) and not await self.shared(db, _name(job), job["id"])

    def due(self, job: aiosqlite.Row) -> datetime:
        """When the notice of *job*, which has not landed, is next to be posted: at once where it
        has not been tried since the bot started, then at the times a job is tried
        (`Tries.repost_due`), whether or not this one is still tried."""
        tried = self._notice_tried.get(_name(job))
        if tried is None:
            return self._now()
        return self._tries.repost_due(
            failing_since=datetime.fromisoformat(job["failing_since"]), tried=tried
        )

    async def missing(self) -> list[_Stopped]:
        """For each notice that is due and is not saved, the first job it speaks of.

        A notice is posted at the times of that job (`post`), so the dispatcher is woken for it by
        that job's times and no other's: a later job's, reached sooner, would start a lane that
        posts nothing, over and over."""
        spoken: dict[str, list[_Stopped]] = {}
        for found in await stopped_jobs(self._db_path):
            spoken.setdefault(_name(found[2]), []).append(found)
        missing: list[_Stopped] = []
        for name, found_for in spoken.items():
            first = min(found_for, key=_in_order)
            saved = first[2]["notice_message_id"] is not None
            if (not saved or name in self._unsaved_notices) and any(
                self.told(change, job) for change, _steps, job in found_for
            ):
                missing.append(first)
        return missing

    # ── Posting, editing and closing ────────────────────────────────────────────────────────────

    async def keep_up(self, lane: str | None = None) -> None:
        """Bring up to date the notice of every stopped job of *lane*, or of every lane: at
        start-up and at the end of each pass of a lane's worker."""
        stopped = await stopped_jobs(self._db_path, lane=lane)
        for name in dict.fromkeys(_name(job) for _change, _steps, job in stopped):
            await self.keep(name)

    async def stale_lanes(self) -> list[str]:
        """The lanes of the jobs whose standing notice no longer says how things are, as where a
        post was asked for behind one that is no longer tried."""
        lanes: list[str] = []
        stopped = await stopped_jobs(self._db_path)
        for name in dict.fromkeys(_name(job) for _change, _steps, job in stopped):
            if name in self._unsaved_notices or name in self._notice_tried:
                continue
            found = await self._spoken_of(name)
            if not found or found[0][0]["work"] == WorkKind.STEPS.value:
                continue
            notice = await self._read(name)
            if notice is None or notice["message_id"] is None:
                continue
            if await self._reworded(name, found, notice) is not None:
                lanes.append(found[0][0]["lane"])
        return lanes

    async def keep(self, name: str) -> None:
        """Bring the notice *name* up to date with the jobs it speaks of: post it where it is due
        and does not stand, save it again where it landed unsaved, replace it where the admins are
        now to be mentioned, and edit it where what it says has changed.

        Never raises: where the post fails the stop stands (the router has told the member), the
        attempt is noted and it is tried again on its schedule. A notice that lands but whose save
        fails is kept in `_unsaved_notices`, and the schedule then tries only the save. The notice
        goes through the router, never the log lines' retry queue, as that would send it again
        without its buttons. The queue's own telling, of an outcome, a stop or a press, never
        undoes what it tells: the stop stands.
        """
        async with self._keeping:
            await self.post(name)

    async def post(self, name: str) -> None:
        """`keep`, its lock held."""
        try:
            found = await self._spoken_of(name)
            if not found:
                return
            change, _steps, job = found[0]
            unsaved = self._unsaved_notices.get(name)
            if unsaved is not None:
                if self.due(job) <= self._now():
                    self._notice_tried[name] = self._now()
                    await self._save(name, unsaved)
                return
            notice = await self._read(name)
            of_steps = change["work"] == WorkKind.STEPS.value
            if notice is None or notice["message_id"] is None:
                if not any(self.told(c, j) for c, _s, j in found) or self.due(job) > self._now():
                    return
                self._notice_tried[name] = self._now()
                admins = None
                if of_steps or self._mention_due(found, mentioned=False):
                    admins = await self._admins_to_notify(change["lane"])
                await self._send(name, found, admins)
                return
            if of_steps:
                return
            if self._mention_due(found, mentioned=bool(notice["mentioned"])):
                admins = await self._admins_to_notify(change["lane"])
                if admins is not None:
                    if await self._send(name, found, admins):
                        await self._router.delete_notice(
                            notice["channel_id"], notice["message_id"]
                        )
                    return
            words = await self._reworded(name, found, notice)
            if words is None:
                return
            self._notice_tried[name] = self._now()
            admins = await self._admins_role() if notice["mentioned"] else None
            if await self._router.edit_notice(
                notice["channel_id"], notice["message_id"], words,
                self._view_of(change), mention_role=admins,
            ):
                await self._save(name, _Landed(
                    notice["channel_id"], notice["message_id"], words, bool(notice["mentioned"]),
                    notice["link"], self._reasons(found),
                ))
        except Exception:  # noqa: BLE001 — the stop stands; the notice, or its save, is tried again
            log.error("could not post the stop notice %s", name, exc_info=True)

    async def _send(self, name: str, found: list[_Stopped], admins: int | None) -> bool:
        """Post the notice *name* afresh, mentioning *admins* where given, and save where it
        landed. Whether it landed. The attempt is noted, for the schedule of the next."""
        change, _steps, job = found[0]
        self._notice_tried[name] = self._now()
        words = await self._words(
            name, found, admins=admins, tried_again=job["next_try_at"] is not None
        )
        message = await self._router.post_notice(
            words,
            self._view_of(change),
            interaction=await self._replies.answerable_in_place(change),
            mention_role=admins,
        )
        if message is None:
            return False
        landed = _Landed(
            message.channel.id, message.id, words, admins is not None, message.jump_url,
            self._reasons(found),
        )
        self._unsaved_notices[name] = landed
        await self._save(name, landed)
        return True

    async def _save(self, name: str, landed: _Landed) -> None:
        """Save the notice *name* as it stands in the log channel, and forget that it was not
        saved. Where no job of its name is stuck any more, as where a save went through on the save
        worker while its notice was being sent, its buttons are taken off instead. Raises where the
        save fails: the caller, `post`, answers for it."""
        kept = await self._keep_notice(name, landed)
        self._unsaved_notices.pop(name, None)
        self._notice_tried.pop(name, None)
        if not kept:
            await self._router.strip_view(landed.channel_id, landed.message_id)

    async def _keep_notice(self, name: str, landed: _Landed | None) -> bool:
        """Save, in one save, where the notice *name* stands and what it says, and mark the
        reasons for undrawn pictures it gave as told; forget the notice, where *landed* is None.
        One whose jobs are all done or gone is not saved. Whether the notice was saved."""
        kept = False
        async with self._locks.writing, get_connection(self._db_path) as db:
            if landed is None:
                await stop_notice_store.forget(db, name)
            elif kept := await self.shared(db, name, 0):
                await stop_notice_store.record(
                    db, name, channel_id=landed.channel_id, message_id=landed.message_id,
                    words=landed.words, mentioned=landed.mentioned, link=landed.link,
                )
                for job_id, reasons in landed.reasons:
                    cursor = await db.execute(
                        "SELECT result FROM queued_change_steps WHERE id = ? AND done_at IS NULL",
                        (job_id,),
                    )
                    row = await cursor.fetchone()
                    if row is not None and row["result"]:
                        await queue_store.record_kept(
                            db, job_id, with_reasons_told(json.loads(row["result"]), reasons)
                        )
            await db.commit()
        return kept

    async def strip(self, job: aiosqlite.Row) -> None:
        """Take account of the stop of *job*, as read before it cleared: its notice loses its
        buttons where it speaks of no other job, and else says so of the others."""
        if job["failing_since"] is None:
            return
        name = _name(job)
        async with self._keeping:
            notice = await self._read(name)
            current = (None if notice is None or notice["message_id"] is None
                       else (notice["channel_id"], notice["message_id"]))
            was = (None if job["notice_message_id"] is None
                   else (job["notice_channel_id"], job["notice_message_id"]))
            if await self._spoken_of(name):
                # A notice posted since for the jobs left is kept; the one it replaced is not.
                if was is not None and current is not None and was != current:
                    await self._router.strip_view(*was)
                await self.post(name)
                return
            unsaved = self._unsaved_notices.pop(name, None)
            self._notice_tried.pop(name, None)
            if not name.startswith("job:"):
                try:
                    await self._keep_notice(name, None)
                except sqlite3.Error:  # the buttons still come off, and the row is replaced
                    log.error("could not forget the stop notice %s", name, exc_info=True)
            stands = [current or was]
            if unsaved is not None:
                stands.append((unsaved.channel_id, unsaved.message_id))
            for target in dict.fromkeys(each for each in stands if each is not None):
                await self._router.strip_view(*target)

    # ── What it says ────────────────────────────────────────────────────────────────────────────

    async def _words(
        self, name: str, found: list[_Stopped], *, admins: int | None, tried_again: bool
    ) -> str:
        """What the notice *name* says of the jobs of *found*, the first being the one tried."""
        change, _steps, job = found[0]
        kind = None if job["fault_kind"] is None else FaultKind(job["fault_kind"])
        stuck = [await self._stuck(*each) for each in found]
        if change["work"] == WorkKind.STEPS.value:
            return stop_line(
                job["id"], stuck[0].job, stuck[0].request, stuck[0].asker, stuck[0].fault,
                change["lane"], kind=kind, tried_again=tried_again,
                follows_without=await self.follows_without(change, job["id"]),
                admins=admins, discard_warning=self._discard_warning(change, job),
            )
        if name.startswith("edits:"):
            return stuck_edits_line(
                int(name.partition(":")[2]), stuck, waiting=await self._waiting(found, name),
                kind=kind, tried_again=tried_again, admins=admins,
            )
        return stuck_job_line(
            stuck[0], holds_up=name.startswith("queue:"),
            waiting=await self._waiting(found[:1], name), kind=kind, tried_again=tried_again,
            follows_without=await self.follows_without(change, job["id"]), admins=admins,
            edit=self.is_edit(change),
        )

    async def _reworded(
        self, name: str, found: list[_Stopped], notice: aiosqlite.Row
    ) -> str | None:
        """What the standing notice *notice* is now to say, None where it says it already. The
        notice of a bug's promise of one more try still holds once that try is made."""
        job = found[0][2]
        admins = await self._admins_role() if notice["mentioned"] else None
        tried_again = job["next_try_at"] is not None
        words = await self._words(name, found, admins=admins, tried_again=tried_again)
        if notice["words"] == words:
            return None
        if job["fault_kind"] == FaultKind.BOT_FAULT.value and notice["words"] == await self._words(
            name, found, admins=admins, tried_again=not tried_again
        ):
            return None
        return words

    async def _stuck(
        self, change: aiosqlite.Row, steps: list[aiosqlite.Row], job: aiosqlite.Row
    ) -> StuckJob:
        asker = (
            "the bot" if change["actor_id"] is None
            else member_named(change["actor_display"], change["actor_id"])
        )
        return StuckJob(
            job["id"], await self._name_job(change, steps, job), change["what"], asker,
            job["last_failure"] or "a fault",
            job["fix"] if job["fault_kind"] == FaultKind.LEAGUE_TO_FIX.value else None,
        )

    async def _waiting(self, found: list[_Stopped], name: str) -> list[str]:
        """What waits behind the jobs of *found*, named, in the order of the queue: the later
        posts of a queue whose post is stuck, and whatever names one of them."""
        subject = found[0]
        spoken = {change["id"] for change, _steps, _job in found}
        waiting: dict[int, str] = {}
        async with get_connection(self._db_path) as db:
            for change, _steps, _job in found:
                cursor = await db.execute(
                    "SELECT * FROM queued_changes c WHERE c.state IN ('QUEUED', 'RUNNING') "
                    "AND ((? AND c.lane = ? AND c.work = 'POST' AND c.holds_up = 1) "
                    "OR c.id = ? OR EXISTS (SELECT 1 FROM json_each(c.waits_for) n "
                    "WHERE n.value = ?)) ORDER BY c.due_at, c.place, c.part, c.id",
                    (name.startswith("queue:"), change["lane"], change["needed_by"],
                     change["name"]),
                )
                for other in await cursor.fetchall():
                    earlier = (
                        name.startswith("queue:") and other["work"] == WorkKind.POST.value
                        and other["lane"] == change["lane"] and other["holds_up"]
                        and _in_order((other, [], other)) < _in_order(subject)
                    )
                    if other["id"] in spoken or earlier or other["id"] in waiting:
                        continue
                    steps = await read_steps(db, other["id"])
                    waiting[other["id"]] = (
                        await self._name_job(other, steps, steps[0]) if steps
                        else str(other["what"])
                    )
        return list(waiting.values())

    async def _spoken_of(self, name: str) -> list[_Stopped]:
        """The stopped jobs the notice *name* speaks of, in the order of their queue."""
        return sorted(
            (found for found in await stopped_jobs(self._db_path) if _name(found[2]) == name),
            key=_in_order,
        )

    async def _read(self, name: str) -> aiosqlite.Row | None:
        async with get_connection(self._db_path) as db:
            cursor = await db.execute("SELECT * FROM stop_notices WHERE name = ?", (name,))
            return await cursor.fetchone()

    def _view_of(self, change: aiosqlite.Row) -> QueueStopView:
        """The buttons of the notice speaking of *change*. Only edits share a notice with edits,
        so any job of a notice gives its buttons."""
        return self._view(not self.is_edit(change))

    @staticmethod
    def _reasons(found: list[_Stopped]) -> tuple[tuple[int, tuple[tuple[str, str], ...]], ...]:
        """The reasons for undrawn pictures a notice of *found* gives, by job."""
        given = (
            (job["id"], reasons_of(json.loads(job["result"]) if job["result"] else None))
            for _change, _steps, job in found
        )
        return tuple((job_id, reasons) for job_id, reasons in given if reasons)

    def _mention_due(self, found: list[_Stopped], *, mentioned: bool) -> bool:
        return any(
            job["fault_kind"] is not None and self._tries.mention_due(
                FaultKind(job["fault_kind"]),
                failing_since=datetime.fromisoformat(job["failing_since"]),
                now=self._now(), mentioned=mentioned,
            )
            for _change, _steps, job in found
        )

    async def _job(
        self, change_id: int, job_id: int
    ) -> tuple[list[aiosqlite.Row], aiosqlite.Row | None]:
        """The jobs of the change *change_id*, and among them the job *job_id*, None where it is
        gone."""
        async with get_connection(self._db_path) as db:
            steps = await read_steps(db, change_id)
        return steps, next((row for row in steps if row["id"] == job_id), None)

    def _discard_warning(self, change: aiosqlite.Row, row: aiosqlite.Row | None) -> str | None:
        """The stop notice's warning of what a Discard of the job *row* leaves, where its step
        has one (`Step.discard_warning`), else None."""
        change_type = self._type_of(change["kind"])
        step = None if change_type is None or row is None else change_type.steps.get(row["name"])
        return None if step is None else step.discard_warning

    async def follows_without(self, change: aiosqlite.Row, job_id: int) -> str | None:
        """What would follow without the job *job_id* of *change*, where its step can't be
        discarded (`Step.undiscardable`), and "" where the reading of it fails; None where the job
        may be discarded.

        A reader that raises is logged on the host: an undiscardable job is never taken for a
        discardable one for want of its reason."""
        change_type = self._type_of(change["kind"])
        if change_type is None:
            return None
        steps, row = await self._job(change["id"], job_id)
        step = None if row is None else change_type.steps.get(row["name"])
        job = change_type.job if isinstance(change_type, JobType) else None
        if row is None or step is None or (job is None and step.undiscardable is None):
            return None
        try:
            if job is not None:
                return job.undiscardable(json.loads(change["payload"]))
            assert step.undiscardable is not None  # returned above where neither says anything
            return await step.undiscardable(self._step_context(change, steps, row))
        except Exception:  # noqa: BLE001 — what is said and refused stands whatever the reader does
            log.error("could not say what dropping job %r of %s would leave", row["name"],
                      change["what"], exc_info=True)
            return ""

    async def _admins_role(self) -> int | None:
        config = await self._config.get_server_config()
        return None if config is None else config.league_admin_role_id

    async def _admins_to_notify(self, lane: str) -> int | None:
        """The league admins' role, where a stop notice of *lane* is to mention it, else None.

        A stop of the league's, a division's or the hub's queue always mentions them; a
        conversation's only where no other conversation's stop notice stands (one that has landed,
        saved or not, on a job still stopped), so that a burst of conversations notifies them once.
        Asked only of a notice about to be posted.
        """
        role = await self._admins_role()
        if role is None or not lane.startswith("channel:"):
            return role
        for change, _steps, job in await stopped_jobs(self._db_path):
            if not change["lane"].startswith("channel:") or change["lane"] == lane:
                continue
            if job["notice_message_id"] is not None or _name(job) in self._unsaved_notices:
                return None
        return role

    async def all_stopped_at(self, notice_message_id: int | None) -> list[_Stopped]:
        """The jobs the stop notice *notice_message_id* speaks of that still stop the queue, in the
        order of their queue; empty where there is none.

        A notice is found by the message saved for it, or by the queue's memory of one that has
        landed but whose save failed (`_unsaved_notices`), so that its buttons work meanwhile. A
        restart forgets that memory: the notice is then posted again and the first one's buttons are
        refused, as a notice of no stop (accepted)."""
        if notice_message_id is None:
            return []
        stopped = []
        for found in await stopped_jobs(self._db_path):
            unsaved = self._unsaved_notices.get(_name(found[2]))
            if notice_message_id in (found[2]["notice_message_id"],
                                     None if unsaved is None else unsaved.message_id):
                stopped.append(found)
        return sorted(stopped, key=_in_order)

    async def stopped_at(self, notice_message_id: int | None) -> _Stopped | None:
        """The job the stop notice *notice_message_id* is of, the first of `all_stopped_at`; None
        where it no longer stops the queue."""
        found = await self.all_stopped_at(notice_message_id)
        return found[0] if found else None

    def unsaved_reasons(self, job_id: int) -> tuple[tuple[str, str], ...] | None:
        """The reasons for undrawn pictures given by a notice of the job *job_id* that landed and
        could not be saved, None where there is no such notice."""
        for unsaved in self._unsaved_notices.values():
            for each, reasons in unsaved.reasons:
                if each == job_id:
                    return reasons
        return None
