"""Attendance's refusal of a season's confirmation: auto-reserve on with no Reserve role (#746).

Auto-reserve moves a driver with too many attendance points into the Reserve team. A Reserve team
with no role means the league runs without reserves, so there is nowhere to move them, and the
season is refused at each of its confirmations until the league takes one of the two ways out:
switching auto-reserve off, or giving the Reserve team a role. The refusal is read through the hook
core asks each module's refusals by, as attendance's wiring signs it up.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.services.seasons.confirmation_refusals import Confirmation, read_refusals
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.framework.utils.hooks import AwaitedHook
from tests.support.switches import answer_switch
from tests.support.teams import reserve_team_has_a_role

SEASON_ID = 1


async def _refusals(tmp_path, confirmation, *, attendance=True, threshold=5, role=False):
    """What attendance refuses *confirmation* on, its switch *attendance*, auto-reserve at
    *threshold* points (None: off) and the Reserve team holding a role where *role*."""
    from leaguebot.attendance.wiring import sign_up_to_confirmation_refused

    db_path = str(tmp_path / "confirmation.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO attendance_config (id, module_enabled, autoreserve_threshold) "
            "VALUES (1, ?, ?)", (int(attendance), threshold),
        )
        await db.commit()
    if role:
        await reserve_team_has_a_role(db_path)
    modules = MagicMock()
    answer_switch(modules, "attendance", attendance)
    bot = SimpleNamespace(
        db_path=db_path, module_service=modules, attendance_service=AttendanceService(db_path),
        team_role_service=TeamRoleService(db_path), confirmation_refused=AwaitedHook(),
    )
    sign_up_to_confirmation_refused(bot)
    return await read_refusals(bot.confirmation_refused, SEASON_ID, confirmation)


@pytest.mark.xfail(strict=True, reason="#746: attendance refuses no confirmation yet")
@pytest.mark.parametrize("confirmation", list(Confirmation), ids=lambda each: each.value)
async def test_auto_reserve_with_no_reserve_role_refuses_every_confirmation(tmp_path, confirmation):
    """Attendance is on, auto-reserve is set at 5 points and the Reserve team has no role. The
    placements review, the approval and the configuration's confirmation are each refused, once,
    naming both ways out: `/attendance config autoreserve 0` and `/team modify team:Reserve`. The
    approval's refusal also carries the line it is logged beneath."""
    [refusal] = await _refusals(tmp_path, confirmation)

    assert "/attendance config autoreserve 0" in refusal.message
    assert "/team modify team:Reserve" in refusal.message
    if confirmation is Confirmation.APPROVAL:
        assert refusal.message.startswith("❌ Season cannot be approved — ")
        assert refusal.reason


@pytest.mark.xfail(strict=True, reason="#746: attendance signs up to no confirmation yet")
@pytest.mark.parametrize("confirmation", list(Confirmation), ids=lambda each: each.value)
@pytest.mark.parametrize(
    "standing",
    [
        pytest.param({"attendance": False}, id="attendance-off"),
        pytest.param({"threshold": None}, id="auto-reserve-off"),
        pytest.param({"role": True}, id="a-role-held"),
    ],
)
async def test_attendance_refuses_no_confirmation_otherwise(tmp_path, standing, confirmation):
    """As above, but attendance is off, or auto-reserve is off, or the Reserve team has a role:
    attendance refuses none of the three confirmations."""
    assert await _refusals(tmp_path, confirmation, **standing) == []
