"""Puts one post right (`Poster`), and the record of the posts on the shared part as the rest of
the bot asks of it.

**Each job looks again as it runs.** What is asked for a post says only which post. What is done
is what the record and the kind say at the time, by the comparer's own rule (`work_for`), so that
a job whose post is no longer wanted, or is already right, does nothing. The channel is read then
too, so that a post stuck on one goes to the channel set since.

**A post is recorded as waiting before anything is sent** (`PostJob.before`), with the facts it is
to show, and as up in the save that marks its job done. A post waiting for a channel or a
permission, and one discarded, are thereby known without a message. A message is recorded as
coming down before it is deleted, so that the bot's own deletion is not taken for somebody else's.
The poster saves nothing of its own: each write is made in a save of the queue's.

**A post in several messages is posted whole or not at all:** where one part is refused, the parts
already up come down before the next try (`long_posts.post_whole`).

**A picture that fails becomes text in the same try,** where it cannot be drawn or Discord refuses
it for its own sake (`FaultSorter.picture_alone`). Where the text fails too, the next try draws
the picture afresh.

**Each message of a post is sent under a tag**, its job, its place in the post and how often that
place has been deleted again, so that a try made in the few minutes Discord knows the tag is the
same message to Discord, which gives back the one it took where its answer was lost. A part the bot
took down again gets a new tag, as Discord refuses that of a message deleted. The job notes that it
is sending before it does: a note still there at the next try means the bot stopped, and past those
minutes the log channel says a second copy may stand.

**What goes out under a tag is what Discord gives back for it.** Where it is not known whether
Discord took a message (its answer lost, or a stop; not a refusal, nor a connection never made),
the job keeps its tag, the channel it was sent to, when it was first sent and the facts sent. A
later try under that tag records those facts, whatever it sent itself, so that comparing puts the
message right.

**A message in doubt is got back only by a try under its tag, to its channel, while Discord still
knows the tag.** A job that ends without having got it back says so, as does its Discard: the
message may stand with no record of it, and the bot cannot find it. So it does where the job sends
nothing, posts to another channel, sends fewer messages, or comes too late. Where the job has
posted to that message's own channel, the line says that the post is up and that a second copy may
stand.

**A post sent whose record fails is sent again.** The job keeps the ids, so that the next try
takes them down first and a Discard names them.

**A post somebody else deletes is recorded as gone** and said so once (`_record_deleted`), in a
save of the bot's own. The bot's own deletions are told apart by the record: what it takes down is
marked as coming down first, and what an edit no longer needs is out of the record once the edit is
saved, which the save of a deletion heard meanwhile waits for. Where one message of a post in
several is deleted, the rest stands until the post is replaced or due to come down.

**An edit changes the messages that are up,** where they are, and notifies nobody. Where the
issue after them was discarded, they are still the post, and keep their own facts that need a new
one. It swaps the
picture, or puts the text in its place where the picture fails and the picture back once it can.
One that finds a message deleted by somebody else records the post as gone and puts nothing back.

**A move posts what the post shows in the new channel,** notifying nobody, and records it as a new
issue, so that the one in the old channel comes down as any post replaced does. Where the old
channel is gone from the server there is nothing to move, and the post is recorded as gone. The
waiting issue of a move names the channel it is bound for, so that one discarded is not asked for
again.

**The notices of a picture that did not go up are kept with the stop** (`_keeping_notices`), and
told by the try that posts, or as the job ends discarded or sending nothing, once either way. So
are those of a picture that went up and could not be recorded (`_to_keep`).

**A post that mentions nobody is sent silently**, and one that has been up before with the same
facts mentions nobody: it is the same news brought back.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import aiohttp
import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    LEAGUE_LANE,
    DrawnKept,
    NoticeBlock,
    StepFailedOnDiscord,
    StepResult,
    Verdict,
    drawn_kept,
    left_standing,
    note_left_standing,
)
from leaguebot.framework.models.fault import FaultKind, LeagueToFix
from leaguebot.framework.models.posts import (
    NOTHING,
    NoPost,
    PostRecord,
    PostState,
    Wanted,
    Work,
)
from leaguebot.framework.services.posting.bulk_delete import delete_several
from leaguebot.framework.services.posting.comparer import (
    edited,
    stands,
    superseded,
    to_move,
    work_for,
)
from leaguebot.framework.services.posting.long_posts import sent_before
from leaguebot.framework.services.posting.post_kinds import PostKind
from leaguebot.framework.services.posting.post_register import PostRegister
from leaguebot.framework.services.posting.standing_post_handler import (
    delete_standing,
    delete_standings,
    edit_standing,
    post_standing,
)
from leaguebot.framework.services.queue.change_types import CheckContext, StepContext
from leaguebot.framework.services.queue.job_kinds import (
    Payload,
    PostJob,
    SaveJob,
    doubted_channels,
)
from leaguebot.framework.stores import post_store, queue_store, step_store
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.framework.utils.fault_sorter import FaultSorter, Where
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    notice_pictures,
    deleted_by_hand_line,
    picture_notices_line,
    earlier_try_line,
    posted_as_text_line,
    second_copy_line,
    unknown_post_line,
)

#: The save that records what somebody else deleted.
DELETED = "post.deleted"

#: The save that has every post compared with what should be up, where no other save asks it.
COMPARE = "post.compare"

#: What the bot needs in a channel to post there.
_NEEDS = ("view_channel", "send_messages")

#: Past this long after a stop, Discord may not know a message again by its tag.
_TAG_KNOWN_FOR = timedelta(minutes=2)

log = logging.getLogger(__name__)


async def held_messages(db_path: str) -> frozenset[int]:
    """The ids of every message of every post on the shared part, in any season and any state: the
    messages the test-mode purge must leave (it asks each part through `held_messages_read`)."""
    async with get_connection(db_path) as db:
        return await post_store.message_ids(db)


async def clear_records(db: aiosqlite.Connection) -> None:
    """Forget, on *db*, every post and every moment reached, for a caller that clears the league's
    records while no job is held. Written on the caller's connection and transaction."""
    await post_store.clear(db)
    await step_store.clear(db)


async def forget_subjects(db: aiosqlite.Connection, subjects: Collection[str]) -> None:
    """Forget, on *db*, every post and every moment reached about *subjects*, and drop the jobs
    on those posts not yet finished, for a caller deleting what they are about, in the delete's
    own save. Only the records go: a message already posted is not taken down."""
    await post_store.forget_subjects(db, subjects)
    await step_store.forget_subjects(db, subjects)
    await queue_store.drop_of_subjects(
        db, [work.value for work in (Work.PUT_UP, Work.MOVE, Work.EDIT, Work.TAKE_DOWN)], subjects)


