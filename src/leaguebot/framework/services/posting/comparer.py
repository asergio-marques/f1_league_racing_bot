"""The difference between the posts that should be up and those that are (`Comparer`).

It writes nothing and asks nothing: the queue calls it inside a save, on that save's connection,
and saves the jobs with the change. So a stop can't fall between a save and its posts, and no job
that is owed is ever missing. *Rejected:* a pass after the commit, which a stop could lose; and code
for each event that changes a post, which left one up, missing or doubled wherever nobody had
written it for the event.

**The last issue of a post says what may happen to it.** One discarded or deleted by hand comes
back only for a fact that needs a new post, one left never, and one closed at once, whatever it
showed. An earlier issue still standing comes down only once the last one is up, so a post that
cannot go up leaves the one before it in place. While the last is discarded, the latest one still up
before it is the post the league holds (`edited`): it is edited, and keeps its own facts that need
a new post. One that a later issue up has already replaced comes down whatever became of the posts
after.

**A post standing in another channel than its queue's moves** (`to_move`), whatever is to become of
it besides, save that one about to be posted anew is posted in the new channel instead.

**A bug in working out one post leaves that post alone.** The others are compared as ever, and the
save goes through. It is reported once: again only after it has worked in between, or after a
restart, as what was told is kept in memory alone. A bug in a kind's reading leaves every post of
that kind alone in the same way.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

import aiosqlite

from leaguebot.framework.models.posts import (
    NOTHING,
    Comparison,
    Difference,
    NoPost,
    PostRecord,
    PostState,
    Unworked,
    Wanted,
    Work,
)
from leaguebot.framework.services.posting.post_register import PostRegister
from leaguebot.framework.stores import post_store

log = logging.getLogger(__name__)

#: The states in which the messages a record names are still the bot's to delete.
_STANDING = (PostState.UP, PostState.COMING_DOWN, PostState.CLOSED)


def stands(record: PostRecord) -> bool:
    """Whether messages of *record* stand that the bot is still to delete: those somebody else
    left of a post in several among them."""
    return bool(record.message_ids) and (
        record.state in _STANDING or (record.state is PostState.GONE and record.in_part))


def _differs(facts: Mapping[str, Any], shown: Mapping[str, Any]) -> bool:
    """Whether any of *facts* is not as the record's *shown* has it, each read as JSON holds it."""
    as_saved: Mapping[str, Any] = json.loads(json.dumps(dict(facts)))
    return any(name not in shown or shown[name] != value for name, value in as_saved.items())


def superseded(records: Sequence[PostRecord]) -> list[PostRecord]:
    """The issues of *records*, oldest first, that still stand although a later one went up,
    whether it is still up whole or somebody has since deleted a part of it."""
    up = [
        index for index, record in enumerate(records)
        if record.state is PostState.UP or (record.state is PostState.GONE and record.in_part)
    ]
    return [record for record in records[:up[-1]] if stands(record)] if up else []


def edited(records: Sequence[PostRecord]) -> PostRecord | None:
    """The issue of *records*, oldest first, that an edit is to change: the last one that is not
    waiting, where it is up, or, where it was discarded, the latest one up before it. None where
    there is no such issue."""
    for record in reversed(records):
        if record.state is PostState.UP:
            return record
        if record.state not in (PostState.WAITING, PostState.DISCARDED):
            return None
    return None


def to_move(records: Sequence[PostRecord], channel_id: int | None) -> PostRecord | None:
    """The issue of *records*, oldest first, that stands as the post and is not in *channel_id*,
    the channel its queue now posts to (None: none is set, and nothing moves).

    It is the latest one up, past any after it that did not go up, one somebody has deleted a
    part of among them: what is left of it moves. A move to *channel_id* that a league admin
    discarded is such an issue too, and is not asked for again."""
    if channel_id is None:
        return None
    for record in reversed(records):
        if record.state is PostState.UP or (record.state is PostState.GONE and record.in_part):
            moves = bool(record.message_ids) and record.channel_id != channel_id
            return record if moves else None
        passed = record.state in (PostState.WAITING, PostState.GONE) or (
            record.state is PostState.DISCARDED and record.channel_id != channel_id)
        if not passed:
            return None
    return None


def to_take_down(records: Sequence[PostRecord], wanted: Wanted | NoPost) -> list[PostRecord]:
    """The issues of *records*, oldest first, that a deletion is to take down where the answer of
    their kind is *wanted*."""
    up_or_not = [each for each in records if each.state is not PostState.WAITING]
    if wanted is NOTHING:
        return [each for each in up_or_not if stands(each)]
    return superseded(up_or_not)


