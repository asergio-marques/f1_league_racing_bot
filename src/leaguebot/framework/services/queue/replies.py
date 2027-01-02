"""The member's reply to a change: held, and updated with what became of it (#1206).

`ChangeQueue` says what is to be told; `Replies` holds the interaction and tells it. It is made by
`make_change_queue`, which hands it the queue's clock, the queue's locks and the reading of what a
change took down (`ChangeType.reply_taken_down`). The engineering decisions below are pinned by
tests in `tests/framework/test_change_queue.py`.

**The acknowledgement is updated, never stored.** The member's interaction is held in memory against
the change id, and only while fewer than 14 minutes (a minute short of Discord's token) have passed
since the acknowledgement. An interaction already answered is acknowledged through a follow-up,
and that message is what the outcome updates. After a restart, or later, nothing is updated and the
log channel alone records the outcome: every change type writes its outcome line as a step. It is
held before the worker can choose the change (`expect`), and what would update it waits until the
acknowledgement has gone out, so that a save done while Discord is slow to take it is still told.

**A save's reply speaks of the posts that follow it** (`follow`, worded by `followed_text`): it says
they are being posted, then that they are up, or why one is not. Each post keeps which saves to tell
(`queued_changes.tell`), and the reply is worded afresh from what stands each time, so that one save
told of two posts, and two saves told of one, both read true. A save that ends with a post still to
go up keeps its reply held until that post is over or the fourteen minutes run out. A post is said
to be stuck once its notice is owed, not before, and one behind it to wait from then too, naming the
stuck one's job. Posts are named up to `NAMED` of them and counted past it, so that a save that
touches a whole calendar still reads at a glance. A command with words of its own for its reply, one
of today's chains of steps, keeps them once it is done, with the posts beneath.

**A reply that is not a change's can be lent to one.** A command that words and sends its own
reply after asking (`/test-mode advance`) lends it (`lend_reply`) with the ask, which registers it
against the change under the asking lock (`QueueLocks.asking`), once the save has committed and
before the worker can choose the change, so that no change can finish unnoted, and sends it through
`send_lent`; the change's note (`ChangeType.tell_origin`) is then added to it as to the reply of
the change that asked for a follow-on. The fourteen minutes run from the lending, since Discord
counts from the command and an ask can wait. A note arriving while the reply is being sent is added
once it is. *Rejected:* registering by change id after the ask, by which time the change
may have finished; and making the command's reply the change's own, which would change its words
and its refusals. Pinned by `test_a_reply_lent_to_an_ask_is_noted_once_the_change_is_done`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import LEAGUE_LANE, ChangeState, WorkKind
from leaguebot.framework.models.fault import FaultKind
from leaguebot.framework.services.queue.change_types import ChangeType, TakenDown
from leaguebot.framework.services.queue.queue_locks import QueueLocks
from leaguebot.framework.stores import queue_store
from leaguebot.framework.utils.log_lines import held_behind_text
from leaguebot.utils.messages import chunk_message, fits_one_chunk

log = logging.getLogger(__name__)

#: How long after the acknowledgement it may still be updated: a minute short of the fifteen
#: Discord's token lasts.
UPDATABLE_FOR = timedelta(minutes=14)

#: How many posts a reply names, or gives a line each, before it counts the rest.
NAMED = 3


class PostStands(Enum):
    """How a post that a save's reply speaks of stands."""

    PENDING = auto()
    STUCK = auto()
    WAITING = auto()
    POSTED = auto()
    DISCARDED = auto()
    UNNEEDED = auto()


@dataclass(frozen=True)
class FollowedPost:
    """One post a save's reply speaks of: what it is *called*, how it *stands*, for a stuck one the
    kind of its fault and the words for it, and for one waiting the number of the stuck job ahead of
    it (*behind*)."""

    called: str
    stands: PostStands
    fault_kind: FaultKind | None = None
    fault: str = ""
    behind: int | None = None


def _row_of(names: list[str]) -> str:
    return " and ".join(part for part in (", ".join(names[:-1]), names[-1]) if part)


