"""What a request is made of, for the files that answer them."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .messages import Upload
from .record import Record
from .state import State

#: The answer to a request Discord answers with nothing but success.
NO_CONTENT = object()

# The bot's intents that cover the events told of here.
GUILDS, GUILD_MEMBERS, GUILD_MESSAGES, GUILD_MESSAGE_REACTIONS = 1 << 0, 1 << 1, 1 << 9, 1 << 10
DIRECT_MESSAGES = 1 << 12


@dataclass(frozen=True)
class Route:
    method: str
    #: The path, an ID in it written `{name}`, an interaction's token `{token}` and an emoji `{emoji}`.
    path: str
    answer: Callable[[Asked], Any]
    #: Whether it takes a body, which the answer then checks field by field, raising `Unknown`.
    takes_body: bool = False
    #: What it may ask for after the path.
    query: frozenset[str] = frozenset()
    #: Whether the token in the path lets it in, and not the bot's own.
    by_token: bool = False

    def match(self, method: str, path: str) -> dict[str, str] | None:
        if method != self.method:
            return None
        pattern = self.path.replace("{token}", r"(?P<token>[\w.-]+)").replace("{emoji}", r"(?P<emoji>[^/]+)")
        found = re.fullmatch(re.sub(r"\{(\w+)\}", r"(?P<\1>\\d+)", pattern), path)
        return None if found is None else found.groupdict()


@dataclass(frozen=True)
class Asked:
    """A request that has been let in: what it was sent to, by the names its route gives, and what it holds."""

    state: State
    record: Record
    route: Route
    path: dict[str, str]
    query: dict[str, str]
    body: Any
    files: list[Upload]
    #: What the bot is to be told once this is answered: each event, its data and the intent that covers it.
    events: list[tuple[str, dict[str, Any], int | None]] = field(default_factory=list)

    def tell(self, event: str, data: dict[str, Any], intent: int | None) -> None:
        self.events.append((event, data, intent))