def work_for(
    records: Sequence[PostRecord], wanted: Wanted | NoPost, channel_id: int | None = None
) -> list[Work]:
    """What a post with the issues *records*, oldest first, needs where the answer of its kind is
    *wanted* and its queue posts to *channel_id*.

    An issue still waiting is passed over: nothing of it is up, and judged by it a stuck post
    whose facts came back to what is already up would be posted again."""
    records = [each for each in records if each.state is not PostState.WAITING]
    if wanted is NOTHING:
        return [Work.TAKE_DOWN] if any(stands(each) for each in records) else []
    move = [Work.MOVE] if to_move(records, channel_id) is not None else []
    if not isinstance(wanted, Wanted):
        return move
    if not records:
        return [Work.PUT_UP]
    last = records[-1]
    if last.state in (PostState.CLOSED, PostState.COMING_DOWN):
        return [Work.PUT_UP]
    if last.state is PostState.LEFT:
        return []
    if _differs(wanted.new, last.facts):
        return [Work.PUT_UP]
    shown = edited(records)
    if shown is not None and _differs(wanted.edit, shown.facts):
        move.append(Work.EDIT)
    if superseded(records):
        move.append(Work.TAKE_DOWN)
    return move


class Comparer:
    """Compares every kind of post in the register; see the module."""

    def __init__(self, register: PostRegister) -> None:
        self._register = register
        #: The bugs the log channel has been told of, by kind and subject (None: the reading).
        self._told: set[tuple[str, str | None]] = set()

    async def compare(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> Comparison:
        """What is not as it should be in *queues* (None: every queue), read on *db*."""
        if queues is not None and not queues:
            return Comparison()
        differences: list[Difference] = []
        unworked: list[Unworked] = []
        for kind in self._register.every_post().values():
            # One kind's bug holds up no save and no other kind [ARC-ERR-016].
            try:
                read = await kind.read(db, queues, now)
                subjects = dict(kind.subjects(read))
                #: Those the kind names, before those only a record names are added.
                in_the_reading = frozenset(subjects)
                records: dict[str, list[PostRecord]] = {}
                for record in await post_store.of_kind(db, kind.kind):
                    records.setdefault(record.subject, []).append(record)
                #: The channel of each queue read for this kind.
                channels: dict[str, int | None] = {}
            except Exception:  # noqa: BLE001 — that kind is left as it is
                log.exception("could not work out the posts of the kind %s", kind.kind)
                self._bug(kind.kind, None, kind.all_called, unworked)
                continue
            self._told.discard((kind.kind, None))
            for subject, issued in records.items():
                subjects.setdefault(subject, issued[-1].queue)
            for subject, queue in subjects.items():
                if queues is not None and queue not in queues:
                    continue
                called = kind.all_called
                # One post's bug holds up no save and no other post [ARC-ERR-016].
                try:
                    issued = records.get(subject, [])
                    called = (
                        kind.called(read, subject) if subject in in_the_reading
                        else kind.called_of(read, issued[-1])
                    )
                    answer = kind.wanted(read, subject)
                    if queue not in channels:
                        channels[queue] = await kind.channel.read(db, queue)
                    channel_id = channels[queue]
                    due_at = answer.due_at if isinstance(answer, Wanted) else None
                    read_first = isinstance(answer, Wanted) and bool(
                        answer.shown.get("read_first"))
                    for work in work_for(issued, answer, channel_id):
                        named = called
                        # A deletion is named by what it takes down, which may not be what
                        # the subject would now have up.
                        if work is Work.TAKE_DOWN:
                            named = " and ".join(dict.fromkeys(
                                kind.called_of(read, each)
                                for each in to_take_down(issued, answer)))
                        differences.append(Difference(
                            work, kind.kind, subject, queue, named, kind.place, due_at,
                            channel_id, read_first))
                except Exception:  # noqa: BLE001 — that post is left as it is
                    log.exception("could not work out the %s post of %s", kind.kind, subject)
                    self._bug(kind.kind, subject, called, unworked)
                    continue
                self._told.discard((kind.kind, subject))
        return Comparison(tuple(differences), tuple(unworked))

    def told(self, unworked: Collection[Unworked]) -> None:
        """Take *unworked* as told, once its lines are saved."""
        self._told.update((each.kind, each.subject) for each in unworked)

    def forget(self) -> None:
        """Forget the bugs told of, for a pack or a factory reset, whose subjects are another
        league's."""
        self._told.clear()

    def _bug(
        self, kind: str, subject: str | None, called: str, unworked: list[Unworked]
    ) -> None:
        if (kind, subject) not in self._told:
            unworked.append(Unworked(kind, subject, called))
