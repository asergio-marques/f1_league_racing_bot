"""What a failure is: one of five kinds, with the words a league reads and what fixes it (#1206).

What happens after a failure depends on its kind alone, never on what ran into it.
`FaultSorter` (`framework/utils/fault_sorter.py`) sorts an error into a `Fault`. A job that knows
the kind itself says so by raising `NoLongerNeeded` or `LeagueToFix`; a request that is not
allowed is `Refused` (`framework/models/refusal.py`).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class FaultKind(Enum):
    """The five kinds of failure."""

    #: The league's rules do not allow what was asked.
    NOT_ALLOWED = "NOT_ALLOWED"
    #: There is nothing left to do it for.
    NO_LONGER_NEEDED = "NO_LONGER_NEEDED"
    #: The league has to put something right first: a channel, a role, a permission, a setting.
    LEAGUE_TO_FIX = "LEAGUE_TO_FIX"
    #: It may well go through later with nothing done to help it.
    TEMPORARY = "TEMPORARY"
    #: A fault in the bot.
    BOT_FAULT = "BOT_FAULT"


@dataclass(frozen=True)
class Fault:
    """A failure sorted: its *kind*, the *words* a league reads (never an exception's name or
    message, unless the words were written for a league), and what fixes it, None where nothing
    is for the league to do or it cannot be told."""

    kind: FaultKind
    words: str
    fix: str | None = None


class NoLongerNeeded(Exception):
    """Raised by a job that finds there is nothing left to do it for; its text what a league
    reads."""


class LeagueToFix(Exception):
    """Raised by a job that cannot go through until the league has put something right; its text
    what a league reads, and *fix* what puts it right."""

    def __init__(self, words: str, fix: str | None = None) -> None:
        super().__init__(words)
        self.fix = fix
