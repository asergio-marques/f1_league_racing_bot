"""What a spec has happen in its season, each thing from the step that brings it about: the rounds there are, who sits
where, who answers a call, what the results are entered with and what is decided of them.

A script writes this down once, as its `Story`. What the league is to see after any step follows from it, by
`season_results.py` and `season.py`, and never from what a script did before.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from ..notices import Lacking
from .fixture import DIVISIONS, DRIVERS, MYSTERY, RESERVE, ROUNDS, TEAMS, Track

GRANDS_PRIX = {
    "Silverstone Circuit": "British Grand Prix", "Hungaroring": "Hungarian Grand Prix", "Mystery": "Mystery Grand Prix",
    "Autodromo Nazionale Monza": "Italian Grand Prix", "Circuit de Spa-Francorchamps": "Belgian Grand Prix",
    "Circuit Zandvoort": "Dutch Grand Prix", "Suzuka International Racing Course": "Japanese Grand Prix",
}
SPRINT_SESSIONS = ("Sprint Qualifying", "Sprint Race", "Feature Qualifying", "Feature Race")

#: A round by its division and its number.
type Of = tuple[str, int]


@dataclass(frozen=True)
class Round:
    """A round of a division, as it stands."""

    division: str
    number: int
    track: Track
    format: str
    start: datetime
    called_off: bool = False

    @property
    def tier(self) -> int:
        return DIVISIONS.index(self.division) + 1

    @property
    def grand_prix(self) -> str:
        return GRANDS_PRIX[self.track.name]

    @property
    def sessions(self) -> tuple[str, ...]:
        return SPRINT_SESSIONS if self.format == "Sprint" else ("Qualifying", "Race")

    @property
    def of(self) -> Of:
        return self.division, self.number

    @property
    def called(self) -> str:
        return f"round {self.number} ({self.division})"

    @property
    def titled(self) -> str:
        return f"Round {self.number} ({self.track.name})"

    @property
    def lines(self) -> tuple[str, str]:
        """What the log says of a step of it."""
        return f"division: {self.division}", f"round: {self.number}"

    @property
    def flag(self) -> Lacking:
        return Counter([("flag", self.track.country)])

    @property
    def is_mystery(self) -> bool:
        return self.track is MYSTERY

    def here(self, what: str) -> str:
        """The name of the division's channel for *what*."""
        return f"d{self.tier}-{what}"

    def results_channel(self) -> str:
        return f"s1-division-{self.tier}-r{self.number}-results"

    def but(self, **changes: object) -> Round:
        """This round with *changes* to it."""
        return replace(self, **changes)  # type: ignore[arg-type]


def _of_the_fixture(division: str, hour: int, *formats: str) -> tuple[Round, ...]:
    """The rounds of *division* as the base has them, a week apart."""
    first = datetime(2035, 3, 1, hour, tzinfo=UTC)
    return tuple(
        Round(division, number, track, format_, first + timedelta(weeks=number - 1))
        for number, (track, format_) in enumerate(zip(ROUNDS[division], formats, strict=True), start=1)
    )


#: The rounds of each division as the base has them.
CALENDAR = {
    "Division 1": _of_the_fixture("Division 1", 20, "Normal", "Sprint", "Mystery"),
    "Division 2": _of_the_fixture("Division 2", 21, "Normal", "Sprint", "Normal"),
}


@dataclass(frozen=True)
class Decided:
    """What was decided of a driver in a session, from the step it was approved at."""

    step: int
    of: Of
    session: str
    driver: str
    #: What was asked for, as it was typed, and what the picture's column shows of it.
    value: str
    column: str
    #: What a verdict says of it.
    says: str
    description: str
    justification: str
    #: The driver's time with it, or what stands in its place, where it changes that.
    time: str = ""
    on_appeal: bool = False


