"""Who set the fastest lap: the comparison, held in one place.

It lives in ``utils`` rather than in the standings service because the table formatter, a
util, needs it too and may not import a service.

``fastest_lap_setter`` is the comparison itself: the lowest parsed lap time over the rows it
is given. ``fastest_lap_holder_id`` is **scoring's** rule, which feeds the bonus: the stored
``FL:`` override if there is one, else the lowest lap over every row, a disqualified driver's
included, so a disqualification forfeits the bonus rather than passing it on.
``track_fastest_lap_holder_id`` is **the posted results'** rule: it passes over the rows of
a disqualified driver and a non-starter, so the next fastest lap is named.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from leaguebot.results.models.session_result import OutcomeModifier


class LapRow(Protocol):
    """What the comparison reads of a row."""

    driver_user_id: int
    fastest_lap: str | None


def fastest_lap_setter(rows: Sequence[LapRow]) -> int | None:
    """Return the driver_user_id of the driver who set the fastest lap, or None.

    Compares the raw ``fastest_lap`` string values, which are in M:SS.mmm or
    SS.mmm or H:MM:SS.mmm format. Lower parsed time wins.
    """
    def _to_ms(t: str) -> float:
        """Parse a lap-time string to total milliseconds; return infinity on failure."""
        try:
            parts = t.split(":")
            if len(parts) == 2:
                mins = float(parts[0])
                secs_ms = float(parts[1])
                return mins * 60_000 + secs_ms * 1_000
            elif len(parts) == 3:
                # H:MM:SS.mmm
                hours = float(parts[0])
                mins = float(parts[1])
                secs_ms = float(parts[2])
                return hours * 3_600_000 + mins * 60_000 + secs_ms * 1_000
            else:
                return float(t) * 1_000
        except (ValueError, IndexError):
            return float("inf")

    best_ms = float("inf")
    best_driver: int | None = None

    for row in rows:
        if row.fastest_lap and row.fastest_lap.upper() not in {"N/A", "DNS", "DNF", "DSQ"}:
            t = _to_ms(row.fastest_lap)
            if t < best_ms:
                best_ms = t
                best_driver = row.driver_user_id

    return best_driver


def fastest_lap_holder_id(rows: Sequence[LapRow], override: int | None) -> int | None:
    """Scoring's holder: the override, else the lowest lap over every row."""
    if override is not None:
        return override
    return fastest_lap_setter(rows)


class TrackLapRow(LapRow, Protocol):
    """What the picture's rule reads of a row: the lap and whether the entry took part."""

    outcome: OutcomeModifier


def track_fastest_lap_holder_id(rows: Sequence[TrackLapRow], override: int | None) -> int | None:
    """The picture's holder: who set the fastest lap, whether or not it scored the bonus.

    A retirement counts, as the results spec's posted-results rule has it. A disqualified
    driver and a non-starter are passed over for the next fastest, so the posted results never
    name a lap that was struck out. The ``FL:`` override is followed where it names a row that
    remains, and falls through to the lowest lap where it names a passed-over one. A tie goes
    to the earlier row, so the caller orders ``rows`` by classification.

    This is not scoring's rule: :func:`fastest_lap_holder_id` compares every row, so the
    bonus stays forfeit after a disqualification. That the two compare different rows is
    deliberate, and pinned by the disqualified-driver case in
    ``tests/results/test_results_formatter.py`` for the holder and by
    ``test_a_disqualified_drivers_lowest_lap_does_not_pass_the_bonus_on`` in
    ``tests/results/test_fastest_lap_detection.py`` for the bonus.
    """
    running = [row for row in rows if row.outcome not in (OutcomeModifier.DSQ, OutcomeModifier.DNS)]
    if override is not None and any(row.driver_user_id == override for row in running):
        return override
    return fastest_lap_setter(running)
