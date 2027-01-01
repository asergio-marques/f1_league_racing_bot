"""The difference between the posts that should be up and those that are (`Comparer`).

It writes nothing and asks nothing: the queue calls it inside a save, on that save's connection,
and saves the jobs with the change. So a stop can't fall between a save and its posts, and no job
that is owed is ever missing. *Rejected:* a pass after the commit, which a stop could lose; and code
for each event that changes a post, which left one up, missing or doubled wherever nobody had
written it for the event.

**The last issue of a post says what may happen to it.** One discarded or deleted by hand comes
back only for a fact that needs a new post, one left never, and one closed at once, whatever it
showed. An earlier issue still standing comes down only once the last one is up, so a post that
cannot go up leaves the one before it in place.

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
    LEAVE,
    Comparison,
    Difference,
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
    """Whether messages of *record* stand that the bot is still to delete."""
    return bool(record.message_ids) and record.state in _STANDING


def _differs(facts: Mapping[str, Any], shown: Mapping[str, Any]) -> bool:
    """Whether any of *facts* is not as the record's *shown* has it, each read as JSON holds it."""
    as_saved: Mapping[str, Any] = json.loads(json.dumps(dict(facts)))
    return any(name not in shown or shown[name] != value for name, value in as_saved.items())


def work_for(records: Sequence[PostRecord], wanted: Wanted | None) -> list[Work]:
    """What a post with the issues *records*, oldest first, needs where *wanted* should be up
    (None: nothing should).

    An issue still waiting is passed over: nothing of it is up, and judged by it a stuck post
    whose facts came back to what is already up would be posted again."""
    records = [each for each in records if each.state is not PostState.WAITING]
    if wanted is None:
        return [Work.TAKE_DOWN] if any(stands(each) for each in records) else []
    if not records:
        return [Work.PUT_UP]
    last = records[-1]
    if last.state in (PostState.CLOSED, PostState.COMING_DOWN):
        return [Work.PUT_UP]
    if last.state in (PostState.DISCARDED, PostState.GONE):
        return [Work.PUT_UP] if _differs(wanted.new, last.facts) else []
    if last.state is PostState.LEFT:
        return []
    if _differs(wanted.new, last.facts):
        return [Work.PUT_UP]
    found = [Work.EDIT] if _differs(wanted.edit, last.facts) else []
    if any(stands(each) for each in records[:-1]):
        found.append(Work.TAKE_DOWN)
    return found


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
        for kind in self._register.posts.values():
            # One kind's bug holds up no save and no other kind [ARC-ERR-016].
            try:
                read = await kind.read(db, queues, now)
                subjects = dict(kind.subjects(read))
                records: dict[str, list[PostRecord]] = {}
                for record in await post_store.of_kind(db, kind.kind):
                    records.setdefault(record.subject, []).append(record)
            except Exception:  # noqa: BLE001 — that kind is left as it is
                log.exception("could not work out the posts of the kind %s", kind.kind)
                self._bug(kind.kind, None, f"the {kind.kind} posts", unworked)
                continue
            self._told.discard((kind.kind, None))
            for subject, issued in records.items():
                subjects.setdefault(subject, issued[-1].queue)
            for subject, queue in subjects.items():
                if queues is not None and queue not in queues:
                    continue
                called = f"the {kind.kind} post of {subject}"
                # One post's bug holds up no save and no other post [ARC-ERR-016].
                try:
                    called = kind.called(read, subject)
                    answer = kind.wanted(read, subject)
                    if answer is not LEAVE:
                        wanted = answer if isinstance(answer, Wanted) else None
                        due_at = None if wanted is None else wanted.due_at
                        differences.extend(
                            Difference(
                                work, kind.kind, subject, queue, called, kind.place, due_at)
                            for work in work_for(records.get(subject, ()), wanted)
                        )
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
