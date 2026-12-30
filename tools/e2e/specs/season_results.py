"""The results of the season of `tests/e2e/08-full-season.md`: what each session of each round holds once a step is
over, what it scores, and the championship that follows.

It is worked out here, from what the spec pastes and decides and by the rules the spec gives, and never by the bot's own
code. The totals and the orders the spec writes out are in `full_season_tables.py` besides, and `faults_of_the_tables`
holds the two against each other before a run begins.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from .fixture import DRIVERS, RESERVE, TEAMS, full_name
from .full_season_tables import AMENDED, DECIDED, FROM_WITHIN, PASTES, RACED, STANDINGS

#: What the Standard configuration scores, by place, and the fastest lap of a race that is no sprint, where its holder
#: finishes among those who score.
QUALIFYING_POINTS = (3, 2, 1)
SPRINT_POINTS = tuple(range(10, 0, -1))
RACE_POINTS = (30, 27, 24, 21, 18, 15, 13, 11, 9, 7, 5, 4, 3, 2, 1)
FASTEST_LAP_POINTS = 2

#: What stands in place of the time of a driver who did not finish.
OUT = ("DNF", "DNS", "DSQ")
NONE = "—"


@dataclass(frozen=True)
class Classified:
    """A driver's line in the results of a session."""

    name: str
    #: The team raced for, by its shorthand.
    team: str
    #: A race's total time or gap; a qualifying's best lap; or what stands in the place of either.
    time: str
    #: A race's best lap; a qualifying's gap. Empty where there is none.
    other: str
    #: A qualifying's tyre; the seconds the game took in a race.
    more: str
    #: What the stewards decided after the race, and on appeal.
    penalty: str = NONE
    appeal: str = NONE
    points: int = 0
    #: Whether the points hold those for the fastest lap.
    bonus: bool = False

    @property
    def finished(self) -> bool:
        return self.time not in OUT


def is_race(session: str) -> bool:
    return session.endswith("Race")


def name_of(mention: str) -> str:
    return next(each.name for each in DRIVERS if f"<@{each.id}>" == mention)


def classified(paste: str, session: str) -> list[Classified]:
    """The results that *paste* gives for *session*, not scored yet."""
    rows = []
    for line in paste.split("\n"):
        _place, mention, team, *rest = line.split(", ")
        cells = ["" if each == "N/A" else each for each in rest]
        if is_race(session):
            time, other, more = cells
        else:
            more, time, other = cells
        rows.append(Classified(name_of(mention), team, time, other, more))
    return rows


def scored(rows: Iterable[Classified], session: str) -> list[Classified]:
    """*rows*, in the order they finished, with the points each place of *session* takes."""
    rows = list(rows)
    places = QUALIFYING_POINTS if not is_race(session) else SPRINT_POINTS if session == "Sprint Race" else RACE_POINTS
    fastest = holder_of_the_fastest_lap(rows) if session in ("Race", "Feature Race") else None
    done = []
    for at, row in enumerate(rows):
        points = places[at] if at < len(places) and row.finished else 0
        bonus = bool(points) and fastest is not None and row.name == fastest.name
        done.append(replace(row, points=points + (FASTEST_LAP_POINTS if bonus else 0), bonus=bonus))
    return done


def holder_of_the_fastest_lap(rows: Iterable[Classified]) -> Classified | None:
    laps = [row for row in rows if re.fullmatch(r"\d+:\d\d\.\d{3}", row.other)]
    return min(laps, key=lambda row: row.other, default=None)


def seconds(gap: str) -> float:
    """A gap or a time in seconds, or more than any where it is neither."""
    held = re.fullmatch(r"\+?(?:(?:(\d+):)?(\d+):)?(\d+\.\d{3})", gap)
    return int(held[1] or 0) * 3600 + int(held[2] or 0) * 60 + float(held[3]) if held else float("inf")


