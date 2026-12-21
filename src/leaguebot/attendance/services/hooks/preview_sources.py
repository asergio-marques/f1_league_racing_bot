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
rule of its own. Both read nothing.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import datetime

from leaguebot.attendance.services.check_in.attendance_config_service import (
    derive_checkin_deadline,
    windows_on,
)
from leaguebot.attendance.services.sanctions.attendance_sanctions import (
    sanction_owed,
    sanctions_judged_at,
)
from leaguebot.attendance.services.sheet.attendance_sheet import after_round_order
from leaguebot.framework.db.database import get_connection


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
