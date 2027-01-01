"""The posts the bot looks after, and the timed steps it takes, as plain data."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class PostState(str, Enum):
    """What became of one issue of a post (`posts.state`)."""

    #: Due and not up yet.
    WAITING = "WAITING"
    UP = "UP"
    #: A league admin discarded the job that was to put it up.
    DISCARDED = "DISCARDED"
    #: Deleted by somebody else.
    GONE = "GONE"
    #: The bot is about to delete it, and marked it first, so as not to take that for somebody
    #: else's deletion.
    COMING_DOWN = "COMING_DOWN"
    #: The bot no longer looks after it: it stands as it was left.
    LEFT = "LEFT"
    #: No longer counts as the post that should be up, so a new one goes up even if it shows the
    #: same.
    CLOSED = "CLOSED"


class StepState(str, Enum):
    """What became of one moment reached (`timed_steps.state`)."""

    REACHED = "REACHED"
    DONE = "DONE"
    DISCARDED = "DISCARDED"
    GIVEN_UP = "GIVEN_UP"


@dataclass(frozen=True)
class Wanted:
    """What a post that should be up is to show: three dicts of facts JSON can hold, no name in
    two of them. Kept together they are the facts the post is drawn from."""

    #: The facts that need a new post where one of them differs.
    new: Mapping[str, Any]
    #: Those that need only an edit.
    edit: Mapping[str, Any] = field(default_factory=dict)
    #: Those shown and not compared.
    shown: Mapping[str, Any] = field(default_factory=dict)
    #: The ids of the roles the post mentions when it first goes up.
    notify: tuple[int, ...] = ()
    #: When it was due; None where it is due as it is asked for.
    due_at: datetime | None = None


class NoPost(Enum):
    """The two answers that are not a post."""

    #: Nothing should be up.
    NOTHING = "NOTHING"
    #: What is up stays as it is.
    LEAVE = "LEAVE"


NOTHING = NoPost.NOTHING
LEAVE = NoPost.LEAVE


@dataclass(frozen=True)
class Moment:
    """A time something is due: a post's of *subject*, or a timed step's."""

    subject: str
    at: datetime


@dataclass(frozen=True)
class PostRecord:
    """One issue of a post, as `posts` holds it."""

    id: int
    kind: str
    subject: str
    queue: str
    channel_id: int | None
    #: Every message of it, in the order posted.
    message_ids: tuple[int, ...]
    #: What it shows.
    facts: Mapping[str, Any]
    due_at: datetime | None
    first_up_at: datetime | None
    state: PostState
    #: Whether somebody else deleted some of its messages, those it still names standing.
    in_part: bool = False


@dataclass(frozen=True)
class StepMark:
    """One moment reached, as `timed_steps` holds it."""

    kind: str
    subject: str
    due_at: datetime
    state: StepState


class Work(str, Enum):
    """What is to be done to a post; each value names the kind of job that does it."""

    PUT_UP = "post.put_up"
    EDIT = "post.edit"
    MOVE = "post.move"
    TAKE_DOWN = "post.take_down"


@dataclass(frozen=True)
class Difference:
    """One post that is not as it should be: the *work* it needs, and what its job is asked with.
    *called* is what the lines call it and *place* where it falls among posts due at one moment."""

    work: Work
    kind: str
    subject: str
    queue: str
    called: str
    place: int
    due_at: datetime | None = None
    #: The channel the post's queue posts to now, None where none is set.
    channel_id: int | None = None
    #: Whether the deletions asked with it wait until it is up or discarded (`say`).
    read_first: bool = False


@dataclass(frozen=True)
class Unworked:
    """A bug met in working out the post of *kind* for *subject* (None: every post of the kind),
    which the lines call *called*."""

    kind: str
    subject: str | None
    called: str


@dataclass(frozen=True)
class Comparison:
    """What a comparison found: the posts that are not as they should be, and the bugs met that
    the log channel has not been told of."""

    differences: tuple[Difference, ...] = ()
    unworked: tuple[Unworked, ...] = ()
