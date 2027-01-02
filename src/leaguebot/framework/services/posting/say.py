"""A message said once (`say`): saved with the change that says it, then posted, tried again,
moved and recorded as any post is.

It is a post of its own, each one told apart from every other, whose facts are what was said: so
it is never worked out again from what the league now holds, and one deleted by hand or discarded
stays so. The register has one kind for each channel a kind of post goes to (`SaidPost`), so that
a message said before a restart is still known after it. A kind of post names a `SaidPost` of its
own (`PostKind.says`) where what is said is to go unsent once something no longer holds, such as
the module's switch being on.

*Rejected:* a kind that works the message out. A note of something that never comes back would
need a guard against being posted for what was long over.
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.models.posts import (
    NOTHING,
    Moment,
    NoPost,
    PostRecord,
    PostState,
    Wanted,
)
from leaguebot.framework.services.posting.post_kinds import ChannelOf, PostKind
from leaguebot.framework.stores import post_store


def said_kind(channel: ChannelOf) -> str:
    """The name the records of what is said in *channel* carry."""
    return f"said:{channel.command}"


async def say(
    db: aiosqlite.Connection, *, channel: ChannelOf, queue: str, words: str, called: str,
    notify: Sequence[int] = (), read_first: bool = False, kind: str | None = None,
) -> None:
    """Say *words* once in *channel*, through *queue*, with the change saved on *db*; the save is
    to touch *queue*. *channel* is that of a kind of post in the register. *called* is what the
    lines call the message and *notify* the roles it mentions. With *read_first*, the deletions
    the same save asks for in *queue* wait until it is up or discarded. *kind* names the
    `SaidPost` of the caller's own that holds it, where a kind of post in the register names one."""
    await post_store.issue(
        db, kind=kind or said_kind(channel), subject=f"said:{uuid.uuid4().hex}", queue=queue,
        facts={"words": words, "called": called, "notify": list(notify),
               "read_first": read_first},
        due_at=None, state=PostState.WAITING)


@dataclass(frozen=True)
class _Said:
    """What was read of one `SaidPost`: its records by subject, and whether what has not gone up
    is still to be sent."""

    records: dict[str, PostRecord]
    still_sent: bool


class SaidPost(PostKind):
    """What has been said in one channel.

    *kind* names the records of a caller's own, and *sent_while* is what must still hold for a
    message of it not yet up to be sent; one that is up stays whatever it answers."""

    place = 0

    @property
    def all_called(self) -> str:
        return self._all_called

    def __init__(
        self, channel: ChannelOf, *, kind: str | None = None,
        sent_while: Callable[[aiosqlite.Connection], Awaitable[bool]] | None = None,
    ) -> None:
        self.channel = channel
        self.kind = kind or said_kind(channel)
        self._all_called = f"the messages for the {channel.called}"
        self._sent_while = sent_while

    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> _Said:
        records = {
            record.subject: record for record in await post_store.of_kind(db, self.kind)
            if queues is None or record.queue in queues
        }
        return _Said(records, self._sent_while is None or await self._sent_while(db))

    def subjects(self, read: _Said) -> Mapping[str, str]:
        return {subject: record.queue for subject, record in read.records.items()}

    def wanted(self, read: _Said, subject: str) -> Wanted | NoPost:
        record = read.records[subject]
        if record.state is PostState.WAITING and not read.still_sent:
            return NOTHING
        facts = record.facts
        return Wanted(
            new={"words": facts["words"]},
            shown={name: facts[name] for name in ("called", "notify", "read_first")},
            notify=tuple(facts["notify"]))

    def called(self, read: _Said, subject: str) -> str:
        return str(read.records[subject].facts["called"])

    def moments(self, read: _Said) -> Sequence[Moment]:
        return ()

    def caption(self, facts: Mapping[str, Any]) -> str:
        return ""

    def text(self, facts: Mapping[str, Any]) -> str:
        return str(facts["words"])

    async def picture(
        self, facts: Mapping[str, Any]
    ) -> tuple[discord.File | None, Sequence[str]]:
        return None, ()