async def deletion_to_record(
    db: aiosqlite.Connection, channel_id: int, message_ids: Collection[int] | None
) -> dict[str, Any] | None:
    """What the save `DELETED` is asked with where *message_ids* of *channel_id* (None: the
    channel itself) were deleted; None where no post stands in them. It waits for an edit of each
    such post, whose record then no longer names what the edit itself deleted."""
    posts = await post_store.standing_in(db, channel_id, message_ids)
    if not posts:
        return None
    return {
        "channel_id": channel_id,
        "message_ids": None if message_ids is None else sorted(message_ids),
        "waits_for": [
            _named(Work.EDIT)({"kind": each.kind, "subject": each.subject}) for each in posts
        ],
    }


async def _channel(bot: LeagueBot, channel_id: int) -> discord.TextChannel | None:
    """The channel *channel_id*, asked of Discord where the bot does not hold it; None where it
    is gone from the server."""
    found: object = bot.get_channel(channel_id)
    if found is None:
        try:
            found = await bot.fetch_channel(channel_id)
        except discord.NotFound:
            return None
    return as_text_channel(found)


def _on_its_queue(
    run: Callable[[StepContext], Awaitable[StepResult]]
) -> Callable[[StepContext], Awaitable[StepResult]]:
    """*run*, its result naming the queue of its post, so that the save recording it compares that
    queue's posts alone: a post's job writes only what is about its own post."""

    async def _run(ctx: StepContext) -> StepResult:
        return replace(await run(ctx), touches=(_queue(ctx.payload),))

    return _run


def _standing_issue(records: Sequence[PostRecord]) -> PostRecord | None:
    """The last issue of *records*, oldest first, that is not waiting, where it is up."""
    last = next(
        (each for each in reversed(records) if each.state is not PostState.WAITING), None)
    return last if last is not None and last.state is PostState.UP else None


def _nothing_to_send(*, stands: bool) -> StepResult:
    """The end of a job that finds nothing to send. *stands* is True where the post is already up
    as it should be, as a job asked for while another was sending it finds: a reply that follows
    the job then says that it is posted, not that it is no longer needed."""
    return StepResult(result={"dropped": True, **({"stands": True} if stands else {})})