def _why_not(post: FollowedPost) -> str:
    """The sentence saying why *post*, stuck, waiting, discarded or no longer needed, is not up."""
    if post.stands is PostStands.DISCARDED:
        return f"⚠️ Saved, but {post.called} was discarded, so it was not posted."
    called = post.called[:1].upper() + post.called[1:]
    if post.stands is PostStands.WAITING:
        return (
            f"⚠️ Saved. {called} is waiting behind another post that's stuck. See the notice of "
            f"job #{post.behind} in the log channel."
        )
    if post.stands is PostStands.UNNEEDED:
        return f"✅ Saved. {called} is no longer needed, so it was not posted."
    if post.fault_kind is FaultKind.BOT_FAULT:
        return (
            f"⚠️ Saved, but {post.called} isn't up: the bot hit an internal fault. A league "
            f"manager can press Retry on its notice in the log channel."
        )
    fault = post.fault.rstrip(".")
    if post.fault_kind is FaultKind.TEMPORARY:
        return f"⚠️ Saved, but {post.called} isn't up yet: {fault}. I'll keep trying."
    return f"⚠️ Saved, but {post.called} isn't up: {fault}. It will go up once that's fixed."


def followed_text(posts: list[FollowedPost]) -> str:
    """What a save's reply says of the *posts* that follow it: a line for each that is not up and
    why, and where there is none, that they are being posted or are posted. Past `NAMED` of them,
    the further lines and the names give way to a count."""
    not_up = [post for post in posts if post.stands not in (PostStands.PENDING, PostStands.POSTED)]
    if not_up:
        lines = [_why_not(post) for post in not_up[:NAMED]]
        if len(not_up) > NAMED:
            lines.append(f"and {len(not_up) - NAMED} more, in the log channel")
        return "\n".join(lines)
    pending = [post.called for post in posts if post.stands is PostStands.PENDING]
    if pending:
        names = f"{len(posts)} posts" if len(posts) > NAMED else _row_of(pending)
        return f"Saved. Posting {names}…"
    if len(posts) > NAMED:
        return f"✅ Saved, and all {len(posts)} posts are up."
    posted = [post.called for post in posts]
    are = "is" if len(posted) == 1 else "are"
    return f"✅ Saved, and {_row_of(posted)} {are} posted."


@dataclass
class Held:
    """A member's interaction held to update, with the follow-up message that acknowledged it
    where the interaction was already answered (a deferred command, a form), None where the
    acknowledgement was its response.

    *told* is what the reply last said, and *notes* what follow-ons have added to it
    (`ChangeType.tell_origin`), which each later update of the change's own carries again; a note
    sent on its own is not among them. A follow-on's own entry is *borrowed* from the change that
    asked for it, or from the one that change was lent it by: the same reply, to add a note to and
    never to update, as of *acknowledged*. A reply *kept* is one the change that was acknowledged
    with it has finished with, held for the later change of kind and key *keep_for*
    (`Replies.keep`); the change that takes it over is updated through it as of
    *acknowledged*.

    *log_links* keeps, against the id of each job of the change, the link to the log message
    holding the line the job named (`StepResult.linked`), for the outcome to read as
    `StepView.log_link`. Memory alone, like the reply it feeds: a restart loses both, and no table
    carries it. It is keyed by job and stays with a reply kept for a later change.

    *gone* is set once the change has taken down the channel the reply stood in, for a follow-on's
    note to leave it alone too: the follow-on's own steps say nothing of that channel.

    *own* is the words of a command made of steps, once it is done (`keep_own_words`), which the
    lines about its posts stand beneath; None until then, and for a save, whose lines are all its
    reply says.

    *beneath* is the message of its own that the lines about its posts stand in where they and its
    own words do not fit one, and *said_beneath* what it reads (`follow`); None until then. *telling*
    is held while the reply is told how its posts stand, from the reading of them on
    (`Replies.telling`).

    *following* is set while a post the reply speaks of is still to go up, which holds it past its
    change (`follow`).

    *sending* is set for a reply held before its acknowledgement went out (`Replies.expect`), and
    is set off once that has been sent or has failed: until then an update waits."""

    interaction: discord.Interaction
    message: discord.WebhookMessage | None
    told: str | None = None
    notes: list[str] = field(default_factory=list)
    borrowed: "Held | None" = None
    acknowledged: datetime | None = None
    keep_for: tuple[str, str] | None = None
    kept: bool = False
    log_links: dict[int, str] = field(default_factory=dict)
    gone: bool = False
    own: str | None = None
    beneath: discord.WebhookMessage | None = None
    said_beneath: str | None = None
    telling: asyncio.Lock = field(default_factory=asyncio.Lock)
    following: bool = False
    sending: asyncio.Event | None = None