def _in_order(rows: Sequence[Classified], session: str) -> list[Classified]:
    """*rows* sorted anew after a decision: those with a time by it, then the others as they stood, and last whoever
    the stewards disqualified."""
    def key(at_and_row: tuple[int, Classified]) -> tuple[bool, float, int]:
        at, row = at_and_row
        # The first of a race has its whole time where the others have gaps to it.
        time = 0.0 if at == 0 and is_race(session) else seconds(row.time)
        return row.penalty == "DSQ", time, at
    return [row for _at, row in sorted(enumerate(rows), key=key)]


type Of = tuple[str, int]


def results(of: Of, step: int) -> dict[str, list[Classified]]:
    """The results of each session of the round *of*, a division and a number, once *step* is over: of every session
    entered by then, by its name, as it stands."""
    held = {}
    for session, entered in RACED[of].items():
        pastes = [paste for at, paste in entered if at <= step]
        amended = [paste for at, paste in AMENDED.get((of, session), ()) if at <= step]
        if not pastes:
            continue
        rows = classified(PASTES[(amended or pastes)[-1]], session)
        decisions = [each for each in DECIDED if each.of == of and each.session == session and each.step <= step]
        for each in decisions:
            changes = {"time": each.time} if each.time else {}
            changes["appeal" if each.on_appeal else "penalty"] = each.column
            if each.time == "DSQ":
                changes["other"] = ""
            rows = [replace(row, **changes) if row.name == each.driver else row for row in rows]
        held[session] = scored(_in_order(rows, session) if decisions else rows, session)
    return held


# ── The championship ──────────────────────────────────────────────────────

@dataclass(frozen=True)
class Standing:
    """A line of a championship: a driver by name, or a team by its shorthand."""

    name: str
    points: int


def championship(division: str, up_to: int, step: int, *, seats: Mapping[str, str | None], teams: bool = False) -> list[Standing]:
    """The drivers' championship of *division* after round *up_to*, or its *teams*', as it stands once *step* is over.
    *seats* are the teams its drivers hold a seat in when it is drawn.

    The order is by points, then by the most wins in a feature race, second places and so on, then by who was first to
    the best place in which two differ. Drivers still level go by whether they raced at all, and then by team, those
    in Reserve and those with no seat last, and by name."""
    points: Counter[str] = Counter()
    finishes: dict[str, list[tuple[int, int]]] = defaultdict(list)
    raced = set()
    for number in range(1, up_to + 1):
        for session, rows in results((division, number), step).items():
            for place, row in enumerate(rows, start=1):
                whose = row.team if teams else row.name
                points[whose] += row.points
                raced.add(whose)
                if session in ("Race", "Feature Race") and row.finished:
                    finishes[whose].append((place, number))
    if teams:
        in_it = [team.shorthand for team in TEAMS]
    else:
        in_it = [name for name, seat in seats.items() if name in raced or seat != RESERVE.shorthand]

    def key(whose: str) -> tuple[object, ...]:
        places = range(1, 31)
        most = [-sum(place == at for place, _number in finishes[whose]) for at in places]
        first = [min((number for place, number in finishes[whose] if place == at), default=99) for at in places]
        seat = whose if teams else seats[whose]
        rank = 2 if seat is None else 1 if seat == RESERVE.shorthand else 0
        return -points[whose], most, first, whose not in raced, rank, full_name(seat) if seat else "", whose
    return [Standing(whose, points[whose]) for whose in sorted(in_it, key=key)]


def faults_of_the_tables(seats: Mapping[tuple[str, int], Mapping[str, str | None]]) -> list[str]:
    """Where the totals the spec writes out are not those that its own pastes and decisions come to. *seats* are who
    sits where in a division once a step is over."""
    wrong = []
    for (step, division, up_to, teams), told in STANDINGS.items():
        came = [(each.name, each.points) for each in championship(
            division, up_to, step, seats=seats[division, step], teams=teams,
        )]
        want = [(name, points) for name, points in told]
        within = (step, division, up_to, teams) in FROM_WITHIN
        first = [name for name, _points in came].index(want[0][0]) if within else 0
        if came[first:first + len(want)] != want:
            wrong.append(f"The spec's totals of step {step}, {division}: {want}, and by its own results {came}")
    return wrong
