"""Who set the fastest lap: the comparison, held in one place.

It lives in ``utils`` rather than in the standings service because the table formatter, a
util, needs it too and may not import a service.

``fastest_lap_sharers`` is the comparison itself: the drivers who share the lowest parsed lap
time, which a paste's refusal names. ``fastest_lap_setter`` reads the one holder from it. ``fastest_lap_holder_id`` is **scoring's** rule, which feeds the bonus: the stored
``FL:`` override if there is one, else the lowest lap over every row, a disqualified driver's
included, so a disqualification forfeits the bonus rather than passing it on.
``track_fastest_lap_holder_id`` is **the posted results'** rule: it passes over the rows of
a disqualified driver and a non-starter, so the next fastest lap is named.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol

from leaguebot.core.utils.input_validator import parse_time
from leaguebot.results.models.session_result import OutcomeModifier


class LapRow(Protocol):
    """What the comparison reads of a row."""

    driver_user_id: int
    fastest_lap: str | None


def has_recorded_lap(lap: str | None) -> bool:
    """Whether *lap* is a recorded fastest lap: a time the paste's own reader reads.

    The comparison below counts a row exactly where this holds. A missing cell, ``N/A``, a
    retirement literal or anything else that reader refuses is no recorded lap.
    """
    return parse_time(lap) is not None


def fastest_lap_sharers(laps: Iterable[tuple[int, str | None]]) -> dict[int, str]:
    """The drivers who share the lowest recorded lap, each with that lap as written.

    *laps* are (driver, Fastest Lap) pairs, each lap read by the paste's own time reader
    (:func:`leaguebot.core.utils.input_validator.parse_time`); a cell it cannot read is no lap.
    A driver is given once, however many pairs carry the lap, in the order first seen. Empty
    where no lap was recorded.
    """
    best_ms: int | None = None
    sharers: dict[int, str] = {}
    for driver_user_id, lap in laps:
        t = parse_time(lap)
        if lap is None or t is None:
            continue
        if best_ms is None or t < best_ms:
            best_ms = t
            sharers = {driver_user_id: lap}
        elif t == best_ms:
            sharers.setdefault(driver_user_id, lap)
    return sharers


def fastest_lap_setter(rows: Sequence[LapRow]) -> int | None:
    """Return the driver_user_id of the driver who set the fastest lap, or None.

    Compares the raw ``fastest_lap`` strings (:func:`fastest_lap_sharers`).
    Lower time wins, and a tie goes to the earlier row. **The caller gives the rows in the order
    they were submitted**, which runs from 1st to last, so a shared lap goes to the driver placed
    highest [RES-PAS-054]. Ordered by the positions held now, a penalty would hand the lap to
    another driver, and no sanction changes who holds it [RES-SCO-016].
    """
    sharers = fastest_lap_sharers((row.driver_user_id, row.fastest_lap) for row in rows)
    return next(iter(sharers), None)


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

    A retirement counts, as [RES-OUT-005] has it. A disqualified
    driver and a non-starter are passed over for the next fastest, so the posted results never
    name a lap that was struck out. The ``FL:`` override is followed where it names a row that
    remains, and falls through to the lowest lap where it names a passed-over one. A tie goes
    to the earlier row, *rows* being in the order submitted (:func:`fastest_lap_setter`).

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
