"""Attendance's share of what the image module's previews draw
(the protocol is `image/services/preview/preview_sources.py`).

Built once by the entry point, which joins it with results' share and attaches the whole as
`bot.preview_sources`. It hands over two things. The check-in's deadline: it reads the lead
times as `windows_on` has them (the stored row's, or the schema's own column defaults where none
is stored, writing nothing) and works the deadline out with `derive_checkin_deadline`, so the
preview draws the deadline a real call draws and holds no arithmetic of its own. It answers
whether the module is on or off: a manager previewing the call before switching the module on
sees the deadline the league configured. And the order of the attendance sheet's rows, by
`after_round_order`, the order the textual sheet after a round lists its drivers in, so that the
preview draws rows in an order attendance owns and the image module works out none. And the
sanctions its rule owes a sheet's totals: whether a round sanctions anyone at all
(`sanctions_judged_at`: never at a division's last round, nor after a cancelled one) and whom
`sanction_owed` names at the totals handed it, so that a preview marks no driver sacked by a
rule of its own. And the cases a round is scored by, with the points `_net_points` gives each at
the league's penalties (`attendance_cases`, whether or not the module is on), and its scoring of
the cases a preview chose, into each cell and running total (`attendance_scored`): both read the
penalties through `penalties_on`, the defaults standing where the league's let no round confer a
point. The sanctions read nothing.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime

from leaguebot.attendance.models.attendance import NO_ANSWER, CheckInAnswer, PardonType
from leaguebot.attendance.services.check_in.attendance_config_service import (
    derive_checkin_deadline,
    windows_on,
)
from leaguebot.attendance.services.sanctions.attendance_sanctions import (
    sanction_owed,
    sanctions_judged_at,
)
from leaguebot.attendance.services.scoring import attendance_scoring
from leaguebot.attendance.services.settings.penalties import default_penalties_on, penalties_on
from leaguebot.attendance.services.sheet.attendance_sheet import after_round_order
from leaguebot.framework.db.database import get_connection


@dataclass(frozen=True)
class PreviewCheckIn:
    """One way a driver's round can go, and the points attendance's rule gives it (`key` names it).

    *rsvp*, *attended*, *pardons* and *allocated_reserve* are what `_net_points` is asked,
    *points* its answer. *pardoned* says a pardon waived what the round owed, and *distributed*
    that the driver was sent in as a reserve for the round."""

    key: str
    rsvp: str
    attended: bool
    pardons: frozenset[str]
    allocated_reserve: bool
    points: int
    pardoned: bool
    distributed: bool


def preview_cases(penalties: tuple[int, int, int]) -> tuple[PreviewCheckIn, ...]:
    """The ways a round can go for a driver, each scored by `_net_points` at *penalties* (no-RSVP,
    absent, no-show): the rule is attendance's and is called, never restated.

    The pardoned round waives every penalty the round owes: the no-RSVP and absent penalties of a
    driver who did not answer and did not attend, or, where those two are nought, the no-show
    penalty of one who accepted and did not attend. It is offered only where the round would
    otherwise confer points, so that a driver is never drawn pardoned of nothing."""
    no_rsvp, absent, no_show = penalties

    def case(
        key: str, rsvp: str, attended: bool, pardons: frozenset[str] = frozenset(),
        *, reserve: bool = False,
    ) -> PreviewCheckIn:
        points = attendance_scoring._net_points(
            rsvp, attended, set(pardons), penalties, allocated_reserve=reserve
        )
        return PreviewCheckIn(
            key=key, rsvp=rsvp, attended=attended, pardons=pardons, allocated_reserve=reserve,
            points=points, pardoned=bool(pardons), distributed=reserve,
        )

    cases = [
        case("answered_raced", CheckInAnswer.ACCEPTED, True),
        case("no_answer_raced", NO_ANSWER, True),
        case("no_answer_absent", NO_ANSWER, False),
        case("no_show", CheckInAnswer.ACCEPTED, False),
        case("declined_absent", CheckInAnswer.DECLINED, False),
        case("tentative_absent", CheckInAnswer.TENTATIVE, False),
    ]
    if no_rsvp or absent:
        cases.append(case(
            "pardoned", NO_ANSWER, False, frozenset({PardonType.NO_RSVP, PardonType.ABSENT})
        ))
    elif no_show:
        cases.append(case("pardoned", CheckInAnswer.ACCEPTED, False, frozenset({PardonType.NO_SHOW})))
    cases.append(case("reserve_raced", CheckInAnswer.ACCEPTED, True, reserve=True))
    cases.append(case("reserve_no_show", CheckInAnswer.ACCEPTED, False, reserve=True))
    return tuple(cases)


async def _cases_on(db) -> tuple[PreviewCheckIn, ...]:
    """The cases at the league's penalties (`penalties_on`), or at the module's defaults where no
    full-time round of those penalties confers a point: a preview whose penalties confer nothing
    would draw no mark at all, so the owner has it score at the defaults instead ("Fall back to
    defaults"). Reserves are not asked: a reserve owes the no-show penalty alone."""
    cases = preview_cases(await penalties_on(db))
    if any(case.points for case in cases if not case.distributed):
        return cases
    return preview_cases(await default_penalties_on(db))


class AttendancePreviewSources:
    """The check-in's deadline, the attendance sheet's row order and the sanctions its rule owes,
    for the image module's previews."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def check_in_deadline(self, scheduled_at: datetime) -> datetime:
        async with get_connection(self._db_path) as db:
            windows = await windows_on(db)
        return derive_checkin_deadline(scheduled_at, windows.deadline_hours)

    def attendance_sheet_order(
        self,
        totals: Mapping[int, int],
        seats: Mapping[int, tuple[int, str]],
        names: Mapping[int, str],
    ) -> list[int]:
        """The keys of *totals* in the order the textual sheet after a round lists its drivers:
        most points first, drivers level on points by team, then by name (*names*), then by key,
        as the standings' final tiebreak orders them. *seats* maps a driver to ``(team rank,
        team name)``, rank 0 a named team and 1 the reserve team, as `after_round_order` takes
        them; a driver absent from it holds no seat."""
        return after_round_order(totals, seats, names)

    def attendance_sanctions_judged_at(
        self, round_number: int, live_round_numbers: Collection[int]
    ) -> bool:
        """Whether a sanction is judged after the round numbered *round_number*, given the
        numbers of the division's rounds not cancelled: the rule of `sanctions_judged_at`."""
        return sanctions_judged_at(round_number, live_round_numbers)

    def attendance_sanctions(
        self,
        totals: Mapping[int, int],
        reserves: Collection[int],
        *,
        autoreserve_threshold: int | None,
        autosack_threshold: int | None,
        round_number: int,
        live_round_numbers: Collection[int],
    ) -> dict[int, str]:
        """The sanction `sanction_owed` names for each driver of *totals*, by key and the kind's
        value (``"AUTOSACK"`` or ``"AUTORESERVE"``), for a driver in *reserves* as the module
        judges a Reserve-team driver. None where the round numbered *round_number* sanctions
        nobody (`sanctions_judged_at`); a driver owed none is left out."""
        if not sanctions_judged_at(round_number, live_round_numbers):
            return {}
        owed: dict[int, str] = {}
        for key, total in totals.items():
            kind = sanction_owed(
                total,
                reserve=key in reserves,
                autoreserve_threshold=autoreserve_threshold,
                autosack_threshold=autosack_threshold,
            )
            if kind is not None:
                owed[key] = kind.value
        return owed

    async def attendance_cases(self) -> tuple[PreviewCheckIn, ...]:
        """The ways a driver's round can go, each with the points attendance's rule gives it at
        the league's penalties, whether or not the module is on, or at the module's defaults where
        those penalties let no full-time round confer a point (`preview_cases`)."""
        async with get_connection(self._db_path) as db:
            return await _cases_on(db)

    async def attendance_scored(
        self, chosen: Mapping[int, Mapping[int, str]]
    ) -> dict[int, tuple[dict[int, int], dict[int, int]]]:
        """Each driver's chosen cases scored: *chosen* maps a driver to ``{round ordinal: case
        key}``, and the answer to the points each ordinal gave and the running total after it,
        folded in ordinal order through `carried_total`. An ordinal not chosen holds no record."""
        async with get_connection(self._db_path) as db:
            by_key = {case.key: case.points for case in await _cases_on(db)}
        scored: dict[int, tuple[dict[int, int], dict[int, int]]] = {}
        for driver, rounds in chosen.items():
            points: dict[int, int] = {}
            totals: dict[int, int] = {}
            total = 0
            for ordinal in sorted(rounds):
                points[ordinal] = by_key[rounds[ordinal]]
                total = attendance_scoring.carried_total(total, points[ordinal], None)
                totals[ordinal] = total
            scored[driver] = (points, totals)
        return scored
