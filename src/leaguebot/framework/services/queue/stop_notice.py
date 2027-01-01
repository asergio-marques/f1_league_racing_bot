"""The notice of a job the change queue is stopped at (#1206). `ChangeQueue` says when a job stops
and when its stop clears; `StopNotice` posts the notice, keeps where it landed, posts it again
where it did not land, finds the job a press was made on, and takes the buttons off. It is made by
`make_change_queue`.

**The stop notice is one log-channel message** carrying the stop line and the buttons. It is
posted by the router's `post_notice`, after the stop's save and never on the log-line retry queue
(that would send it again without its buttons), and posted again by the queue, at start-up and on
each pass of the worker, while `notice_message_id` is empty. `strip_view` takes the buttons off
once the job clears.

A notice that has landed whose save of `notice_message_id` failed is kept in memory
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
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import LEAGUE_LANE, reasons_of, with_reasons_told
from leaguebot.framework.services.queue.change_types import ChangeType
from leaguebot.framework.services.queue.queue_locks import QueueLocks
from leaguebot.framework.services.queue.queue_order import stopped_jobs
from leaguebot.framework.services.queue.queue_stop_view import QueueStopView
from leaguebot.framework.services.queue.replies import Replies
from leaguebot.framework.stores import queue_store
from leaguebot.framework.utils.log_lines import stop_line
from leaguebot.framework.utils.member_names import member_named

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.league_settings import LeagueSettings
    from leaguebot.framework.services.posting.output_router import OutputRouter

log = logging.getLogger(__name__)

#: When the bot tries a stopped job again, in minutes after its first failure. After the last the
#: bot no longer tries on its own, and only Retry or Discard moves the queue. A notice that has
#: not landed is posted again at the same marks.
RETRY_AFTER = (1, 5, 10, 15, 30, 60)

#: How often the stop notice is posted again, once the marks of `RETRY_AFTER` are spent and it has
#: still not landed.
NOTICE_REPOST_EVERY = timedelta(hours=1)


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
        now: Callable[[], datetime],
        type_of: Callable[[str], ChangeType | None],
        name_job: Callable[
            [aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row], Awaitable[str]
        ],
        view: Callable[[], QueueStopView],
    ) -> None:
        self._db_path = db_path
        self._router = router
        self._config = config_service
        self._locks = locks
        self._replies = replies
        self._now = now
        # The change type registered under a kind, None for one the queue does not know.
        self._type_of = type_of
        # What the job a change is stopped at is doing, as a line names it.
        self._name_job = name_job
        # The buttons of a notice, which press the queue's Retry and Discard.
        self._view = view
        # When each stopped job's notice was last attempted, for the job whose notice has not
        # landed: the schedule of its re-posting. Lost at a restart, which posts it at once.
        self._notice_tried: dict[int, datetime] = {}
        # A stop notice that has landed in the log channel but whose message could not be saved
        # on its job, by job id: the channel, the message and the reasons for undrawn pictures it
        # gave. Posted again would be a second notice, so the save is tried again instead. Lost at
        # a restart; see `post`.
        self._unsaved_notices: dict[int, tuple[int, int, tuple[tuple[str, str], ...]]] = {}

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
                message = await self._router.post_notice(
                    stop_line(job_id, job, change["what"], asker, fault,
                              change["lane"], admins=admins,
                              discard_warning=await self._discard_warning(change, job_id)),
                    self._view(),
                    interaction=await self._replies.answerable_in_place(change),
                    mention_role=admins,
                )
                if message is None:
                    return
                landed = (message.channel.id, message.id, reasons)
                self._unsaved_notices[job_id] = landed
            await self._keep_notice(job_id, *landed)
            self._unsaved_notices.pop(job_id, None)
        except Exception:  # noqa: BLE001 — the stop stands; the notice, or its save, is tried again
            log.error("could not post the stop notice of job %s (change %s)", job_id,
                      change["id"], exc_info=True)

    async def _discard_warning(self, change: aiosqlite.Row, job_id: int) -> str | None:
        """The stop notice's warning of what a Discard of the job *job_id* leaves, where its step
        has one (`Step.discard_warning`), else None."""
        change_type = self._type_of(change["kind"])
        if change_type is None:
            return None
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT name FROM queued_change_steps WHERE id = ?", (job_id,)
            )
            row = await cursor.fetchone()
        step = None if row is None else change_type.steps.get(row["name"])
        return None if step is None else step.discard_warning

    async def _keep_notice(
        self, job_id: int, channel_id: int, message_id: int,
        reasons: tuple[tuple[str, str], ...],
    ) -> None:
        """Save where the stop notice of the job *job_id* landed, on the job, and mark the
        *reasons* for undrawn pictures it gave as told. Raises where the save fails: the caller,
        `post`, answers for it."""
        async with self._locks.writing, get_connection(self._db_path) as db:
            await queue_store.record_stop_notice(
                db, job_id, channel_id=channel_id, message_id=message_id
            )
            if reasons:
                cursor = await db.execute(
                    "SELECT result FROM queued_change_steps WHERE id = ?", (job_id,)
                )
                row = await cursor.fetchone()
                if row is not None and row["result"]:
                    await queue_store.record_kept(
                        db, job_id, with_reasons_told(json.loads(row["result"]), reasons)
                    )
            await db.commit()

    async def _admins_to_notify(self, lane: str) -> int | None:
        """The league admins' role, where a stop notice of *lane* is to mention it, else None.

        A league stop always mentions them; a conversation's only where no other conversation's
        stop notice stands (one that has landed, saved or not, on a job still stopped), so that a
        burst of conversations notifies them once. Asked only of a notice that has not landed, so a
        re-post, which is the first landing where the first post was refused, mentions them. A
        notice that has landed but whose save failed (`_unsaved_notices`) stands, as a saved one
        does. A retried save, like the hour's and the restart's lines, mentions nobody.
        """
        config = await self._config.get_server_config()
        role = None if config is None else config.league_admin_role_id
        if role is None or lane == LEAGUE_LANE:
            return role
        unsaved = list(self._unsaved_notices)
        async with get_connection(self._db_path) as db:
            cursor = await db.execute(
                "SELECT 1 FROM queued_change_steps s JOIN queued_changes c ON c.id = s.change_id "
                "WHERE s.done_at IS NULL AND s.failing_since IS NOT NULL "
                f"AND (s.notice_message_id IS NOT NULL OR s.id IN ({','.join('?' * len(unsaved))})) "
                "AND c.state IN ('QUEUED', 'RUNNING') "
                "AND c.lane <> ? AND c.lane <> ? LIMIT 1",
                (*unsaved, LEAGUE_LANE, lane),
            )
            standing = await cursor.fetchone()
        return None if standing is not None else role

    def due(self, job: aiosqlite.Row) -> datetime:
        """When the stop notice of *job*, which has not landed, is next to be posted: at once where
        it has not been tried since the bot started, then at the first retry mark after the last
        attempt, and hourly once the marks are spent."""
        tried = self._notice_tried.get(job["id"])
        if tried is None:
            return self._now()
        since = datetime.fromisoformat(job["failing_since"])
        marks = (since + timedelta(minutes=minutes) for minutes in RETRY_AFTER)
        return next((mark for mark in marks if mark > tried), tried + NOTICE_REPOST_EVERY)

    async def post_missing(self, lane: str | None = None) -> None:
        """Post again the stop notice of every stopped job whose notice is not saved, where it
        is due (a job whose notice landed but is not saved has only its save tried again, through
        `post`): at start-up and at the end of each pass of a lane's worker, no more often
        than the retry marks (`due`) and hourly once they are spent.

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

        A notice is found by the message saved on its job, or by the queue's memory of one that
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
        queue's memory of it: the message saved on the job, else the one that has landed but whose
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
