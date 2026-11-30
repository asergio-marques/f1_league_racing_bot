"""Who set the fastest lap: the comparison, held in one place.

It lives in ``utils`` rather than in the standings service because the table formatter, a
util, needs it too and may not import a service.

``fastest_lap_setter`` is the comparison itself: the lowest parsed lap time over the rows it
is given. ``fastest_lap_holder_id`` is **scoring's** rule, which feeds the bonus: the stored
``FL:`` override if there is one, else the lowest lap over every row, a disqualified driver's
included, so a disqualification forfeits the bonus rather than passing it on.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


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
