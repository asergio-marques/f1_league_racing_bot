"""What core hands the modules in a cancellation of rounds, and what they hand back.

A round's, a division's or a season's cancellation declares four moments the modules take part
in [ARC-MOD-004]: what stands in its way, the rounds called off, the notices told of a
division, and the steps a module plans. The second and third are handed the connection core
holds open in the save; the first, what stands in its way, is called there too but also at ask,
on a connection of its own, so that a refusal reaches the command before anything is saved. All
three the save calls are handed the *scope* (`SCOPE_ROUND`, `SCOPE_DIVISION` or `SCOPE_SEASON`)
and what each is about: the rounds concerned, each a `CancellationRound` marked as called off
or not, for the second, and the division told for the third; the fourth is handed nothing, and
is called as each cancellation's change type is made, so that core registers the steps it does
not name.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from leaguebot.framework.models.change import PlannedStep

SCOPE_ROUND = "round"
SCOPE_DIVISION = "division"
SCOPE_SEASON = "season"


@dataclass(frozen=True)
class CancellationRound:
    """A round a cancellation concerns, as the cancellation finds it, with its division.

    *called_off* is whether this cancellation calls the round off: a division's and a season's
    cancellation are handed every round of the divisions they end, among them rounds with results
    in, ended as not held or called off earlier, which they leave where they are.
    """

    round_id: int
    round_number: int
    track_name: str | None
    division_id: int
    division_name: str
    season_id: int
    called_off: bool


@dataclass(frozen=True)
class CalledOffSteps:
    """The steps a module plans for the rounds called off, handed back inside the save.

    *first* are planned straight after the save, before any notice. *with_division* are planned
    for a division, by its id, straight after that division's check-in notice and before its
    other notices; a division told of nothing has none of them planned.
    """

    first: tuple[PlannedStep, ...] = ()
    with_division: Mapping[int, tuple[PlannedStep, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class CancellationNotices:
    """The steps a module plans for its own notice of a division told, handed back inside the
    save that calls `cancellation_notices`.

    *steps* are planned before the rounds-called-off modules' `with_division` steps (today,
    attendance's check-in notice, so that it precedes attendance's own take-down of the call);
    *after_with_division* are planned after them (today, results' note and its standings
    redraw). Kept apart so that core places each where today's order puts it without naming
    which module's job either is. *lines* are log lines the save writes among its own, for a notice
    the module does not plan as a step.
    """

    steps: tuple[PlannedStep, ...] = ()
    after_with_division: tuple[PlannedStep, ...] = ()
    lines: tuple[str, ...] = ()
