"""The notice of a job the change queue is stopped at (#1206). `ChangeQueue` says when a job stops
and when its stop clears; `StopNotice` posts the notice, keeps where it landed, posts it again
where it did not land, finds the job a press was made on, and takes the buttons off. It is made by
`make_change_queue`.

**The stop notice is one log-channel message** carrying the stop line and the buttons. It is
posted by the router's `post_notice`, after the stop's save and never on the log-line retry queue
(that would send it again without its buttons), and posted again by the queue, at start-up and on
each pass of the worker, while `stop_notices` holds no message for the job. `strip_view` takes the buttons off
once the job clears.

A notice that has landed whose save in `stop_notices` failed is kept in memory
(`_unsaved_notices`), and only that save is tried again: the notice is not posted again, and the
admins are not mentioned again. Meanwhile the notice's buttons work and it counts as standing, and
it loses its buttons when its stop clears, as a recorded one does. The memory is lost at a restart:
a restart before the save lands posts the notice again and mentions the admins again, and the first
notice's buttons are refused as those of a notice of no stop and stay on it (accepted).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import reasons_of, with_reasons_told
from leaguebot.framework.models.fault import FaultKind
from leaguebot.framework.services.queue.change_types import ChangeType, StepContext
from leaguebot.framework.services.queue.queue_locks import QueueLocks
from leaguebot.framework.services.queue.queue_order import read_steps, stopped_jobs
from leaguebot.framework.services.queue.queue_stop_view import QueueStopView
from leaguebot.framework.services.queue.replies import Replies
from leaguebot.framework.services.queue.tries import Tries
from leaguebot.framework.stores import queue_store, stop_notice_store
from leaguebot.framework.utils.log_lines import stop_line
from leaguebot.framework.utils.member_names import member_named

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.league_settings import LeagueSettings
    from leaguebot.framework.services.posting.output_router import OutputRouter

log = logging.getLogger(__name__)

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
        view: Callable[[], QueueStopView],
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
        # The buttons of a notice, which press the queue's Retry and Discard.
        self._view = view
        # What the step of a job is handed, for what it says would follow without the job.
        self._step_context = step_context
        # When each stopped job's notice was last attempted, for the job whose notice has not
        # landed: the schedule of its re-posting. Lost at a restart, which posts it at once.
        self._notice_tried: dict[int, datetime] = {}
        # A stop notice that has landed in the log channel but whose message could not be saved
        # for its job, by job id: the channel, the message, the reasons for undrawn pictures it
        # gave and what it says. Posted again would be a second notice, so the save is tried again instead. Lost at
        # a restart; see `post`.
        self._unsaved_notices: dict[int, tuple[int, int, tuple[tuple[str, str], ...], str]] = {}

    def forget(self) -> None:
        """Forget when each notice was tried, and those landed and not saved."""
        self._notice_tried.clear()
        self._unsaved_notices.clear()

    async def post(
        self, change: aiosqlite.Row, job_id: int, job: str, fault: str,
        reasons: tuple[tuple[str, str], ...] = (),
    ) -> None:
        """Post the stop notice of the job *job_id*, named *job* and failing with *fault*, to the
        log channel with its Retry and Discard buttons, and keep where it landed on the job, with
        the *reasons* for undrawn pictures that *fault* gives, marked as told.

        Never raises: where the post fails the stop stands (the router has told the member), the
        attempt is noted and `post_missing` tries again on its schedule. A notice that
        lands but whose save fails is kept in `_unsaved_notices`, and the schedule then tries only
        the save, through here again, posting nothing and mentioning no one. A restart forgets
        that memory, so the notice is posted again, the admins mentioned again and the first
        notice's buttons left refused and on (accepted). The notice goes
        through the router's `post_notice`, which never puts it on the log lines' retry queue, as
        that would send it again without its buttons. The queue's own telling, of an outcome, a
        stop or a press, never undoes what it tells: the stop stands.
        """
        self._notice_tried[job_id] = self._now()
        try:
            landed = self._unsaved_notices.get(job_id)
            if landed is None:
                admins = await self._admins_to_notify(change["lane"])
                asker = (
                    "the bot" if change["actor_id"] is None
                    else member_named(change["actor_display"], change["actor_id"])
                )
                _steps, row = await self._job(change["id"], job_id)
                words = stop_line(
                    job_id, job, change["what"], asker, fault, change["lane"],
                    kind=(None if row is None or row["fault_kind"] is None
                          else FaultKind(row["fault_kind"])),
                    tried_again=row is not None and row["next_try_at"] is not None,
                    follows_without=await self.follows_without(change, job_id),
                    admins=admins,
                    discard_warning=self._discard_warning(change, row),
                )
                message = await self._router.post_notice(
                    words,
                    self._view(),
                    interaction=await self._replies.answerable_in_place(change),
                    mention_role=admins,
                )
                if message is None:
                    return
                landed = (message.channel.id, message.id, reasons, words)
                self._unsaved_notices[job_id] = landed
            await self._keep_notice(job_id, *landed)
            self._unsaved_notices.pop(job_id, None)
        except Exception:  # noqa: BLE001 — the stop stands; the notice, or its save, is tried again
            log.error("could not post the stop notice of job %s (change %s)", job_id,
                      change["id"], exc_info=True)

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
        if row is None or step is None or step.undiscardable is None:
            return None
        try:
            return await step.undiscardable(self._step_context(change, steps, row))
        except Exception:  # noqa: BLE001 — what is said and refused stands whatever the reader does
            log.error("could not say what dropping job %r of %s would leave", row["name"],
                      change["what"], exc_info=True)
            return ""

    async def _keep_notice(
        self, job_id: int, channel_id: int, message_id: int,
        reasons: tuple[tuple[str, str], ...], words: str,
    ) -> None:
        """Save the stop notice of the job *job_id*, where it landed and what it says, and mark the *reasons* for undrawn pictures it gave as told. A job
        done or gone keeps none. Raises where the save fails: the caller, `post`, answers for
        it."""
        async with self._locks.writing, get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT done_at, result FROM queued_change_steps WHERE id = ?", (job_id,)
            )
            row = await cursor.fetchone()
            if row is None or row["done_at"] is not None:
                return
            await stop_notice_store.record(
                db, stop_notice_store.job_notice(job_id), channel_id=channel_id,
                message_id=message_id, words=words,
            )
            if reasons and row["result"]:
                await queue_store.record_kept(
                    db, job_id, with_reasons_told(json.loads(row["result"]), reasons)
                )
            await db.commit()

    async def _admins_to_notify(self, lane: str) -> int | None:
        """The league admins' role, where a stop notice of *lane* is to mention it, else None.

        A stop of the league's, a division's or the hub's queue always mentions them; a conversation's only where no other conversation's
        stop notice stands (one that has landed, saved or not, on a job still stopped), so that a
        burst of conversations notifies them once. Asked only of a notice that has not landed, so a
        re-post, which is the first landing where the first post was refused, mentions them. A
        notice that has landed but whose save failed (`_unsaved_notices`) stands, as a saved one
        does. A retried save mentions nobody.
        """
        config = await self._config.get_server_config()
        role = None if config is None else config.league_admin_role_id
        if role is None or not lane.startswith("channel:"):
            return role
        unsaved = list(self._unsaved_notices)
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT 1 FROM queued_change_steps s JOIN queued_changes c ON c.id = s.change_id "
                "LEFT JOIN stop_notices n ON n.name = 'job:' || s.id "
                "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
                f"AND (n.message_id IS NOT NULL OR s.id IN ({','.join('?' * len(unsaved))})) "
                "AND c.state IN ('QUEUED', 'RUNNING') "
                "AND c.lane LIKE 'channel:%' AND c.lane <> ? LIMIT 1",
                (*unsaved, lane),
            )
            standing = await cursor.fetchone()
        return None if standing is not None else role

    def due(self, job: aiosqlite.Row) -> datetime:
        """When the stop notice of *job*, which has not landed, is next to be posted: at once where
        it has not been tried since the bot started, then at the times a job is tried
        (`Tries.repost_due`), whether or not this one is still tried."""
        tried = self._notice_tried.get(job["id"])
        if tried is None:
            return self._now()
        return self._tries.repost_due(
            failing_since=datetime.fromisoformat(job["failing_since"]), tried=tried
        )

    async def post_missing(self, lane: str | None = None) -> None:
        """Post again the stop notice of every stopped job whose notice is not saved, where it
        is due (a job whose notice landed but is not saved has only its save tried again, through
        `post`): at start-up and at the end of each pass of a lane's worker, no sooner than
        `due` says.

        On *lane*, that lane's alone, the caller holding its lock; without one, every lane's, which
        only the start does, before any lane has a task."""
        for change, steps, job in await stopped_jobs(
            self._db_path, without_notice=True, lane=lane
        ):
            if self.due(job) > self._now():
                continue
            name = await self._name_job(change, steps, job)
            kept = json.loads(job["result"]) if job["result"] else None
            await self.post(
                change, job["id"], name, job["last_failure"] or "a fault", reasons_of(kept)
            )

    async def stopped_at(
        self, notice_message_id: int | None
    ) -> tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row] | None:
        """The job the stop notice *notice_message_id* is of, with its change and the change's
        steps, where it still stops the queue; None where it does not.

        A notice is found by the message saved for its job, or by the queue's memory of one that
        has landed but whose save failed (`_unsaved_notices`), so that its buttons work meanwhile.
        A restart forgets that memory: the notice is then posted again and the first one's
        buttons are refused, as a notice of no stop (accepted; see `post`)."""
        if notice_message_id is None:
            return None
        for found in await stopped_jobs(self._db_path):
            unsaved = self._unsaved_notices.get(found[2]["id"])
            if notice_message_id in (found[2]["notice_message_id"],
                                     None if unsaved is None else unsaved[1]):
                return found
        return None

    def unsaved_reasons(self, job_id: int) -> tuple[tuple[str, str], ...] | None:
        """The reasons for undrawn pictures given by a notice of the job *job_id* that landed and
        could not be saved, None where there is no such notice."""
        unsaved = self._unsaved_notices.get(job_id)
        return None if unsaved is None else unsaved[2]

    def _notice_of(self, row: aiosqlite.Row) -> tuple[int, int] | None:
        """Where the stop notice of the job *row* is (channel id, message id), and forget the
        queue's memory of it: the message saved for the job, else the one that has landed but whose
        save failed (`_unsaved_notices`); None where the job has no notice. Called once the job's
        stop has cleared, so that the notice loses its buttons whether or not its save landed."""
        unsaved = self._unsaved_notices.pop(row["id"], None)
        if row["notice_message_id"] is not None:
            return (row["notice_channel_id"], row["notice_message_id"])
        return None if unsaved is None else unsaved[:2]

    async def strip(self, row: aiosqlite.Row) -> None:
        """Take the buttons off the stop notice of the job *row*, where it has one (`_notice_of`)."""
        notice = self._notice_of(row)
        if notice is not None:
            await self._router.strip_view(*notice)