@dataclass(frozen=True)
class LentReply:
    """A command's own reply, not a change's, lent to a change the command asks
    (`ChangeQueue.lend_reply`, `ChangeQueue.ask`'s *lent*) and sent through the queue
    (`ChangeQueue.send_lent`), so that the change can add its note to it."""

    held: Held


class Replies:
    """The replies held to update, by change id; see the module."""

    def __init__(
        self,
        db_path: str,
        *,
        now: Callable[[], datetime],
        locks: QueueLocks,
        taken_down: Callable[[aiosqlite.Row], Awaitable[TakenDown | None]],
    ) -> None:
        self._db_path = db_path
        self._now = now
        self._locks = locks
        # What a change has taken down, read of its steps as they stand: the queue's, which knows
        # the change's type. It answers None where nothing was, and never raises.
        self._taken_down = taken_down
        self._held: dict[int, Held] = {}

    def forget(self) -> None:
        """Drop every interaction held to update, and let what waits on one go without it."""
        for held in self._held.values():
            if held.sending is not None and not held.sending.is_set():
                held.gone = True
                held.sending.set()
        self._held.clear()

    def release(self, change_id: int) -> None:
        """Let go of the interaction of change *change_id*, unless it is kept for a later change
        (`keep`) or for a post still to go up (`follow`)."""
        held = self._held.get(change_id)
        if held is not None and held.following:
            self._drop_lapsed_kept()
        elif held is not None and held.keep_for is not None:
            held.kept = True
            self._drop_lapsed_kept()
        else:
            self._held.pop(change_id, None)

    def log_link(self, change_id: int, job_id: int) -> str | None:
        """The link kept against job *job_id* of change *change_id* (`keep_link`)."""
        held = self._held.get(change_id)
        return None if held is None else held.log_links.get(job_id)

    def lend_reply(self, interaction: discord.Interaction) -> LentReply:
        """The reply a command is about to send through *interaction*, which it has deferred, to
        lend to a change it asks (`ask`) and to send with `send_lent`. It can be noted for
        `UPDATABLE_FOR` from this call."""
        return LentReply(Held(interaction, None, acknowledged=self._now()))

    async def send_lent(self, reply: LentReply, text: str) -> None:
        """Send *text* as the *reply* lent: a private follow-up, with any note that arrived first,
        in as many parts as it needs. The first part's message is kept for the notes that follow,
        and those that arrived while it was being sent are added once it is. A send Discord
        refuses raises, for the command's own failure report."""
        held = reply.held
        text = "\n".join([text, *held.notes])
        held.notes = []
        first, *rest = chunk_message(text)
        message = await held.interaction.followup.send(first, ephemeral=True, wait=True)
        for part in rest:
            await held.interaction.followup.send(part, ephemeral=True)
        held.message = message
        meanwhile, held.notes, held.told = held.notes, [], text
        for note in meanwhile:
            await self._add_note(None, held, note)

    def lend(
        self, change_id: int, change_type: ChangeType, reply: Held, acknowledged: datetime
    ) -> None:
        """Lend *reply* to change *change_id*, to note and never to update, where its kind has a
        note to add (`ChangeType.tell_origin`); *acknowledged* is when the reply's time began."""
        if change_type.tell_origin is None:
            return
        self._held[change_id] = Held(
            reply.interaction, reply.message, borrowed=reply, acknowledged=acknowledged,
        )

    def keep(self, change_id: int, kind: str, key: str) -> None:
        """Keep the reply of change *change_id* once it has finished, for the later change of *kind*
        whose key is *key*, which is asked by the bot and has no interaction of its own to tell the
        member with: an amendment's lapse, asked by a timer five minutes on, tells the manager who
        opened the amendment that it expired. The later change is updated through the reply as long
        as the reply could still be updated (`UPDATABLE_FOR` since it was acknowledged); past that
        the log channel alone tells. A change that holds no reply keeps nothing.

        *Rejected:* a second table of replies, which the register of what is held in memory would
        carry beside `_held`; a kept reply is the same entry, left in `_held` under the finished
        change's id until the later change takes it over, the memory is forgotten, or it could no
        longer be updated: the later change may never come (an amendment cancelled or approved
        asks no lapse), so a kept reply past `UPDATABLE_FOR` is let go whenever one is kept or
        taken over (`_drop_lapsed_kept`). Pinned by
        `test_a_kept_reply_no_later_change_takes_over_is_let_go_once_it_cannot_be_updated`.
        """
        held = self._held.get(change_id)
        if held is not None and held.borrowed is None:
            held.keep_for = (kind, key)

    def _drop_lapsed_kept(self) -> None:
        """Let go of every reply held past its change that could no longer be updated (see `keep`
        and `follow`)."""
        for old_id, held in list(self._held.items()):
            stamp = held.acknowledged
            if (held.kept or held.following) and (
                stamp is None or self._now() - stamp >= UPDATABLE_FOR
            ):
                del self._held[old_id]

    def adopt_kept(self, change_id: int, kind: str, key: str) -> None:
        """Hand the later change *change_id* the reply kept for its kind and key, where one is kept
        and can still be updated; one past that is dropped."""
        self._drop_lapsed_kept()
        for old_id, held in list(self._held.items()):
            if not held.kept or held.keep_for != (kind, key):
                continue
            del self._held[old_id]
            stamp = held.acknowledged
            if stamp is not None and self._now() - stamp < UPDATABLE_FOR:
                held.keep_for = None
                held.kept = False
                held.told = held.own = held.beneath = held.said_beneath = None
                held.notes = []
                self._held[change_id] = held
                return

    def expect(self, change_id: int, interaction: discord.Interaction) -> Held:
        """Hold the member's *interaction* for change *change_id* before it is acknowledged, as
        its worker may finish the change while Discord is still taking the acknowledgement: what
        would update the reply waits for it (`update`). `acknowledge` then sends it, and `settle`
        is called whatever happened."""
        held = Held(interaction, None, acknowledged=self._now(), sending=asyncio.Event())
        self._held[change_id] = held
        return held

    def settle(self, change_id: int, held: Held) -> None:
        """Where the acknowledgement of *held* did not go out, let go of it, so that nothing is
        sent to a member who was told nothing, and free what waits for it."""
        if held.sending is None or held.sending.is_set():
            return
        held.gone = True
        if self._held.get(change_id) is held:
            del self._held[change_id]
        held.sending.set()

    async def acknowledge(
        self,
        change_id: int,
        change_type: ChangeType,
        payload: dict[str, Any],
        held: Held,
        *,
        first_job: int | None,
        stopped_at: int | None,
        lane: str = LEAGUE_LANE,
        overtaking: bool = False,
    ) -> None:
        """Tell the member their saved change is under way, through the interaction *held* for it
        (`expect`).

        The acknowledgement names the request's first job, *first_job*, and where its *lane* is
        stopped, at the job *stopped_at*, says so — that the request runs once that job is
        cleared, or, where *overtaking* (`ChangeType.overtakes_a_stop`), that it runs past the
        stop instead, which stays as it was.

        The change is already saved, so a failed acknowledgement is not the request's failure:
        it is logged with its details, nothing is held (`settle`) and `acknowledged_at` stays unset,
        and the change runs all the same, its outcome standing in the log channel alone. The queue's
        own telling of a change's outcome never fails the change.
        """
        text = (
            f"⏳ {change_type.doing(payload)}. This message will be updated when it is "
            f"done; if it takes longer, the log channel will say so."
        )
        if first_job is not None:
            text += f" It begins with job #{first_job}."
        if stopped_at is not None:
            text += f" {held_behind_text(stopped_at, lane, overtaking=overtaking)}"
        interaction = held.interaction
        message: discord.WebhookMessage | None = None
        try:
            if interaction.response.is_done():
                # A command or a button that deferred, a form already answered: no response is
                # left to take, so the acknowledgement is a follow-up, and that message is what is
                # updated.
                message = await interaction.followup.send(text, ephemeral=True, wait=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
            async with self._locks.writing, get_connection(self._db_path) as db:
                await queue_store.record_acknowledged(db, change_id, at=self._now())
                await db.commit()
        except Exception:  # noqa: BLE001 — the change is saved and goes ahead whatever this does
            log.error(
                "could not acknowledge change %s to the member; its outcome stands in the log "
                "channel alone", change_id, exc_info=True,
            )
            return
        held.message, held.acknowledged = message, self._now()
        if held.sending is not None:
            held.sending.set()

    def to_lend(self, change: aiosqlite.Row) -> tuple[Held, datetime] | None:
        """The reply a follow-on of *change* is lent, with when its time began: the reply *change*
        was itself lent, or else its own while it can still be updated; None where it has neither.
        A change lent a reply has no acknowledgement of its own, so the time passed on is the first
        one's. Pinned by `test_a_reply_lent_to_a_follow_on_is_passed_to_the_one_it_asks`."""
        lent = self._held.get(change["id"])
        if lent is not None and lent.borrowed is not None:
            return None if lent.acknowledged is None else (lent.borrowed, lent.acknowledged)
        held = self.updatable(change)
        if held is None:
            return None
        return held, held.acknowledged or datetime.fromisoformat(change["acknowledged_at"])

    def answerable(self, change: aiosqlite.Row) -> discord.Interaction | None:
        """The change's interaction where it is held and under 14 minutes since it was
        acknowledged, otherwise None. None too while the acknowledgement is still going out, as a
        message sent to the press before it would take the response the acknowledgement needs."""
        held = self.updatable(change)
        if held is None or (held.sending is not None and not held.sending.is_set()):
            return None
        return held.interaction

    async def answerable_in_place(self, change: aiosqlite.Row) -> discord.Interaction | None:
        """`answerable`, less where the change took down the channel the interaction was answered
        in (`ChangeType.reply_taken_down`): the reply went with the channel, so a follow-up to
        the press could only fail, and the host would log an error for it. Used where a job has
        run, to deliver its lines and post a stop notice, whose router falls back on a follow-up
        to the press when the log channel fails. A hook that raises is logged and the
        interaction is answerable as for any other change."""
        interaction = self.answerable(change)
        if interaction is None:
            return None
        taken_down = await self._taken_down(change)
        if taken_down is not None and interaction.channel_id == taken_down.channel_id:
            return None
        return interaction

    def updatable(self, change: aiosqlite.Row) -> Held | None:
        """The reply of *change*'s own, where it is held and can still be updated."""
        held = self._held.get(change["id"])
        if held is None or held.borrowed is not None:
            return None
        acknowledged = (
            held.acknowledged if held.acknowledged is not None
            else None if change["acknowledged_at"] is None
            else datetime.fromisoformat(change["acknowledged_at"])
        )
        if acknowledged is None or self._now() - acknowledged >= UPDATABLE_FOR:
            return None
        return held

    def keep_link(self, change_id: int, job_id: int, linked: int | None, links: object) -> None:
        """Keep, against the job *job_id*, the link to the line *linked* that *links*, what the
        delivery gave, holds, for the change's reply (`Held.log_links`)."""
        held = self._held.get(change_id)
        # A router stood in for by a mock hands back no mapping: no link, and the reply still goes.
        if held is not None and linked is not None and isinstance(links, dict):
            link = links.get(linked)
            if link is not None:
                held.log_links[job_id] = link

    def keep_own_words(self, change: aiosqlite.Row, text: str) -> None:
        """Keep *text*, what the command made of steps *change* says now it is done, for the lines
        about its posts to stand beneath (`follow`)."""
        held = self.updatable(change)
        if held is not None:
            held.own = text

    def telling(self, change_id: int) -> asyncio.Lock:
        """The lock under which the posts of change *change_id* are read and its reply told of them
        (`follow`). The command and each of its posts end on lanes of their own, so two can have
        something to tell at once: unordered, a long reply would be sent twice, or an older reading
        told last. Pinned by `test_a_post_that_goes_up_while_a_long_reply_is_sent_is_told_once`."""
        held = self._held.get(change_id)
        return asyncio.Lock() if held is None else held.telling

    async def follow(self, save: aiosqlite.Row, posts: list[FollowedPost]) -> None:
        """Have the reply of the save *save* say how the *posts* that follow it stand, where it can
        still be updated and does not say so already. It is held until none of them is still to go
        up, and let go then where the save is over. A command made of steps is told only once done,
        beneath its own words and an empty line, which parts it from a list they may end with
        (`keep_own_words`): until then its reply is its own.

        **Lines that do not fit one message with the command's own words stand in a message of their
        own**, edited as the posts change: an update sends every part after the first as a new
        message, so a long reply rewritten for each change would repeat its tail. Pinned by
        `test_a_long_reply_is_not_sent_again_as_its_post_changes`."""
        held = self.updatable(save)
        if held is None or (save["work"] == WorkKind.STEPS.value and held.own is None):
            return
        held.following = any(
            post.stands in (PostStands.PENDING, PostStands.STUCK, PostStands.WAITING)
            for post in posts
        )
        about = followed_text(posts)
        text = "\n\n".join(part for part in (held.own, about) if part)
        told = "\n".join([text, *held.notes])
        if held.beneath is not None or (held.own and not fits_one_chunk(told)):
            await self._say_beneath(save, held, about)
        elif held.told != told:
            await self.update(save, text)
        if not held.following and save["state"] == ChangeState.DONE.value:
            self.release(save["id"])

    async def _say_beneath(self, save: aiosqlite.Row, held: Held, about: str) -> None:
        """Have the message beneath the reply *held* of *save* say *about*, the lines about its
        posts, the reply's own words going out first where they have not."""
        if held.beneath is None:
            assert held.own is not None  # a save's lines are all its reply says
            if held.told != "\n".join([held.own, *held.notes]):
                await self.update(save, held.own)
        if held.said_beneath != about:
            await self.update(save, about, beneath=True)

    async def tell_origin(
        self, change: aiosqlite.Row, word_note: Callable[[], str | None] | None
    ) -> None:
        """Add the note a follow-on has for the reply of the change that asked for it
        (`ChangeType.tell_origin`, handed as *word_note*, None for a kind with none), while that
        reply can still be updated. A reply not yet updated carries the note when it is. A note that
        cannot be worded is logged and left: the queue's own telling of a change's outcome never
        fails the change.

        A reply lent by a command (`send_lent`) is noted as a change's is. One gone with the
        channel its change took down (`Held.gone`) is left alone, the note standing in the log
        channel, as an edit of it could only fail. Pinned by
        `test_a_follow_on_s_note_leaves_a_reply_gone_with_its_channel_alone`."""
        lent = self._held.get(change["id"])
        if lent is None or lent.borrowed is None or lent.acknowledged is None:
            return
        if word_note is None:
            return
        try:
            note = word_note()
        except Exception:  # noqa: BLE001 — the change is done whatever its note's wording does
            log.error("could not word the note on %s for the reply that asked for it (change %s)",
                      change["what"], change["id"], exc_info=True)
            return
        if note is None or self._now() - lent.acknowledged >= UPDATABLE_FOR:
            return
        reply = lent.borrowed
        if reply.gone:
            return
        if reply.told is None:
            reply.notes.append(note)
            return
        await self._add_note(change, reply, note)

    async def _add_note(self, change: aiosqlite.Row | None, reply: Held, note: str) -> None:
        """Add *note* to *reply*, which has been sent; *change* is the change it is the note of,
        None for one that reached a lent reply while it was being sent.

        **A note the reply has no room for is sent on its own**, to the same member alone, and the
        reply left as it stands: an update sends every part after the first as a new message, so
        a long reply rewritten for a second note would repeat its tail. Pinned by
        `test_a_note_that_does_not_fit_the_reply_is_sent_on_its_own`."""
        assert reply.told is not None  # its callers add to a reply already sent
        together = "\n".join([reply.told, note])
        if fits_one_chunk(together):
            reply.told = together
            reply.notes.append(note)
            await self.update(change, together, onto=reply)
        else:
            await self.update(change, note, onto=reply, apart=True)

    async def update(
        self, change: aiosqlite.Row | None, text: str, *, onto: Held | None = None,
        apart: bool = False, beneath: bool = False,
    ) -> None:
        """Update the acknowledgement with *text*, in as many parts as it needs.

        Only while the interaction is held and under 14 minutes old. A failed update is logged and
        never fails the change: the queue's own telling of a change's outcome never does. A reply
        carries the notes follow-ons have added to it (`ChangeType.tell_origin`), one added between
        two updates of the change's own included, and what it says is kept for the notes that
        follow. Where *text* and those notes no longer fit one message, each note is sent as a
        private follow-up of its own, once. Pinned by
        `test_a_note_added_to_a_reply_is_kept_when_its_change_updates_it_again`. *onto* is the reply
        of the change that asked for *change*, or one a command lent, which a note is added to
        without the reply being updated as its own. *apart* sends *text* as a private follow-up of
        its own and leaves the reply as it stands. *beneath* does too, and keeps that follow-up
        (`Held.beneath`), which a later call edits. *change* is None only for a lent reply
        (`send_lent`).

        **A reply whose channel the change took down is left alone**
        (`ChangeType.reply_taken_down`): it went with the channel, so an edit of it could only fail
        with `404 Unknown Message`. That covers every caller at once, a stop after the channel was
        deleted included; the outcome is told in the interaction channel instead (`_finish`). A hook
        that raises is logged and the reply is updated as for any other change. Pinned by
        `test_a_stop_after_the_reply_s_channel_is_taken_down_leaves_the_reply_alone`.
        """
        held = onto
        if held is None and change is not None:
            held = self.updatable(change)
        if held is None:
            return
        if held.sending is not None and not held.sending.is_set():
            # The acknowledgement is what is updated, so it goes out first.
            await held.sending.wait()
            if held.gone:
                return
        taken_down = None if change is None else await self._taken_down(change)
        if taken_down is not None and held.interaction.channel_id == taken_down.channel_id:
            held.gone = True
            return
        own_messages = [text] if apart else []
        if onto is None and not beneath:
            if held.notes and not fits_one_chunk("\n".join([text, *held.notes])):
                own_messages, held.notes = held.notes, []
            text = "\n".join([text, *held.notes])
            held.told = text
        interaction = held.interaction
        try:
            if beneath:
                if held.beneath is None:
                    held.beneath = await interaction.followup.send(text, ephemeral=True, wait=True)
                else:
                    await held.beneath.edit(content=text)
                held.said_beneath = text
            for number, part in enumerate([] if apart or beneath else chunk_message(text)):
                if number == 0 and held.message is not None:
                    await held.message.edit(content=part)
                elif number == 0:
                    await interaction.edit_original_response(content=part)
                else:
                    await interaction.followup.send(part, ephemeral=True)
            for message in own_messages:
                for part in chunk_message(message.strip("\n")):
                    await interaction.followup.send(part, ephemeral=True)
        except Exception:  # noqa: BLE001 — the change is done whatever the reply's fate
            if change is None:
                log.error("could not add a note to a reply a command lent", exc_info=True)
            else:
                log.error(
                    "could not update the reply for %s (change %s)",
                    change["what"], change["id"], exc_info=True,
                )