class Poster:
    """Carries out the jobs that put a post right; see the module."""

    def __init__(self, register: PostRegister, sorter: FaultSorter) -> None:
        self._register = register
        self._sorter = sorter

    def jobs(self) -> tuple[PostJob | SaveJob, ...]:
        """The jobs, for the queue to register. Each on a post is asked with a payload naming its
        `kind`, `subject` and `queue`, what the lines call it (`called`), the `place` of its kind
        and when it was due (`due_at`, None: as asked); the save `DELETED` with what
        `deletion_to_record` gives, and `COMPARE` with nothing."""
        return (
            PostJob(
                kind=Work.PUT_UP.value, before=self._mark_waiting,
                run=_on_its_queue(self._put_up),
                record=self._record_put_up, discarded=self._discarded_put_up,
                name=_named(Work.PUT_UP), queue=_queue,
                called=_called, doing=_doing("posting"), place=_place,
                due_at=_due,
            ),
            PostJob(
                kind=Work.MOVE.value, before=self._mark_moving,
                run=_on_its_queue(self._move),
                record=self._record_move, discarded=self._discarded_put_up,
                name=_named(Work.MOVE), queue=_queue,
                called=_called, doing=_doing("moving"), place=_place, due_at=_due,
            ),
            PostJob(
                kind=Work.EDIT.value, run=_on_its_queue(self._edit), record=self._record_edit,
                holds_up=False,
                name=_named(Work.EDIT), queue=_queue,
                called=_called, doing=_doing("editing"), place=_place, due_at=_due,
            ),
            PostJob(
                kind=Work.TAKE_DOWN.value, before=self._mark_coming_down,
                run=_on_its_queue(self._take_down),
                record=self._record_take_down, discarded=self._discarded_take_down,
                holds_up=False, deletes=True, name=_named(Work.TAKE_DOWN), queue=_queue,
                called=_called, doing=_doing("deleting"), place=_place,
                due_at=_due, waits_for=_waits_for,
            ),
            SaveJob(
                kind=COMPARE, check=self._check_save, run=self._compare,
                doing=lambda _payload: "Comparing the posts",
                queue=lambda _payload: LEAGUE_LANE, repeatable=True, name=lambda _payload: COMPARE,
            ),
            SaveJob(
                kind=DELETED, check=self._check_save, run=self._record_deleted,
                doing=lambda _payload: "Recording a deleted post",
                queue=lambda _payload: LEAGUE_LANE, repeatable=True, waits_for=_waits_for,
                name=lambda payload: (
                    f"{DELETED}:{payload['channel_id']}:{payload['message_ids']}"),
            ),
        )

    async def _check_save(self, _db: aiosqlite.Connection, _ctx: CheckContext) -> Verdict:
        return Verdict.go()

    async def _compare(self, _db: aiosqlite.Connection, _ctx: StepContext) -> StepResult:
        """Write nothing: the queue compares inside every save, and this one names no queue, so
        every queue's posts are compared."""
        return StepResult()

    async def _record_deleted(self, db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """Record as gone each post the deletion took from, keeping the messages of it still
        standing, and say so once for each."""
        gone: list[int] | None = ctx.payload["message_ids"]
        records = await post_store.standing_in(db, ctx.payload["channel_id"], gone)
        lines: list[str] = []
        queues: set[str] = set()
        for record in records:
            left = [] if gone is None else [each for each in record.message_ids if each not in gone]
            await post_store.gone(db, record.id, left=left)
            queues.add(record.queue)
            # Gone already, it has been said.
            if record.state is PostState.UP:
                kind = self._register.every_post()[record.kind]
                read = await kind.read(db, (record.queue,), ctx.now)
                called = kind.called_of(read, record)
                lines.append(deleted_by_hand_line(called, rest_up=bool(left)))
        return StepResult(touches=tuple(sorted(queues)), lines=tuple(lines))

    async def _looked(
        self, db: aiosqlite.Connection, ctx: StepContext
    ) -> tuple[PostKind, list[PostRecord], Wanted | NoPost]:
        """The kind, the record and what should be up of the post a job is for, as they stand."""
        payload = ctx.payload
        kind = self._register.every_post()[payload["kind"]]
        records = await post_store.of_post(db, kind.kind, payload["subject"])
        read = await kind.read(db, (payload["queue"],), ctx.now)
        return kind, records, kind.wanted(read, payload["subject"])

    async def _mark_waiting(self, db: aiosqlite.Connection, ctx: StepContext) -> None:
        """Record as waiting the post about to be put up, with what it is to show."""
        kind, records, answer = await self._looked(db, ctx)
        if not isinstance(answer, Wanted) or Work.PUT_UP not in work_for(records, answer):
            return
        await self._waiting(
            db, ctx, kind, records, _facts(answer), answer.due_at or _due(ctx.payload))

    async def _waiting(
        self, db: aiosqlite.Connection, ctx: StepContext, kind: PostKind,
        records: Sequence[PostRecord], facts: Mapping[str, Any], due_at: datetime | None,
        channel_id: int | None = None,
    ) -> None:
        """Record as waiting the post about to be sent, noting on the job that it is sending, and
        where to."""
        payload = ctx.payload
        bound = channel_id or await kind.channel.read(db, payload["queue"])
        await queue_store.keep_result(db, ctx.change_id, {
            **(ctx.kept or {}), "doubts": _doubts(ctx),
            "sending": ctx.now.isoformat(), "sending_facts": dict(facts), "bound_for": bound,
        })
        waiting = [each for each in records if each.state is PostState.WAITING]
        if waiting:
            await post_store.reword(
                db, waiting[-1].id, queue=payload["queue"], facts=facts, due_at=due_at,
                channel_id=channel_id)
        else:
            await post_store.issue(
                db, kind=kind.kind, subject=payload["subject"], queue=payload["queue"],
                facts=facts, due_at=due_at, state=PostState.WAITING, channel_id=channel_id)

    async def _put_up(self, ctx: StepContext) -> StepResult:
        """Post what should be up, where it still is not."""
        async with get_connection(ctx.db_path) as db:
            kind, records, answer = await self._looked(db, ctx)
            owed = isinstance(answer, Wanted) and Work.PUT_UP in work_for(records, answer)
            channel_id = await kind.channel.read(db, ctx.payload["queue"]) if owed else None
        if not isinstance(answer, Wanted) or not owed:
            await self._remove_kept(ctx, dict(ctx.kept or {}))
            return _saying_it_may_stand(ctx, _nothing_to_send(
                stands=isinstance(answer, Wanted) and _standing_issue(records) is not None))
        notify = () if _shown_before(records, answer) else answer.notify
        return await self._post(ctx, kind, channel_id, _facts(answer), notify, "posted")

    async def _post(
        self, ctx: StepContext, kind: PostKind, channel_id: int | None, facts: dict[str, Any],
        notify: Sequence[int], done: str,
    ) -> StepResult:
        """Send the post of *facts* to *channel_id*, mentioning *notify*; *done* is what a
        failure says could not be done to it."""
        # What the job keeps for its next try. A note that it was sending is left off: a try
        # that fails says so itself.
        kept = _carried(ctx)
        # A try that fails is made again at once when the queue's posts go elsewhere.
        kept["bound_for"] = channel_id
        await self._remove_kept(ctx, kept)
        channel: discord.TextChannel | None = None
        places: list[int] = []
        missed: list[str] = []
        undrawn: list[str] = []
        drawn: list[str] = []
        try:
            channel = await self._may_post(ctx.bot, kind, channel_id)
            sent, lines = await self._send(
                ctx, kind, channel, facts, notify, kept, places, missed, undrawn, drawn)
            if not _in_order(sent):
                await self._clear_misplaced(ctx, channel, sent, places, kept)
                for each in (missed, undrawn, drawn):
                    each.clear()
                sent, lines = await self._send(
                    ctx, kind, channel, facts, notify, kept, places, missed, undrawn, drawn)
        except Exception as error:  # noqa: BLE001 — kept, and sorted by what raised it
            kept["new"] = left_standing(error).get("new", [])
            if channel is not None:
                kept["channel_id"] = channel.id
                # The places before the last one tried were sent, and have been taken down again
                # or are about to be.
                _taken_down(ctx, kept, places[:-1], channel.id)
                if places and not _took_nothing(error):
                    _note_doubt(ctx, kept, places[-1], channel.id, facts)
            raise _keeping_notices(ctx, self._failed(
                error, channel, f"{ctx.payload['called']} could not be {done}", kept,
                notice=_both_failed(missed, undrawn),
            ), drawn)
        shown = _shown(ctx, kept, places, facts, channel.id)
        after = _to_take_down(ctx, kept, sent, places, channel.id)
        lines.extend(
            _stray_lines(ctx.payload["called"], after["doubts"], channel.id, places))
        pictured = _pictured(ctx, drawn, lines)
        return StepResult(
            result={
                **after,
                "posted": sent, "channel_id": channel.id, "facts": shown,
                **pictured.result(),
            },
            lines=pictured.lines,
            linked=pictured.linked,
            drawn=_to_keep(ctx, drawn),
        )

    async def _clear_misplaced(
        self, ctx: StepContext, channel: discord.TextChannel, sent: Sequence[int],
        places: list[int], kept: dict[str, Any],
    ) -> None:
        """Delete every message of *sent*, which stand out of order, and give each of *places* a
        new tag, so that the caller sends them again in order [COR-CHN-031]. Discord gives back by
        its tag a message whose answer was lost, which then stands above those sent since. Raises
        where one cannot be deleted, noting on the failure those left, which is every one where
        what was deleted is not known."""
        try:
            left, failures = await delete_several(
                channel, sent, now=ctx.now, one=delete_standing, together=delete_standings)
        except Exception as error:
            note_left_standing(error, channel.id, sent)
            raise
        finally:
            _taken_down(ctx, kept, places, channel.id)
            places.clear()
        if left:
            note_left_standing(failures[0], channel.id, left)
            raise failures[0]

    async def _send(
        self, ctx: StepContext, kind: PostKind, channel: discord.TextChannel,
        facts: dict[str, Any], notify: Sequence[int], kept: dict[str, Any],
        places: list[int], missed: list[str], undrawn: list[str], drawn: list[str],
    ) -> tuple[list[int], list[str]]:
        """Post *facts* to *channel*, as the picture or else as text, and give the ids of the
        messages and the lines for the log channel. *places* is left holding the places of the
        messages tried in the last form, *missed* why the picture was not posted and *undrawn*
        why it was not drawn, where it was not; *drawn* the notices the picture was drawn with,
        whose line comes first where there are any, as the one a reply links to."""
        called = ctx.payload["called"]
        mentions = (
            discord.AllowedMentions(
                everyone=False, users=False, roles=[discord.Object(role) for role in notify])
            if notify else discord.AllowedMentions.none()
        )

        _tag = self._tags(ctx, kept, places)
        picture, said = await self._drawn(kind, facts, called)
        notices = [line for line in said if isinstance(line, NoticeBlock)]
        if picture is None:
            drawn.extend(notices)
            reasons = [line for line in said if not isinstance(line, NoticeBlock)]
            missed.extend(reasons)
            undrawn.extend(reasons)
        else:
            drawn.extend(notices)
            try:
                sent = await post_standing(
                    channel, kind.caption(facts), file=picture, mentions=mentions,
                    silent=not notify, nonce=_tag)
            except discord.HTTPException as error:
                refused = self._sorter.picture_alone(error, Where(channel, _NEEDS))
                if refused is None:
                    raise
                missed.append(refused)
                places.clear()
            else:
                return sent, [picture_notices_line(ctx.named, ctx.what, said)] if said else []
            finally:
                kind.discard(picture)
        sent = await post_standing(
            channel, kind.text(facts), mentions=mentions, silent=not notify, nonce=_tag)
        return sent, _as_text_lines(ctx, drawn, missed)

    def _tags(
        self, ctx: StepContext, kept: Mapping[str, Any], places: list[int], first: int = 0
    ) -> Callable[[int], str]:
        """The tag of each message the job sends, by its place in the post counted from *first*,
        each place tried being left in *places*."""

        def _tag(index: int) -> str:
            place = first + index
            places.append(place)
            return _tag_of(ctx, kept, place)

        return _tag

    async def _drawn(
        self, kind: PostKind, facts: Mapping[str, Any], called: str
    ) -> tuple[discord.File | None, Sequence[str]]:
        """The picture of *facts*, or None with why it was not drawn."""
        try:
            return await kind.picture(facts)
        except Exception:  # noqa: BLE001 — a picture that cannot be drawn becomes text
            log.exception("could not draw the picture of %s", called)
            return None, ("it could not be drawn",)

    async def _may_post(
        self, bot: LeagueBot, kind: PostKind, channel_id: int | None
    ) -> discord.TextChannel:
        """The channel of *channel_id*, where the bot may post in it; else what the league has
        to put right."""
        called, command = kind.channel.called, kind.channel.command
        if channel_id is None:
            raise LeagueToFix(f"no {called} is set", f"set one with `{command}`")
        channel = await _channel(bot, channel_id)
        if channel is None:
            raise LeagueToFix(
                f"the {called} is no longer on the server", f"set another with `{command}`")
        lacking = self._sorter.lacking(Where(channel, _NEEDS))
        if lacking is not None:
            raise LeagueToFix(lacking.words, lacking.fix)
        return channel

    def _failed(
        self, error: BaseException, channel: discord.TextChannel | None, words: str,
        kept: dict[str, Any],
        record: Callable[[aiosqlite.Connection], Awaitable[None]] | None = None,
        notice: str | None = None,
    ) -> StepFailedOnDiscord:
        """*error*, met in *channel*, as the failure of its job, keeping *kept* and leaving
        *record* to be written. A refusal the league can lift is worded here, where the channel
        is known."""
        fault = self._sorter.sort(error, None if channel is None else Where(channel, _NEEDS))
        failure = StepFailedOnDiscord(words, result=kept, record=record, notice=notice)
        failure.__cause__ = (
            LeagueToFix(fault.words, fault.fix)
            if fault.kind is FaultKind.LEAGUE_TO_FIX else error
        )
        return failure

    async def _remove_kept(self, ctx: StepContext, kept: dict[str, Any]) -> None:
        """Delete what the last try sent and could not take down (*kept*), before this one
        posts."""
        ids, channel_id = kept.get("new"), kept.get("channel_id")
        if not ids or channel_id is None:
            return
        channel = await _channel(ctx.bot, channel_id)
        if channel is None:
            return
        left, failures = await delete_several(
            channel, [int(each) for each in ids], now=ctx.now, one=delete_standing,
            together=delete_standings)
        if left:
            raise self._failed(
                failures[0], channel,
                f"what the earlier try sent of {ctx.payload['called']} could not be removed",
                {**kept, "new": left},
            )

    async def _record_put_up(
        self, db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        payload = ctx.payload
        waiting = [
            each for each in await post_store.of_post(db, payload["kind"], payload["subject"])
            if each.state is PostState.WAITING
        ]
        made = result.result
        if "posted" not in made:
            for each in waiting:
                await post_store.forget(db, each.id)
            return
        # Recorded even where the waiting issue has gone meanwhile, so that it can be taken down.
        post_id = waiting[-1].id if waiting else await post_store.issue(
            db, kind=payload["kind"], subject=payload["subject"], queue=payload["queue"],
            facts=made["facts"], due_at=_due(payload), state=PostState.WAITING)
        await post_store.put_up(
            db, post_id, channel_id=made["channel_id"], message_ids=made["posted"],
            facts=made["facts"],
            at=datetime.fromisoformat(made["first_up_at"]) if "first_up_at" in made else ctx.now)

    async def _discarded_put_up(
        self, db: aiosqlite.Connection, payload: Payload, _now: datetime
    ) -> None:
        for each in await post_store.of_post(db, payload["kind"], payload["subject"]):
            if each.state is PostState.WAITING:
                await post_store.mark(db, each.id, PostState.DISCARDED)

    async def _moving(
        self, db: aiosqlite.Connection, ctx: StepContext
    ) -> tuple[PostKind, list[PostRecord], PostRecord | None, int | None]:
        """The kind and record of the post a move is for, the issue to move, None where none is
        to, and the channel it is to go to."""
        kind, records, answer = await self._looked(db, ctx)
        channel_id = await kind.channel.read(db, ctx.payload["queue"])
        moves = Work.MOVE in work_for(records, answer, channel_id)
        return kind, records, to_move(records, channel_id) if moves else None, channel_id

    async def _mark_moving(self, db: aiosqlite.Connection, ctx: StepContext) -> None:
        kind, records, moved, channel_id = await self._moving(db, ctx)
        if moved is not None:
            await self._waiting(db, ctx, kind, records, moved.facts, moved.due_at, channel_id)

    async def _move(self, ctx: StepContext) -> StepResult:
        """Post in the new channel what stands in the old one. The old channel is asked for the
        messages first, as somebody may have deleted them while the bot was not there to hear of
        it: a post gone whole is recorded so and not posted, and one gone in part is recorded so,
        what is left of it then moving. Where the bot may not read the old channel, the post
        moves as recorded."""
        async with get_connection(ctx.db_path) as db:
            kind, records, moved, channel_id = await self._moving(db, ctx)
        if moved is None:
            await self._remove_kept(ctx, dict(ctx.kept or {}))
            up = _standing_issue(records)
            return _saying_it_may_stand(ctx, _nothing_to_send(
                stands=up is not None and up.channel_id == channel_id))
        standing: list[int] | None = None
        try:
            old = (
                None if moved.channel_id is None
                else await _channel(ctx.bot, moved.channel_id)
            )
            # One gone in part already is read as what is left of it is copied.
            if old is not None and moved.state is PostState.UP:
                try:
                    standing = await _still_there(old, moved.message_ids)
                except discord.Forbidden:
                    standing = None
        except Exception as error:  # noqa: BLE001 — sorted by what raised it
            # Nothing was sent, so the note that this try was sending is not kept.
            raise self._failed(
                error, None, f"{ctx.payload['called']} could not be moved",
                {**_carried(ctx), "bound_for": channel_id})
        if old is None:
            gone = (
                _found_gone(ctx.payload["called"], moved.id, [])
                # One gone in part already has been said.
                if moved.state is PostState.UP
                else StepResult(result={"gone": moved.id, "standing": []})
            )
            return _saying_it_may_stand(ctx, gone)
        if standing is not None and len(standing) < len(moved.message_ids):
            # What an earlier try sent and could not take down is removed, as nothing is sent now.
            await self._remove_kept(ctx, dict(ctx.kept or {}))
            return _saying_it_may_stand(
                ctx, _found_gone(ctx.payload["called"], moved.id, standing))
        if moved.state is PostState.GONE:
            sent = await self._post_what_is_left(ctx, kind, old, channel_id, moved)
            if "gone" in sent.result:
                return _saying_it_may_stand(ctx, sent)
        else:
            sent = await self._post(ctx, kind, channel_id, dict(moved.facts), (), "moved")
        return replace(sent, result={
            **sent.result, "moved": moved.id,
            "first_up_at": (moved.first_up_at or ctx.now).isoformat(),
        })

    async def _post_what_is_left(
        self, ctx: StepContext, kind: PostKind, old: discord.TextChannel, channel_id: int | None,
        moved: PostRecord,
    ) -> StepResult:
        """Post in *channel_id* a copy of each message still standing in *old* of a post somebody
        deleted a part of, in their order and notifying nobody: the deleted part is not brought
        back, so the post is not made again from its facts. Where one fails, those already sent
        are taken down, as for any post."""
        called = ctx.payload["called"]
        kept = _carried(ctx)
        kept["bound_for"] = channel_id
        await self._remove_kept(ctx, kept)
        channel: discord.TextChannel | None = None
        places: list[int] = []
        sent: list[int] = []

        async def _copy(to: discord.TextChannel, originals: Sequence[discord.Message]) -> None:
            for index, original in enumerate(originals):
                files = [await each.to_file() for each in original.attachments]
                sent.extend(await post_standing(
                    to, original.content or None, file=files[0] if files else None,
                    mentions=discord.AllowedMentions.none(), silent=True,
                    nonce=self._tags(ctx, kept, places, first=index)))

        try:
            originals = []
            for message_id in moved.message_ids:
                try:
                    originals.append(await old.fetch_message(message_id))
                except discord.NotFound:
                    continue
            if not originals:
                return StepResult(result={"gone": moved.id, "standing": []})
            channel = await self._may_post(ctx.bot, kind, channel_id)
            await _copy(channel, originals)
            if not _in_order(sent):
                await self._clear_misplaced(ctx, channel, sent, places, kept)
                sent.clear()
                await _copy(channel, originals)
        except Exception as error:  # noqa: BLE001 — kept, and sorted by what raised it
            kept["new"] = []
            if channel is not None:
                kept["channel_id"] = channel.id
                # Those sent are about to be deleted.
                _taken_down(ctx, kept, places[:len(sent)], channel.id)
                if len(places) > len(sent) and not _took_nothing(error):
                    _note_doubt(ctx, kept, places[len(sent)], channel.id, dict(moved.facts))
                if sent:
                    try:
                        kept["new"], _failures = await delete_several(
                            channel, sent, now=ctx.now, one=delete_standing,
                            together=delete_standings)
                    except (aiohttp.ClientError, OSError):  # a timeout is an OSError
                        log.exception("could not take down what a move of %s sent", called)
                        kept["new"] = list(sent)
            raise self._failed(error, channel, f"{called} could not be moved", kept)
        after = _to_take_down(ctx, kept, sent, places, channel.id)
        # Nothing is drawn for a copy: these are the notices an earlier try kept.
        pictured = _pictured(ctx, (), _stray_lines(called, after["doubts"], channel.id, places))
        return StepResult(
            result={**after, "posted": sent,
                    "channel_id": channel.id, "facts": dict(moved.facts), "in_part": True,
                    **pictured.result()},
            lines=pictured.lines,
            linked=pictured.linked,
            drawn=_to_keep(ctx, ()),
        )

    async def _record_move(
        self, db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        """Record the post moved as up in the new channel. What did not go up after the issue it
        replaces stays the newest, so that a post discarded is not brought back by the move."""
        made = result.result
        if "gone" in made:
            await post_store.gone(db, made["gone"], left=made["standing"])
        await self._record_put_up(db, ctx, result)
        if "moved" not in made:
            return
        records = await post_store.of_post(db, ctx.payload["kind"], ctx.payload["subject"])
        for each in records:
            if each.id > made["moved"] and each.state in (PostState.DISCARDED, PostState.GONE):
                await post_store.put_last(db, each.id)
        if made.get("in_part"):
            # Moved, it is still a post somebody deleted a part of.
            for each in records:
                if each.id > made["moved"] and list(each.message_ids) == made["posted"]:
                    await post_store.gone(db, each.id, left=made["posted"])

    async def _edit(self, ctx: StepContext) -> StepResult:
        """Change the messages that are up to show what they should."""
        async with get_connection(ctx.db_path) as db:
            kind, records, answer = await self._looked(db, ctx)
        if not isinstance(answer, Wanted) or Work.EDIT not in work_for(records, answer):
            await self._remove_kept(ctx, dict(ctx.kept or {}))
            return _saying_it_may_stand(ctx, StepResult(result={"dropped": True}))
        up = edited(records)
        assert up is not None  # or no edit is owed
        called = ctx.payload["called"]
        # An earlier issue, edited after a later one was discarded, keeps the facts of its own
        # that need a new post.
        latest = [each for each in records if each.state is not PostState.WAITING][-1]
        facts = _facts(answer) if up is latest else {**up.facts, **answer.edit}
        kept = _carried(ctx)
        await self._remove_kept(ctx, kept)
        kept.pop("new", None)
        channel: discord.TextChannel | None = None
        places: list[int] = []
        missed: list[str] = []
        drawn: list[str] = []
        try:
            channel = None if up.channel_id is None else await _channel(ctx.bot, up.channel_id)
            if channel is None:
                return _saying_it_may_stand(ctx, _found_gone(called, up.id, []))
            try:
                ids, surplus, lines = await self._change(
                    ctx, kind, channel, up.message_ids, facts, kept, places, missed, drawn)
            except discord.NotFound as error:
                # With a message it added still standing, it is not done: the next try removes it.
                if left_standing(error):
                    raise
                return _saying_it_may_stand(ctx, _found_gone(
                    called, up.id, await _still_there(channel, up.message_ids)), drawn)
            left, failures = await delete_several(
                channel, surplus, now=ctx.now, one=delete_standing, together=delete_standings)
        except Exception as error:  # noqa: BLE001 — kept, and sorted by what raised it
            # What the edit sent beyond the messages that stood has been taken down again: all
            # it tried, save one whose own send failed.
            answered = sent_before(error)
            kept["new"] = left_standing(error).get("new", [])
            if channel is not None:
                kept["channel_id"] = channel.id
                _taken_down(
                    ctx, kept, places if answered is None else places[:answered], channel.id)
                if answered is not None and answered < len(places) and not _took_nothing(error):
                    _note_doubt(ctx, kept, places[answered], channel.id, facts)
            raise _keeping_notices(ctx, self._failed(
                error, channel, f"{called} could not be edited", kept,
                notice=(
                    "its picture and its text both failed, and the next try may be a picture again"
                    if missed else None
                ),
            ), drawn)
        shown = _shown(ctx, kept, places, facts, channel.id)
        _answered(ctx, kept, places, channel.id)
        if left:
            standing = [*ids, *left]
            raise _keeping_notices(ctx, self._failed(
                failures[0], channel, f"a message of {called} could not be deleted", kept,
                lambda db: post_store.shows(db, up.id, facts=up.facts, message_ids=standing),
            ), drawn)
        pictured = _pictured(
            ctx, drawn, [*lines, *_stray_lines(called, kept["doubts"], channel.id, places)])
        return StepResult(
            result={
                "edited": up.id, "message_ids": ids, "facts": shown,
                "doubts": kept["doubts"], "tags": kept["tags"],
                **pictured.result(),
            },
            lines=pictured.lines,
            linked=pictured.linked,
            drawn=_to_keep(ctx, drawn),
        )

    async def _change(
        self, ctx: StepContext, kind: PostKind, channel: discord.TextChannel,
        message_ids: Sequence[int], facts: dict[str, Any], kept: dict[str, Any],
        places: list[int], missed: list[str], drawn: list[str],
    ) -> tuple[list[int], Sequence[int], list[str]]:
        """Edit the post in *message_ids* to show *facts*, as the picture or else as text, and
        give the ids it now stands in, those it no longer needs and the lines for the log
        channel."""
        called = ctx.payload["called"]
        nobody = discord.AllowedMentions.none()
        tag = self._tags(ctx, kept, places, first=len(message_ids))
        picture, said = await self._drawn(kind, facts, called)
        drawn.extend(line for line in said if isinstance(line, NoticeBlock))
        if picture is None:
            missed.extend(line for line in said if not isinstance(line, NoticeBlock))
        else:
            try:
                ids, _ = await edit_standing(
                    channel, message_ids[:1], kind.caption(facts), mentions=nobody,
                    attachments=[picture], silent=True, nonce=tag)
            except discord.HTTPException as error:
                refused = self._sorter.picture_alone(error, Where(channel, _NEEDS))
                if refused is None:
                    raise
                missed.append(refused)
                places.clear()
            else:
                lines = [picture_notices_line(ctx.named, ctx.what, said)] if said else []
                return ids, message_ids[1:], lines
            finally:
                kind.discard(picture)
        async def _as_text() -> tuple[list[int], list[int]]:
            return await edit_standing(
                channel, message_ids, kind.text(facts), mentions=nobody, attachments=[],
                silent=True, nonce=tag)

        ids, surplus = await _as_text()
        # The last message that stood, and those added after it.
        if not _in_order(ids[len(message_ids) - 1:]):
            await self._clear_misplaced(ctx, channel, ids[len(message_ids):], places, kept)
            ids, surplus = await _as_text()
        return ids, surplus, _as_text_lines(ctx, drawn, missed)

    async def _record_edit(
        self, db: aiosqlite.Connection, _ctx: StepContext, result: StepResult
    ) -> None:
        made = result.result
        if "edited" in made:
            await post_store.shows(
                db, made["edited"], facts=made["facts"], message_ids=made["message_ids"])
        elif "gone" in made:
            await post_store.gone(db, made["gone"], left=made["standing"])

    async def _mark_coming_down(self, db: aiosqlite.Connection, ctx: StepContext) -> None:
        """Record as coming down every issue whose messages are to stand no longer: all of them
        where nothing should be up, and else those before the one that is."""
        _kind, records, answer = await self._looked(db, ctx)
        if Work.TAKE_DOWN not in work_for(records, answer):
            return
        issued = [each for each in records if each.state is not PostState.WAITING]
        for each in issued if answer is NOTHING else superseded(issued):
            if stands(each):
                await post_store.mark(db, each.id, PostState.COMING_DOWN)

    async def _take_down(self, ctx: StepContext) -> StepResult:
        """Delete what is recorded as coming down."""
        payload = ctx.payload
        async with get_connection(ctx.db_path) as db:
            records = await post_store.of_post(db, payload["kind"], payload["subject"])
        targets = [
            each for each in records
            if each.state is PostState.COMING_DOWN and each.message_ids
        ]
        if not targets:
            return StepResult(result={"dropped": True})
        #: The messages still standing of each issue, by its id.
        standing: dict[int, list[int]] = {}
        links: list[str] = []
        refused: tuple[discord.HTTPException, discord.TextChannel] | None = None
        for each in targets:
            left: list[int] = []
            channel = None if each.channel_id is None else await _channel(ctx.bot, each.channel_id)
            if channel is not None:
                left, failures = await delete_several(
                    channel, each.message_ids, now=ctx.now, one=delete_standing,
                    together=delete_standings)
                if left:
                    links.extend(channel.get_partial_message(one).jump_url for one in left)
                    refused = refused or (failures[0], channel)
            standing[each.id] = left
        if refused is not None:
            error, channel = refused
            raise self._failed(
                error, channel, f"{payload['called']} could not be deleted",
                {"standing_links": links}, lambda db: _mark_deleted(db, standing),
            )
        return StepResult(result={"deleted": list(standing)})

    async def _record_take_down(
        self, db: aiosqlite.Connection, _ctx: StepContext, result: StepResult
    ) -> None:
        await _mark_deleted(db, {post_id: [] for post_id in result.result.get("deleted", ())})

    async def _discarded_take_down(
        self, db: aiosqlite.Connection, payload: Payload, _now: datetime
    ) -> None:
        """Leave standing what the bot was to delete. Where that is the post's last issue, a
        closed one with no message follows it, so that the post can go up again."""
        records = [
            each for each in await post_store.of_post(db, payload["kind"], payload["subject"])
            if each.state is not PostState.WAITING
        ]
        for each in records:
            if each.state is PostState.COMING_DOWN:
                await post_store.mark(db, each.id, PostState.LEFT)
        if records and records[-1].state is PostState.COMING_DOWN:
            last = records[-1]
            await post_store.issue(
                db, kind=last.kind, subject=last.subject, queue=last.queue, facts=last.facts,
                due_at=last.due_at, state=PostState.CLOSED)


def _both_failed(missed: Sequence[str], undrawn: Sequence[str]) -> str | None:
    """What the notice of a stuck post adds where its text failed as well as its picture."""
    if not missed:
        return None
    first = (
        "its picture could not be drawn and its text failed" if undrawn
        else "its picture and its text both failed"
    )
    return f"{first}, and the next try may be a picture again"


def _as_text_lines(
    ctx: StepContext, drawn: Sequence[str], missed: Sequence[str]
) -> list[str]:
    """The lines of the post of *ctx* that went up as text: the notices its picture was drawn
    with, where it was drawn with any, then why the picture was not posted, where it was not."""
    lines = [picture_notices_line(ctx.named, ctx.what, drawn)] if drawn else []
    if missed:
        lines.append(posted_as_text_line(ctx.payload["called"], missed))
    return lines


async def held(db: aiosqlite.Connection, kind: str) -> frozenset[str]:
    """The subjects of *kind* whose post is up, or was given up (discarded, deleted by somebody
    else or left), and has not been taken down since, read on *db*: for a kind that keeps such a
    post though its moment has moved later."""
    last: dict[str, PostState] = {}
    for record in await post_store.of_kind(db, kind):
        if record.state is not PostState.WAITING:
            last[record.subject] = record.state
    return frozenset(
        subject for subject, state in last.items()
        if state not in (PostState.CLOSED, PostState.COMING_DOWN))


async def issued(db: aiosqlite.Connection, kind: str) -> Mapping[str, Sequence[PostRecord]]:
    """Every issue of every post of *kind*, by subject, each oldest first, read on *db*: for a kind
    whose post answers to what has been up of another."""
    found: dict[str, list[PostRecord]] = {}
    for record in await post_store.of_kind(db, kind):
        found.setdefault(record.subject, []).append(record)
    return found


async def bring_back(db: aiosqlite.Connection, subjects: Collection[str]) -> None:
    """Let each discarded post of *subjects* come back, in the save of *db*. The issue discarded is
    closed, and stays as what has been shown, so that it comes back mentioning nobody. Where an
    earlier issue up shows the same, it was a move that was discarded, and it is forgotten so that
    the one standing moves."""
    for subject in subjects:
        for records in (await post_store.of_subject(db, subject)).values():
            issued = [each for each in records if each.state is not PostState.WAITING]
            if not issued or issued[-1].state is not PostState.DISCARDED:
                continue
            last = issued[-1]
            if any(each.state is PostState.UP and each.facts == last.facts for each in issued):
                await post_store.forget(db, last.id)
            else:
                await post_store.mark(db, last.id, PostState.CLOSED)


async def _still_there(channel: discord.TextChannel, message_ids: Sequence[int]) -> list[int]:
    """Those of *message_ids* Discord still holds."""
    found: list[int] = []
    for message_id in message_ids:
        try:
            await channel.fetch_message(message_id)
        except discord.NotFound:
            continue
        found.append(message_id)
    return found


def _found_gone(called: str, post_id: int, standing: list[int]) -> StepResult:
    """The end of an edit or a move that found a message of the issue *post_id* deleted, those in
    *standing* still there."""
    return StepResult(
        result={"gone": post_id, "standing": standing},
        lines=(deleted_by_hand_line(called, rest_up=bool(standing)),))


def _saying_it_may_stand(
    ctx: StepContext, result: StepResult, drawn: Sequence[str] = ()
) -> StepResult:
    """*result*, the end of a job that sends nothing, with a line for the log channel for each
    channel a message of an earlier try may stand in with no record of it (`doubted_channels`),
    and with the notices of a picture drawn for it: *drawn*, this try's, or those an earlier try
    kept (`_pictured`)."""
    called = ctx.payload["called"]
    own = (picture_notices_line(ctx.named, ctx.what, drawn),) if drawn else ()
    unknown = tuple(
        unknown_post_line(called, f"<#{channel_id}>")
        for channel_id in doubted_channels(ctx.kept or {}))
    pictured = _pictured(ctx, drawn, (*own, *result.lines, *unknown))
    return replace(
        result, result={**result.result, **pictured.result()}, lines=pictured.lines,
        linked=pictured.linked, drawn=_to_keep(ctx, drawn))


def _pictured(ctx: StepContext, drawn: Sequence[str], lines: Sequence[str]) -> PictureLines:
    """The *lines* of a try, with the pictures its reply is to list: those of its own drawing,
    *drawn*, whose line is the first of *lines*; and where it drew none with notices, those an
    earlier try kept (`_keeping_notices`), their line added. So the notices of a picture that
    never went up are told, and no picture is listed twice [IMG-PST-021, IMG-PST-027]."""
    if drawn:
        return PictureLines(
            tuple(lines), notice_pictures(drawn, default=ctx.payload["called"]), 0)
    earlier = drawn_kept(ctx.kept)
    if not earlier.pictures:
        return PictureLines(tuple(lines))
    return PictureLines(
        (*lines, *earlier.lines), earlier.pictures, len(lines) + (earlier.linked or 0))


def _keeping_notices(
    ctx: StepContext, failure: StepFailedOnDiscord, drawn: Sequence[str]
) -> StepFailedOnDiscord:
    """*failure*, keeping the notices of the picture this try drew, *drawn*, for the try that
    posts it, or for the Discard or the drop that ends the job to write [IMG-PST-021]. A try that
    drew none with notices leaves what an earlier one kept."""
    if not drawn:
        return failure
    return _notices_of(ctx, drawn).carried_by(failure)


def _notices_of(ctx: StepContext, drawn: Sequence[str]) -> PictureLines:
    """The line of the notices this try's picture was drawn with, *drawn*, alone, with the pictures
    a reply is to list."""
    return PictureLines(
        (picture_notices_line(ctx.named, ctx.what, drawn),),
        notice_pictures(drawn, default=ctx.payload["called"]), 0)


def _to_keep(ctx: StepContext, drawn: Sequence[str]) -> DrawnKept:
    """What the queue keeps on a job that ends where the save recording it fails
    (`StepResult.drawn`): the notices of this try's picture, *drawn*, and where it drew none with
    notices those an earlier try kept [IMG-PST-021]."""
    return _notices_of(ctx, drawn).drawn() if drawn else drawn_kept(ctx.kept)


def _stopped_long_ago(ctx: StepContext) -> bool:
    """Whether the bot stopped while the last try was sending, too long ago for Discord to know
    the message again."""
    noted = (ctx.kept or {}).get("sending")
    return noted is not None and ctx.now - datetime.fromisoformat(noted) > _TAG_KNOWN_FOR


def _carried(ctx: StepContext) -> dict[str, Any]:
    """What the job's last try kept, as a try that sends carries it on. The note that it was
    sending is left off, and is kept as a doubt: a try that fails says so itself."""
    kept = {
        name: value for name, value in (ctx.kept or {}).items()
        if name not in ("sending", "sending_facts")
    }
    kept["doubts"] = _doubts(ctx)
    kept["tags"] = dict(kept.get("tags") or {})
    return kept


def _tag_of(ctx: StepContext, kept: Mapping[str, Any], place: int) -> str:
    """The tag of the message at *place* in the post, as *kept* stands."""
    return f"{ctx.change_id}-{place}-{(kept.get('tags') or {}).get(str(place), 0)}"


def _doubts(ctx: StepContext) -> list[dict[str, Any]]:
    """Each message of an earlier try that it is not known whether Discord took: its `tag` and
    `place` in the post, the `channel_id` it was sent to, when it was first sent (`at`), the
    `facts` a try under that tag is to record, and whether the bot `stopped` while sending it.

    A note that the bot was sending is a stop, and stands for the post's first message; its facts
    are dropped where Discord has forgotten the tag, as it then takes the next one as new."""
    before = ctx.kept or {}
    kept: dict[str, Any] = {"doubts": list(before.get("doubts") or ()), "tags": before.get("tags")}
    if "sending" in before and before.get("bound_for") is not None:
        facts = None if _stopped_long_ago(ctx) else before.get("sending_facts")
        _note_doubt(
            ctx, kept, 0, before["bound_for"], facts,
            at=datetime.fromisoformat(before["sending"]), stopped=True)
    return list(kept["doubts"])


def _note_doubt(
    ctx: StepContext, kept: dict[str, Any], place: int, channel_id: int,
    facts: Mapping[str, Any] | None, *, at: datetime | None = None, stopped: bool = False,
) -> None:
    """Note in *kept* that it is not known whether Discord took the message at *place*, sent to
    *channel_id*. One already noted under its tag there keeps its time and its facts."""
    tag = _tag_of(ctx, kept, place)
    if any(each["tag"] == tag and each["channel_id"] == channel_id for each in kept["doubts"]):
        return
    kept["doubts"].append({
        "tag": tag, "place": place, "channel_id": channel_id, "at": (at or ctx.now).isoformat(),
        "facts": None if facts is None else dict(facts), "stopped": stopped,
    })


def _answered(
    ctx: StepContext, kept: dict[str, Any], places: Sequence[int], channel_id: int
) -> None:
    """Drop the doubts settled by the ids given for the messages sent at *places* to *channel_id*:
    those under the same tag there which Discord still knew, as it then gave back what it had
    taken."""
    tags = {_tag_of(ctx, kept, place) for place in places}
    kept["doubts"] = [
        each for each in kept["doubts"]
        if not (
            each["tag"] in tags and each["channel_id"] == channel_id
            and ctx.now - datetime.fromisoformat(each["at"]) <= _TAG_KNOWN_FOR
        )
    ]


def _shown(
    ctx: StepContext, kept: Mapping[str, Any], places: Sequence[int], facts: dict[str, Any],
    channel_id: int,
) -> dict[str, Any]:
    """The facts to record of messages sent at *places* to *channel_id*: those first sent there
    under a tag in doubt, which Discord may have given back, and else *facts*."""
    return next((
        each["facts"] for place in places for each in kept["doubts"]
        if each["tag"] == _tag_of(ctx, kept, place) and each["channel_id"] == channel_id
        and each["facts"] is not None
    ), facts)


def _stray_lines(
    called: str, doubts: Sequence[Mapping[str, Any]], channel_id: int, places: Sequence[int]
) -> list[str]:
    """The log channel's lines for the *doubts* a job leaves unsettled once it has sent the
    messages at *places* to *channel_id*: for one sent to that channel, that a second copy may
    stand beside the post, saying so where the bot stopped while sending it, and else that a
    message may stand in the channel it was sent to."""

    def _line(doubt: Mapping[str, Any]) -> str:
        channel = f"<#{doubt['channel_id']}>"
        if doubt["channel_id"] != channel_id:
            return unknown_post_line(called, channel)
        if doubt["stopped"] and doubt["place"] in places:
            return second_copy_line(called, channel)
        return earlier_try_line(called, channel)

    return list(dict.fromkeys(_line(each) for each in doubts))


def _taken_down(
    ctx: StepContext, kept: dict[str, Any], places: Sequence[int], channel_id: int
) -> None:
    """Give a new tag to each of *places*, whose message was sent to *channel_id* and is deleted:
    Discord refuses that of a message deleted."""
    _answered(ctx, kept, places, channel_id)
    for place in places:
        kept["tags"][str(place)] = kept["tags"].get(str(place), 0) + 1


def _to_take_down(
    ctx: StepContext, kept: Mapping[str, Any], sent: Sequence[int], places: Sequence[int],
    channel_id: int,
) -> dict[str, Any]:
    """What a try after a record that failed needs of one that sent *sent* at *places* to
    *channel_id*: the ids to delete first, new tags for what it sends in their place, and the
    doubts still unsettled."""
    after: dict[str, Any] = {"tags": dict(kept["tags"]), "doubts": list(kept["doubts"])}
    _taken_down(ctx, after, places, channel_id)
    return {"new": list(sent), **after}


def _in_order(message_ids: Sequence[int]) -> bool:
    """Whether the messages of *message_ids* stand in the channel in that order: an id is the
    greater the later its message was posted."""
    return list(message_ids) == sorted(message_ids)


def _took_nothing(error: BaseException) -> bool:
    """Whether Discord is known to have taken no message: it answered with a refusal, or no
    connection to it was made, so that nothing was sent.

    discord.py retries a server error by itself within one send. Where Discord took the message but
    answered so, and the next try could not connect, this reads it as never sent, and no line warns
    of a second copy. It takes two faults in one send, and is accepted as rare."""
    if isinstance(error, discord.HTTPException):
        return 400 <= error.status < 500
    return isinstance(error, (aiohttp.ClientConnectorError, aiohttp.ConnectionTimeoutError))


def _facts(wanted: Wanted) -> dict[str, Any]:
    """The facts a post of *wanted* is drawn from."""
    return {**wanted.new, **wanted.edit, **wanted.shown}


async def _mark_deleted(
    db: aiosqlite.Connection, standing: Mapping[int, Sequence[int]]
) -> None:
    """Record each issue of *standing* as closed, or, where messages of it are left, as still
    coming down in those."""
    for post_id, left in standing.items():
        await post_store.mark(
            db, post_id, PostState.COMING_DOWN if left else PostState.CLOSED, message_ids=left)


def _named(work: Work) -> Any:
    return lambda payload: f"{work.value}:{payload['kind']}:{payload['subject']}"


def _called(payload: Payload) -> str:
    return str(payload["called"])


def _doing(verb: str) -> Callable[[Payload], str]:
    return lambda payload: f"{verb} {payload['called']}"


def _queue(payload: Payload) -> str:
    return str(payload["queue"])


def _waits_for(payload: Payload) -> tuple[str, ...]:
    return tuple(str(name) for name in payload.get("waits_for", ()))


def _place(payload: Payload) -> int:
    return int(payload["place"])


def _due(payload: Payload) -> datetime | None:
    due = payload.get("due_at")
    return None if due is None else datetime.fromisoformat(due)


def _shown_before(records: Sequence[PostRecord], wanted: Wanted) -> bool:
    """Whether an issue among *records* has shown, or was to show, what *wanted* shows."""
    new = json.loads(json.dumps(dict(wanted.new)))
    return any(
        each.state is not PostState.WAITING
        and all(each.facts.get(name) == value for name, value in new.items())
        for each in records
    )