@dataclass(frozen=True)
class Points:
    """What a points configuration scores, by place, and for the fastest lap of a race that is no sprint, where its
    holder finishes among the first *fastest_lap_places*."""

    qualifying: tuple[int, ...]
    sprint: tuple[int, ...]
    race: tuple[int, ...]
    fastest_lap: int
    fastest_lap_places: int


STANDARD = Points((3, 2, 1), tuple(range(10, 0, -1)), (30, 27, 24, 21, 18, 15, 13, 11, 9, 7, 5, 4, 3, 2, 1), 2, 15)


@dataclass(frozen=True)
class Story:
    """What happens in the season of a spec. A thing that takes effect *from* a step is there once that step is over."""

    #: The rounds of a division, from each step that changed any of them.
    rounds: tuple[tuple[int, str, tuple[Round, ...]], ...] = tuple((0, *each) for each in CALENDAR.items())
    #: Every paste of results or of answers, by its number.
    pastes: Mapping[int, str] = field(default_factory=dict)
    #: The answers to a round's check-in call.
    answers: tuple[tuple[int, Of, str], ...] = ()
    #: Who changed seats after the base was built: the step, the driver, the division, and the team they went to, or None
    #: for a driver who was left without a seat.
    seat_changes: tuple[tuple[int, str, str, str | None], ...] = ()
    #: What each session of each round was entered with: at which steps, and the number of the paste.
    raced: Mapping[Of, Mapping[str, tuple[tuple[int, int], ...]]] = field(default_factory=dict)
    #: What an amendment put in place of a session's results, and from which step the league sees it.
    amended: Mapping[tuple[Of, str], tuple[tuple[int, int], ...]] = field(default_factory=dict)
    decided: tuple[Decided, ...] = ()
    #: What the season scores by.
    points: tuple[tuple[int, Points], ...] = ((0, STANDARD),)
    #: What each driver was charged for a round of a division, by the step its reports were approved at. Whoever is not
    #: named was charged nothing.
    charged: tuple[tuple[int, str, Mapping[str, int]], ...] = ()
    #: The reserves who were placed into a seat, and so have a row on the attendance sheet from then on.
    placed: tuple[tuple[int, str, tuple[str, ...]], ...] = ()
    #: The attendance limit in force, by the step that set it, as the plate of a sheet has it.
    limits: tuple[tuple[int, str, int], ...] = ()
    #: Who a sanction was carried out on, by the step, and what the sheets of the division say of it from then on.
    sanctions: tuple[tuple[int, str, str, str], ...] = ()

    def rounds_of(self, division: str, step: int) -> tuple[Round, ...]:
        """The rounds of *division*, in order, once *step* is over."""
        return next(rounds for at, where, rounds in reversed(self.rounds) if at <= step and where == division)

    def round(self, division: str, number: int, step: int) -> Round:
        """Round *number* of *division* once *step* is over."""
        return self.rounds_of(division, step)[number - 1]

    def flags(self, division: str, step: int) -> Lacking:
        """The flags of the rounds of *division*, as the heads of a table draw them."""
        found: Lacking = Counter()
        for each in self.rounds_of(division, step):
            found += each.flag
        return found

    def seats(self, division: str, step: int) -> dict[str, str | None]:
        """The team of every driver placed in *division*, by its shorthand, once *step* is over, or None for one who
        holds no seat there any more. In the order the bot lists them, team by team."""
        held: dict[str, str | None] = {each.name: each.team for each in DRIVERS if each.division == division}
        for at, name, where, team in self.seat_changes:
            if at <= step and where == division:
                held.pop(name, None)
                held[name] = team
        order = [*(team.shorthand for team in TEAMS), RESERVE.shorthand, None]
        return dict(sorted(held.items(), key=lambda each: order.index(each[1])))

    def scoring(self, step: int) -> Points:
        return next(points for at, points in reversed(self.points) if at <= step)

    def attendance_of(self, division: str, name: str, step: int) -> int:
        """The attendance points of the driver *name* in *division* once *step* is over."""
        return sum(charged.get(name, 0) for at, where, charged in self.charged if at <= step and where == division)
