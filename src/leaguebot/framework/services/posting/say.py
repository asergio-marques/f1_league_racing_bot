"""A message said once (`say`): saved with the change that says it, then posted, tried again,
moved and recorded as any post is.

It is a post of its own, each one told apart from every other, whose facts are what was said: so
it is never worked out again from what the league now holds, and one deleted by hand or discarded
stays so. The register has one kind for each channel a kind of post goes to (`SaidPost`), so that
a message said before a restart is still known after it.

*Rejected:* a kind that works the message out. A note of something that never comes back would
need a guard against being posted for what was long over.
"""
from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.models.posts import Moment, PostRecord, PostState, Wanted
from leaguebot.framework.services.posting.post_kinds import ChannelOf, PostKind
from leaguebot.framework.stores import post_store


def said_kind(channel: ChannelOf) -> str:
    """The name the records of what is said in *channel* carry."""
    return f"said:{channel.command}"


async def say(
    db: aiosqlite.Connection, *, channel: ChannelOf, queue: str, words: str, called: str,
    notify: Sequence[int] = (), read_first: bool = False,
) -> None:
    """Say *words* once in *channel*, through *queue*, with the change saved on *db*; the save is
    to touch *queue*. *channel* is that of a kind of post in the register. *called* is what the
    lines call the message and *notify* the roles it mentions. With *read_first*, the deletions
    the same save asks for in *queue* wait until it is up or discarded."""
    await post_store.issue(
        db, kind=said_kind(channel), subject=f"said:{uuid.uuid4().hex}", queue=queue,
        facts={"words": words, "called": called, "notify": list(notify),
               "read_first": read_first},
        due_at=None, state=PostState.WAITING)


class SaidPost(PostKind):
    """What has been said in one channel."""

    place = 0

    def __init__(self, channel: ChannelOf) -> None:
        self.channel = channel
        self.kind = said_kind(channel)

    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> dict[str, PostRecord]:
        return {
            record.subject: record for record in await post_store.of_kind(db, self.kind)
            if queues is None or record.queue in queues
        }

    def subjects(self, read: dict[str, PostRecord]) -> Mapping[str, str]:
        return {subject: record.queue for subject, record in read.items()}

    def wanted(self, read: dict[str, PostRecord], subject: str) -> Wanted:
        facts = read[subject].facts
        return Wanted(
            new={"words": facts["words"]},
            shown={name: facts[name] for name in ("called", "notify", "read_first")},
            notify=tuple(facts["notify"]))

    def called(self, read: dict[str, PostRecord], subject: str) -> str:
        return str(read[subject].facts["called"])

    def moments(self, read: dict[str, PostRecord]) -> Sequence[Moment]:
        return ()

    def caption(self, facts: Mapping[str, Any]) -> str:
        return ""

    def text(self, facts: Mapping[str, Any]) -> str:
        return str(facts["words"])

    async def picture(
        self, facts: Mapping[str, Any]
    ) -> tuple[discord.File | None, Sequence[str]]:
        return None, ()
