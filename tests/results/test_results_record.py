"""What an amendment changed in a round's results, driver by driver, in the words of its log line
(#1149): `results/services/submission/results_record.py`'s `changed_lines`.

It compares two records of the same sessions, each as `round_record_on` gives them: a list of
sessions, each with its `session_type`, its `status` and its `drivers`, the rows of its results
whole. A driver's position, time and points are always given; the team, the tyre, the fastest lap
and the three penalties only where they changed. The drivers swapped, added, left out and renamed
by a change of account are pinned through the amendment itself, in
`test_amendment_stage_changes.py`.
"""
from __future__ import annotations

from typing import Any

import pytest

LIAM, MARCO, NOAH = 101, 102, 103
ECHO, DELTA = 3001, 3002
NAMED = {LIAM: "<@101> (Liam Lavoie)", MARCO: "<@102>", NOAH: "<@103>"}
TEAMS = {ECHO: "Echo Racing", DELTA: "Delta Dynamics"}

_NOT_BUILT = pytest.mark.xfail(
    strict=True, reason="#1149: the results an amendment changed are not worked out",
)


def _raced(driver: int, position: int, points: int, **row: Any) -> dict[str, Any]:
    """A row of the race's results: *driver* in Echo Racing, an hour's race, nothing carried."""
    return {
        "driver_user_id": driver, "team_instance_id": ECHO, "finishing_position": position,
        "outcome": "CLASSIFIED", "base_time_ms": 3_600_000, "laps_behind": None,
        "ingame_time_penalties_ms": 0, "postrace_time_penalties_ms": 0,
        "appeal_time_penalties_ms": 0, "fastest_lap": "1:20.000", "fastest_lap_bonus": 0,
        "points_awarded": points, **row,
    }


def _qualified(driver: int, position: int, points: int, **row: Any) -> dict[str, Any]:
    """A row of the qualifying's results: *driver* in Echo Racing, on the soft tyre."""
    return {
        "driver_user_id": driver, "team_instance_id": ECHO, "finishing_position": position,
        "outcome": "CLASSIFIED", "tyre": "Soft", "best_lap": "1:19.000", "points_awarded": points,
        **row,
    }


def _changed(session_type: str, before: list[dict[str, Any]],
             after: list[dict[str, Any]]) -> list[str]:
    """The lines naming a driver, of what changed between *before* and *after* in the one session
    of a normal round, nobody having changed account."""
    from leaguebot.results.services.submission.results_record import changed_lines

    lines = changed_lines(
        [{"session_type": session_type, "status": "ACTIVE", "drivers": before}],
        [{"session_type": session_type, "status": "ACTIVE", "drivers": after}],
        {}, NAMED, TEAMS, is_sprint=False,
    )
    return [line.strip() for line in lines if line.strip().startswith("<@")]


@_NOT_BUILT
def test_a_race_s_changed_results_give_the_other_fields_only_where_they_changed():
    """Liam won in an hour for Echo Racing, on 25 points and 1 more for the race's fastest lap, of
    1:20.000, and nothing carried; the amended race puts him second for Delta Dynamics, on 18
    points alone, with a lap of 1:21.000, 5 seconds given in the game, 10 after the race and 3
    taken back on appeal. His line gives 26 points before, the fastest lap's included as in the
    posted results [RES-OUT-004], and each of the five before and after, his time counting all
    three. Marco finished a lap down and now did not finish: his line gives his position, "+1 Lap"
    and "DNF", and his points, and nothing else. Noah's fastest lap alone was corrected: his line
    gives it beside a position, time and point that stand."""
    assert _changed(
        "FEATURE_RACE",
        [
            _raced(LIAM, 1, 25, fastest_lap_bonus=1),
            _raced(MARCO, 2, 18, base_time_ms=None, laps_behind=1),
            _raced(NOAH, 15, 1, base_time_ms=None, laps_behind=2),
        ],
        [
            _raced(LIAM, 2, 18, team_instance_id=DELTA, fastest_lap="1:21.000",
                   ingame_time_penalties_ms=5000, postrace_time_penalties_ms=10_000,
                   appeal_time_penalties_ms=-3000),
            _raced(MARCO, 4, 0, outcome="DNF", base_time_ms=None),
            _raced(NOAH, 15, 1, base_time_ms=None, laps_behind=2, fastest_lap="1:19.500"),
        ],
    ) == [
        "<@101> (Liam Lavoie): P1, 1:00:00.000, 26 points, team Echo Racing, "
        "fastest lap 1:20.000, in-game penalties 0s, post-race penalties 0s, "
        "appeal penalties 0s → P2, 1:00:12.000, 18 points, team Delta Dynamics, "
        "fastest lap 1:21.000, in-game penalties +5s, post-race penalties +10s, "
        "appeal penalties -3s",
        "<@102>: P2, +1 Lap, 18 points → P4, DNF, 0 points",
        "<@103>: P15, +2 Laps, 1 point, fastest lap 1:20.000 → "
        "P15, +2 Laps, 1 point, fastest lap 1:19.500",
    ]


@_NOT_BUILT
def test_a_qualifying_s_changed_results_give_the_tyre_only_where_it_changed():
    """Liam took pole in 1:19.000 on the soft tyre and Marco was second in 1:19.500. The amended
    qualifying puts Marco first in 1:18.900 on the same tyre and Liam second in 1:19.000 on the
    medium; Noah, third in both, is not listed. Liam's line gives the tyre before and after, and
    Marco's his position, lap and points alone."""
    assert _changed(
        "FEATURE_QUALIFYING",
        [_qualified(LIAM, 1, 3), _qualified(MARCO, 2, 0, best_lap="1:19.500"),
         _qualified(NOAH, 3, 0, best_lap="1:20.000")],
        [_qualified(MARCO, 1, 3, best_lap="1:18.900"), _qualified(LIAM, 2, 0, tyre="Medium"),
         _qualified(NOAH, 3, 0, best_lap="1:20.000")],
    ) == [
        "<@101> (Liam Lavoie): P1, 1:19.000, 3 points, tyre Soft → "
        "P2, 1:19.000, 0 points, tyre Medium",
        "<@102>: P2, 1:19.500, 0 points → P1, 1:18.900, 3 points",
    ]
