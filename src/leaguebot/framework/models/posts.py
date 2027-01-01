"""The posts the bot looks after, and the timed steps it takes, as plain data."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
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


@dataclass(frozen=True)
class StepMark:
    """One moment reached, as `timed_steps` holds it."""

    kind: str
    subject: str
    due_at: datetime
    state: StepState
