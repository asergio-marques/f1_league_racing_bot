"""Discard on the notice of a job the change queue is stopped at (#1206): carried out, or refused.
`ChangeQueue.discard`, which the notice's button presses, hands the press to `Discards`, made by
`make_change_queue`.

**A job whose loss could stop a season from being started or completed, or would leave the league
no way to put it right, cannot be discarded** (`Step.undiscardable`; the core specification's
[COR-QUE-067]): the arming of a round's timed work, the opening of a round's
results submission, a cancellation's save once its timed work is removed, the closing jobs of a
review, the signup jobs that settle a driver, and the like. Dropping one would leave a round that
never runs or never ends, a driver nobody can settle, or records the bot would go on holding
wrongly, and nothing else puts it right. Its Discard is refused and recorded as any refused press
is, the job stays stopped, and only Retry, or the bot's own tries, clears it. Every such job is one
a Retry can always clear: where its work is no longer owed, its `still_due` drops it or it
completes doing nothing, so that an undiscardable job is never one that can only fail. The notice
keeps its Discard button all the same, so that only the notice of failed edits is without it
(`QueueStopView`). A change stopped at its check, before any job
ran, sits on its first job, so its Discard is refused where that job cannot be discarded (a round's
results submission opening, a restart's clearing, a signup's review panel), and drops the whole
change where only a later job cannot.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import ChangeOrigin, ChangeState, FollowOn, WorkKind
from leaguebot.framework.models.posts import Unworked
from leaguebot.framework.services.queue.audit_service import record_change_on
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    DiscardedContext,
    SavedLines,
)
from leaguebot.framework.services.queue.job_kinds import JobType, PostJob, SaveJob, doubted_channel
from leaguebot.framework.services.queue.queue_locks import QueueLocks
from leaguebot.framework.services.queue.queue_order import worker_of
from leaguebot.framework.services.queue.replies import Replies
from leaguebot.framework.services.queue.stop_notice import StopNotice
from leaguebot.framework.stores import queue_store
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    discarded_line,
    refuse,
    unworked_post_line,
)
from leaguebot.framework.utils.member_names import interaction_member

if TYPE_CHECKING:
    from leaguebot.framework.services.posting.league_settings import LeagueSettings
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.services.queue.authority import AuthorityTiers

log = logging.getLogger(__name__)

#: A job the queue is stopped at, with its change and the change's steps.
_Stopped = tuple[aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row]


class Discards:
    """Carries out Discard, or refuses it; see the module."""

    def __init__(
        self,
        db_path: str,
        *,
        router: "OutputRouter",
        config_service: "LeagueSettings",
        tiers: "AuthorityTiers",
        locks: QueueLocks,
        replies: Replies,
        notices: StopNotice,
        now: Callable[[], datetime],
        type_of: Callable[[str], ChangeType | None],
        name_job: Callable[
            [aiosqlite.Row, list[aiosqlite.Row], aiosqlite.Row], Awaitable[str]
        ],
        owed_pictures: Callable[
            [aiosqlite.Row, aiosqlite.Row, dict[str, Any] | None], PictureLines
        ],
        ask_on: Callable[[aiosqlite.Connection, aiosqlite.Row, FollowOn, datetime], Awaitable[None]],
        undoing: Callable[
            [aiosqlite.Connection, aiosqlite.Row], Awaitable[tuple[FollowOn, ...]]
        ],
        tell: Callable[[discord.Interaction, str], Awaitable[None]],
        forget_retry: Callable[[int], None],
        end_post: Callable[[aiosqlite.Row], Awaitable[None]],
        release: Callable[[aiosqlite.Row], None],
        wake: Callable[[], None],
        compare: Callable[
            [aiosqlite.Connection, aiosqlite.Row, datetime], Awaitable[tuple[Unworked, ...]]
        ],
        told: Callable[[tuple[Unworked, ...]], None],
    ) -> None:
        self._db_path = db_path
        self._router = router
        self._config = config_service
        self._tiers = tiers
        self._locks = locks
        self._replies = replies
        self._notices = notices
        self._now = now
        # The change type registered under a kind, None for one the queue does not know.
        self._type_of = type_of
        # What the job a change is stopped at is doing, as a line names it.
        self._name_job = name_job
        # What the log is still owed of the pictures of a job that will post nothing more.
        self._owed_pictures = owed_pictures
        # Queues a follow-on of a change in the caller's save, made at that save's time.
        self._ask_on = ask_on
        # What undoes the work on Discord done for a save that will not go through.
        self._undoing = undoing
        # Answers the member who pressed, seen by them alone.
        self._tell = tell
        self._forget_retry = forget_retry
        # Tells what became of a post a Discard ended, and lets go of it.
        self._end_post = end_post
        # Lets go of a change's interaction and wakes the worker; `wake` only wakes it.
        self._release = release
        self._wake = wake
        # Compares the posts of a change's queue in the caller's save, asking what is then owed,
        # and takes the bugs it met as told once their lines are saved.
        self._compare = compare
        self._told = told

    async def discard(
        self, notice_message_id: int | None, interaction: discord.Interaction
    ) -> None:
        """Discard on the stop notice *notice_message_id*, pressed through *interaction*.

        Like Retry it works directly on the queue's own records, and it is refused in the same
        two cases, and also to anyone who is not a league admin, and where the worker is trying
        the job's change at that moment (the press is then to be made again once the try has
        ended: a job being tried is not dropped under the worker). It is refused, too, where the
        job's step is marked undiscardable (`Step.undiscardable`): the refusal is private, with
        one line in the log channel as any refused press has, says what would follow from
        dropping the job, and saves nothing, so that the job stays stopped until a Retry or one of
        the bot's own tries clears it. Otherwise one save drops the job alone: it is marked done
        with the result `{"discarded": {"by", "at"}}` and what a failure had kept of its partial
        result, so that the change's outcome tells what was not done, the mark holding as `standing`
        a link to each message the job left standing, where it left any (`StepView.left_standing`),
        and the request's later jobs run on; a change that had not started, which stopped at its
        check, ends DISCARDED whole, as does a post's change, which holds that one job, so that a
        post asked for again from then on is a new one. The same save writes the log line naming the
        admin, job #N and what was not done, and the `CHANGE_JOB_DISCARDED` audit record. A save is
        dropped whole, and what was done on Discord for it is undone by jobs asked in the same save.
        The save of a Discard of a post or of a save then compares the posts of its queue and asks
        what is owed now the job is gone.
        Then the worker is woken and the notice loses its buttons.

        A press that is not refused at once is acknowledged, then waits for the stopped lane's own
        lock (`QueueLocks.working`, before the lock its worker chooses under, `QueueLocks.choosing`,
        as the lock order has it), which a repair running past the stop may hold for a while. The
        job is read again and saved under both; `asking` is let go, and the lines are delivered with
        the lane's lock still held, so that the lane's worker cannot finish the change, and write
        its reply, before the lines are in the log channel, while no other lane's request waits for
        it. A save's are delivered with its worker's lock let go. Pinned by
        `test_a_discard_does_not_hold_up_another_lane_while_it_tells_the_log` and
        `test_a_discard_pressed_while_a_repair_runs_past_the_stop_is_answered_at_once`
        (`tests/framework/test_change_queue_drawn.py`).
        """
        found = await self._notices.stopped_at(notice_message_id)
        what = "Discard of a stopped job" if found is None else f"Discard of job #{found[2]['id']}"
        config = await self._config.get_server_config()
        member = interaction.user
        tiers = self._tiers
        if not isinstance(member, discord.Member) or not tiers.is_league_admin(config, member):
            await refuse(
                interaction, "⛔ Only a league admin may discard a stopped job.", what=what
            )
            return
        if found is None:
            await refuse(
                interaction,
                "⛔ That job is no longer stuck, so there is nothing to discard.",
                what=what,
            )
            return
        change = found[0]
        refusal = await self._undiscardable_refusal(*found)
        if refusal is not None:
            await refuse(interaction, refusal, what=what)
            return
        gone = "⛔ That job is no longer stuck, so there is nothing to discard."
        # Under the lock the worker holds as it chooses a change and takes it in hand.
        async with self._locks.choosing(worker_of(change)):
            busy = self._locks.in_hand(worker_of(change), change["id"])
        if busy:
            await refuse(
                interaction,
                f"⛔ Job #{found[2]['id']} is being tried now. Press Discard again once the "
                f"try has ended, if {self._notices.still_stuck(change)}.",
                what=what,
            )
            return
        await self._hold_the_press(interaction)
        async with self._locks.working(worker_of(change)):
            async with self._locks.choosing(worker_of(change)):
                # Read again under the locks: a try that ended while this press waited for them
                # may have kept more of its partial result, and the discard is saved from what
                # stands now.
                found = await self._notices.stopped_at(notice_message_id)
                if found is not None:
                    change, steps, job = found
                    name = await self._name_job(change, steps, job)
                    # A job that waits to be tried again reads as not started, and is its
                    # step's to discard all the same.
                    # A save goes whole too, with the work done on Discord for it undone.
                    started = (change["state"] == ChangeState.RUNNING.value
                               or change["work"] in (WorkKind.POST.value, WorkKind.DISCORD.value))
                    now = self._now()
                    follow_ons = () if started else self._discard_follow_ons(change)
                    saved = await self._save_discard(
                        interaction, change, job, name, started=started, now=now,
                        follow_ons=follow_ons,
                    )
            # A save goes whole, so its worker has nothing of it left to finish: its lines are
            # told with the worker's lock let go, as the save worker waits for nothing on Discord.
            of_save = change["work"] == WorkKind.SAVE.value
            if found is not None and saved is not None:
                self._forget_retry(job["id"])
                if not of_save:
                    await self._tell_of_discard(interaction, change, job, name, saved)
        if found is None or saved is None:
            await refuse(interaction, gone, what=what)
            return
        if of_save:
            await self._tell_of_discard(interaction, change, job, name, saved)
        await self._notices.strip(job)
        if change["work"] == WorkKind.POST.value:
            await self._end_post(change)
            self._wake()
        elif not started:
            await self._replies.update(
                change,
                f"⛔ {change['what'][:1].upper() + change['what'][1:]} was discarded by a league "
                f"admin: nothing of it was done.",
            )
            self._release(change)
        else:
            self._wake()

    async def _tell_of_discard(
        self,
        interaction: discord.Interaction,
        change: aiosqlite.Row,
        job: aiosqlite.Row,
        name: str,
        saved: SavedLines,
    ) -> None:
        """Answer the presser and deliver the lines of a Discard that has been saved."""
        await self._tell(interaction, f"🗑️ Job #{job['id']} ({name}) is discarded.")
        links = await self._router.deliver_queued(saved.ids, interaction=interaction)
        self._replies.keep_link(change["id"], job["id"], saved.linked, links)

    @staticmethod
    async def _hold_the_press(interaction: discord.Interaction) -> None:
        """Acknowledge a press whose answer must wait, privately, so that Discord's three seconds
        do not lapse. A failed call to Discord is logged and passed over: the press is carried
        out whether or not Discord took this."""
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=True)
        except UPLOAD_FAULTS:
            log.warning("could not acknowledge a press on a stop notice", exc_info=True)

    async def _undiscardable_refusal(
        self, change: aiosqlite.Row, steps: list[aiosqlite.Row], job: aiosqlite.Row
    ) -> str | None:
        """The refusal of a Discard on *job*, or None where its step may be discarded
        (`StopNotice.follows_without`). An edit may not be (`StopNotice.is_edit`). Where what
        would follow can't be read, the press is still refused, the job named in its place.
        """
        follows = (
            "" if self._notices.is_edit(change)
            else await self._notices.follows_without(change, job["id"])
        )
        if follows is None:
            return None
        if not follows:
            name = await self._name_job(change, steps, job)
            return (f"⛔ Job #{job['id']} ({name}) can't be discarded. Fix what stopped it and "
                    f"press **Retry**.")
        return (f"⛔ This job can't be discarded: without it {follows}. Fix what stopped it and "
                f"press **Retry**.")

    def _discard_follow_ons(self, change: aiosqlite.Row) -> tuple[FollowOn, ...]:
        """The follow-ons the change type's `on_discarded` asks for a member's change discarded
        before it started. A hook that raises is logged and asks none: the Discard goes ahead,
        since a Discard refused for it would be refused again at every press."""
        change_type = self._type_of(change["kind"])  # a kind the bot no longer knows has none
        on_discarded = None if change_type is None else change_type.on_discarded
        if on_discarded is None or change["origin"] != ChangeOrigin.MEMBER.value:
            return ()
        try:
            return on_discarded(
                DiscardedContext(
                    json.loads(change["payload"]),
                    change["actor_id"],
                    change["what"],
                    self._replies.updatable(change) is not None,
                )
            )
        except Exception:  # noqa: BLE001 — the Discard goes ahead whatever the hook does
            log.error("the discard hook of %s raised (change %s)", change["what"],
                      change["id"], exc_info=True)
            return ()

    async def _record_discarded(
        self, db: aiosqlite.Connection, change: aiosqlite.Row, now: datetime
    ) -> None:
        """Write, in the Discard's save, what the post or save job of *change* leaves to be
        remembered (`PostJob.discarded`, `SaveJob.discarded`). Nothing for any other change."""
        change_type = self._type_of(change["kind"])
        if not isinstance(change_type, JobType) or not isinstance(
                change_type.job, PostJob | SaveJob):
            return
        if change_type.job.discarded is not None:
            await change_type.job.discarded(db, json.loads(change["payload"]), now)

    def _left_by_hand(self, change: aiosqlite.Row) -> str | None:
        """What is left to do by hand where the job of *change* is discarded, as its kind says
        (`job_kinds`); None where there is nothing, and for a change with a chain of steps."""
        change_type = self._type_of(change["kind"])
        if not isinstance(change_type, JobType) or change_type.job is None:
            return None
        return change_type.job.by_hand(json.loads(change["payload"]))

    async def _standing_links(self, job: aiosqlite.Row) -> tuple[str, ...]:
        """A link to each message the job *job* keeps as left standing (`new`, one id or a list,
        in `channel_id`), for its Discard's line and for the change's outcome to name. They are
        formed once and saved in the discard mark, so that the log and the reply name the same
        messages. A job whose messages may stand in more than one channel keeps the links
        themselves (`standing_links`)."""
        kept = json.loads(job["result"]) if job["result"] else {}
        if kept.get("standing_links"):
            return tuple(str(each) for each in kept["standing_links"])
        raw, channel_id = kept.get("new"), kept.get("channel_id")
        if not raw or channel_id is None:
            return ()
        server_id = await self._config.get_league_server_id()
        return tuple(
            f"https://discord.com/channels/{server_id}/{channel_id}/{message_id}"
            for message_id in (raw if isinstance(raw, list) else [raw])
        )

    async def _save_discard(
        self,
        interaction: discord.Interaction,
        change: aiosqlite.Row,
        job: aiosqlite.Row,
        name: str,
        *,
        started: bool,
        now: datetime,
        follow_ons: tuple[FollowOn, ...] = (),
    ) -> SavedLines | None:
        """Save a Discard in one save, with its line, what the log is still owed of the job's
        pictures (`unposted_picture_lines`), its audit record and the *follow_ons* the change
        type's `on_discarded` asked for.

        Returns the lines queued, with the id of the one holding the pictures' notices, or None
        where the save matched no row: the job had cleared since it was found.
        """
        member = interaction.user
        presser = interaction_member(interaction)
        standing = await self._standing_links(job) if started else ()
        ids: list[int] = []
        linked: int | None = None
        unworked: tuple[Unworked, ...] = ()
        may_stand_in: str | None = None
        async with self._locks.writing, get_connection(self._db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                if started:
                    kept = json.loads(job["result"]) if job["result"] else {}
                    mark: dict[str, Any] = {"by": presser, "at": now.isoformat()}
                    if standing:
                        mark["standing"] = list(standing)
                    discarded = {**kept, "discarded": mark}
                    channel_id = (
                        doubted_channel(kept) if change["work"] == WorkKind.POST.value else None)
                    may_stand_in = None if channel_id is None else f"<#{channel_id}>"
                    dropped = await queue_store.discard_job(db, job["id"], discarded, at=now)
                    # A post holds this one job, so it ends with it: one still to end would
                    # count as the post waiting, and asking for it again would add nothing.
                    if dropped and change["work"] == WorkKind.POST.value:
                        await queue_store.set_state(db, change["id"], ChangeState.DISCARDED)
                        await self._record_discarded(db, change, now)
                else:
                    dropped = await queue_store.discard_change(db, change["id"])
                    if dropped and change["work"] == WorkKind.SAVE.value:
                        await queue_store.drop_first_work(db, change["id"], failed=None)
                        follow_ons = (*follow_ons, *await self._undoing(db, change))
                        await self._record_discarded(db, change, now)
                if dropped:
                    line_id = await self._router.queue_log_on(
                        db,
                        discarded_line(
                            presser, job["id"], name, change["what"], standing,
                            self._left_by_hand(change), may_stand_in,
                        ),
                    )
                    if line_id is not None:
                        ids.append(line_id)
                    if started:
                        pictured = self._owed_pictures(change, job, kept)
                        for index, line in enumerate(pictured.lines):
                            line_id = await self._router.queue_log_on(db, line)
                            if line_id is not None:
                                ids.append(line_id)
                                if index == pictured.linked:
                                    linked = line_id
                    await record_change_on(
                        db,
                        actor_id=member.id,
                        actor_name=str(member),
                        change_type="CHANGE_JOB_DISCARDED",
                        old_value={"job": job["id"], "step": job["name"],
                                   "change": change["id"], "request": change["what"],
                                   "failing_since": job["failing_since"],
                                   "last_failure": job["last_failure"]},
                        new_value={"discarded": True,
                                   "change_ended": (not started
                                                    or change["work"] == WorkKind.POST.value)},
                        now=now,
                    )
                    for follow_on in follow_ons:
                        await self._ask_on(db, change, follow_on, now)
                    # With the job gone, a post it held back may be owed something at once: an
                    # edit or a move of the one left standing, or the forecast that waited for a
                    # draw. Asked in this save, as after any other.
                    if change["work"] in (WorkKind.POST.value, WorkKind.SAVE.value):
                        unworked = await self._compare(db, change, now)
                        for each in unworked:
                            line_id = await self._router.queue_log_on(
                                db, unworked_post_line(each.called))
                            if line_id is not None:
                                ids.append(line_id)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        self._told(unworked)
        return SavedLines(ids, linked) if dropped else None
