"""The two forms a module fills in for the shared part: a kind of post (`PostKind`) and a timed step
(`TimedStep`), with the channel a post goes to (`ChannelOf`).

A module writes one class for each, and its wiring adds it to the register (`PostRegister`) as the
bot starts: a class that leaves something out stops the bot from starting. What is saved is the
record of each post and of each moment reached, never the description. A queue, a subject and a
fact are plain words to the framework, which reads no meaning into them [ARC-LAY-006].

**A kind reads once** for everything it needs of the queues in hand (`read`, None for all of
them), and then says what is wanted subject by subject from what it read, without the database.
*Rejected:* a read for each subject, which costs half as much again for a full division on the Pi.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.models.change import StepResult
from leaguebot.framework.models.posts import Moment, NoPost, PostRecord, Wanted


@dataclass(frozen=True)
class ChannelOf:
    """One of the league's channels: what it is *called*, the *command* that sets it, and how to
    *read* its id for a queue, None where none is set."""

    called: str
    command: str
    read: Callable[[aiosqlite.Connection, str], Awaitable[int | None]]


class PostKind(ABC):
    """A kind of post. *kind* is the name its records carry, *place* where it falls among posts due
    at one moment, *channel* where it goes, and *waits_for_kinds* the kinds of post it may wait
    for; *all_called* is what the lines call all its posts together, in words a league reads
    [COR-FLT-012], and *says* is what the kind also says once, each a kind of its own
    (`say.SaidPost`). *facts*, where a method takes them, are the three dicts of a `Wanted` in one,
    so that a post is drawn again from its record alone.

    *waits_for_kinds* is only checked for a circle today (`PostRegister.add`): no wait follows from
    it, and the form has no way to say which post is waited for, until a module needs one."""

    kind: str
    place: int
    channel: ChannelOf
    waits_for_kinds: tuple[str, ...] = ()
    says: Sequence[PostKind] = ()

    @property
    def all_called(self) -> str:
        """What the lines call all the posts of the kind, where a fault stops one of them being
        named. Every kind of the bot's overrides it with plain words."""
        return f"the {self.kind} posts"

    @abstractmethod
    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> Any:
        """Everything the kind needs of *queues* (None: all of them), read on *db*."""

    @abstractmethod
    def subjects(self, read: Any) -> Mapping[str, str]:
        """Each subject that may have a post, with its queue."""

    @abstractmethod
    def wanted(self, read: Any, subject: str) -> Wanted | NoPost:
        """What should be up for *subject* now."""

    @abstractmethod
    def called(self, read: Any, subject: str) -> str:
        """What the lines call the post of *subject*."""

    def called_of(self, read: Any, record: PostRecord) -> str:
        """What the lines call the post *record* is of. A kind answers from the record itself where
        that post is not what its subject would have up now, or its subject is no longer there."""
        return self.called(read, record.subject)

    @abstractmethod
    def moments(self, read: Any) -> Sequence[Moment]:
        """Every time at which something of the kind is due, past and future."""

    @abstractmethod
    def caption(self, facts: Mapping[str, Any]) -> str:
        """The words that stand beside the picture."""

    @abstractmethod
    def text(self, facts: Mapping[str, Any]) -> str | Sequence[str]:
        """The post written as text: one message, or the pieces of one."""

    @abstractmethod
    async def picture(
        self, facts: Mapping[str, Any]
    ) -> tuple[discord.File | None, Sequence[str]]:
        """The picture, or None with the lines saying why it was not drawn."""

    def discard(self, picture: discord.File) -> None:
        """Let go of a *picture* of the kind once it was sent, or failed to be. A kind whose
        picture is a file of its own overrides it."""
        picture.close()


class TimedStep(ABC):
    """Work that becomes due. *again_at_start* is whether the next start of the bot brings back a
    step that was discarded."""

    kind: str
    again_at_start: bool = False

    @property
    def all_called(self) -> str:
        """As `PostKind.all_called`, for the steps of the kind."""
        return f"the {self.kind} steps"

    @abstractmethod
    async def read(
        self, db: aiosqlite.Connection, queues: Collection[str] | None, now: datetime
    ) -> Any:
        """Everything the step needs of *queues* (None: all of them), read on *db*."""

    @abstractmethod
    def subjects(self, read: Any) -> Mapping[str, str]:
        """Each subject of the step, with its queue."""

    @abstractmethod
    def called(self, read: Any, subject: str) -> str:
        """What the lines call the step of *subject*."""

    @abstractmethod
    def moments(self, read: Any) -> Sequence[Moment]:
        """Every time at which a step is due, past and future."""

    @abstractmethod
    async def save(
        self, db: aiosqlite.Connection, moment: Moment, now: datetime
    ) -> StepResult:
        """Carry the step out for *moment*, in the save of *db*."""
