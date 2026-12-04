"""Committed and uncommitted placements (issue #220).

A placement made with `/driver assign` for a driver holding no confirmed seat is uncommitted: it
stands outside the championship, granting no role and posting no lineup, until placements are
confirmed. Mid-season, a driver who holds a confirmed seat may be given a further seat in a
division where they hold none, confirmed at once (#724): its save writes it committed and names
the roles to give and the lineup to post, as a move's does. Unassign is kept to uncommitted
drivers mid-season, a committed one being moved or released instead. A placement written without
saying takes the default its season implies.

Both commands are changes on the league's lane (#283). Here are their saves, `assign_on` and
`unassign_on`, each on a connection of the test's own and committed once it returns. The roles
given and the lineups posted after a seat confirmed at once are pinned through the queue in
`test_driver_assign.py` and `test_driver_assign_bulk.py`.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.db.database import get_connection
from tests.core.test_placement_assign import (
    DIVISION_ID,
    PROFILE_ID,
    SEASON_ID,
    SERVER_ID,
    _make_db,
    _service,
)


async def _assign(db_path, *, division_id: int = DIVISION_ID, **kwargs) -> dict:
    """Place the driver at Alpha through `assign_on`: `/driver assign`'s save without the change
    around it."""
    async with get_connection(db_path) as db:
        placed = await _service(db_path).assign_on(
            db,
            driver_profile_id=PROFILE_ID,
            division_id=division_id,
            team_name="Alpha",
            season_id=SEASON_ID,
            **kwargs,
        )
        await db.commit()
    return placed


async def _unassign(db_path, **kwargs) -> dict:
    """Take the driver out of Division 1 through `unassign_on`: `/driver unassign`'s save
    without the change around it."""
    async with get_connection(db_path) as db:
        removed = await _service(db_path).unassign_on(
            db,
            driver_profile_id=PROFILE_ID,
            division_id=DIVISION_ID,
            season_id=SEASON_ID,
            **kwargs,
        )
        await db.commit()
    return removed


async def _place(db_path, committed: int | None = None) -> None:
    """Seat the driver in Alpha's first seat of Division 1 and make him Assigned, written
    directly. Where *committed* is None the column is left unsaid, so the season's default
    applies."""
    columns, values = ("", "") if committed is None else (", committed", f", {committed}")
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE team_seats SET driver_profile_id = ? "
            "WHERE team_instance_id = 10 AND seat_number = 1",
            (PROFILE_ID,),
        )
        await db.execute(
            "INSERT INTO driver_season_assignments "
            f"(driver_profile_id, season_id, division_id, team_seat_id{columns}) "
            f"SELECT ?, ?, ?, id{values} FROM team_seats "
            "WHERE team_instance_id = 10 AND seat_number = 1",
            (PROFILE_ID, SEASON_ID, DIVISION_ID),
        )
        await db.execute(
            "UPDATE driver_profiles SET current_state = 'ASSIGNED' WHERE id = ?", (PROFILE_ID,)
        )
        await db.commit()


async def _committed(db_path) -> int:
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT committed FROM driver_season_assignments WHERE driver_profile_id = ?",
            (PROFILE_ID,),
        )
        return (await cursor.fetchone())["committed"]


async def _set_season_status(db_path, status: str) -> None:
    async with get_connection(db_path) as db:
        await db.execute("UPDATE seasons SET status = ? WHERE id = ?", (status, SEASON_ID))
        await db.commit()


# ── Assigning ──────────────────────────────────────────────────────────────────────


async def test_an_assignment_is_saved_unconfirmed_even_in_a_confirmed_season(tmp_path):
    """The fixture's season is active, where a placement written without saying is confirmed.
    `/driver assign`'s save places the driver at Alpha in Division 1 unconfirmed all the same."""
    db_path = await _make_db(tmp_path)

    await _assign(db_path)

    assert await _committed(db_path) == 0


async def test_a_placement_in_a_confirmed_season_defaults_to_committed(tmp_path):
    """A placement written into the active fixture season without saying whether it is
    confirmed, as a test roster's is, is confirmed."""
    db_path = await _make_db(tmp_path)  # the fixture season is ACTIVE

    await _place(db_path)

    assert await _committed(db_path) == 1


async def test_a_placement_in_a_season_in_setup_defaults_to_uncommitted(tmp_path):
    db_path = await _make_db(tmp_path)
    await _set_season_status(db_path, "SETUP")

    await _place(db_path)

    assert await _committed(db_path) == 0


async def test_a_committed_driver_is_refused_where_only_uncommitted_ones_may_be_placed(tmp_path):
    """Mid-season placing: the driver already holds a confirmed seat at Alpha in Division 1, and
    is assigned to Division 2 where only unconfirmed drivers may be placed. The save refuses him,
    saying he already holds a confirmed placement, and places him nowhere new."""
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path)
    await _place(db_path)  # committed, in the ACTIVE fixture season
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (12, ?, 'Division 2', 2, 556)",
            (SEASON_ID,),
        )
        await db.commit()

    with pytest.raises(Refused, match="confirmed placement"):
        await _assign(db_path, division_id=12, uncommitted_only=True)

    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) AS n FROM driver_season_assignments")
        assert (await cursor.fetchone())["n"] == 1


#: Division 2, its role, and its team Beta with Beta's role.
_DIVISION_2, _DIVISION_2_ROLE, _BETA_ROLE = 12, 556, 557


async def _add_division_2(db_path) -> None:
    """Division 2 (role 556) beside Division 1, with Beta, a team of two free seats whose role is
    557."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Division 2', 2, ?)",
            (_DIVISION_2, SEASON_ID, _DIVISION_2_ROLE),
        )
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (20, ?, 'Beta', 'Beta Racing', 2, 0)",
            (_DIVISION_2,),
        )
        for seat in (1, 2):
            await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (20, ?)", (seat,)
            )
        await db.execute(
            "INSERT INTO team_role_configs (team_name, role_id, updated_at) "
            "VALUES ('Beta', ?, '2031-03-04T05:06:07+00:00')",
            (_BETA_ROLE,),
        )
        await db.commit()


async def _confirm_at_once(db_path) -> dict:
    """Place the driver at Beta in Division 2 through `assign_on` with *confirmed*, a service
    handed the team-role service: the save of `/driver assign` giving a seated driver a further
    seat."""
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService

    service = PlacementService(db_path, roles=TeamRoleService(db_path))
    async with get_connection(db_path) as db:
        placed = await service.assign_on(
            db, driver_profile_id=PROFILE_ID, division_id=_DIVISION_2, team_name="Beta",
            season_id=SEASON_ID, confirmed=True,
        )
        await db.commit()
    return placed


@pytest.mark.xfail(strict=True, reason="#724: a seat cannot yet be saved confirmed at once")
@pytest.mark.parametrize("test_driver", [False, True], ids=["real-driver", "test-driver"])
async def test_a_seat_given_a_confirmed_driver_is_saved_confirmed_with_its_roles_and_lineup(
    tmp_path, test_driver
):
    """#724. The driver, a real one or one test mode made, holds a confirmed seat at Alpha in
    Division 1; Division 2 (role 556) holds Beta (role 557) with seats free. `/driver assign`'s
    save gives him a seat at Beta in Division 2, confirmed at once. Both his placements are
    confirmed, and he has taken part in Division 2. The save names Division 2's role and Beta's to
    give him, none for a driver test mode made, Division 2's lineup to post, and his account; its
    audit entry is marked confirmed."""
    db_path = await _make_db(tmp_path, is_test_driver=test_driver)
    await _place(db_path)  # committed, in the ACTIVE fixture season
    await _add_division_2(db_path)

    placed = await _confirm_at_once(db_path)

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT division_id, committed FROM driver_season_assignments "
            "WHERE driver_profile_id = ? ORDER BY division_id",
            (PROFILE_ID,),
        )
        assert [(r["division_id"], r["committed"]) for r in await cursor.fetchall()] == [
            (DIVISION_ID, 1), (_DIVISION_2, 1),
        ]
        cursor = await db.execute(
            "SELECT 1 FROM driver_division_memberships WHERE season_id = ? AND division_id = ? "
            "AND driver_profile_id = ?",
            (SEASON_ID, _DIVISION_2, PROFILE_ID),
        )
        assert await cursor.fetchone() is not None
    assert placed["grant"] == ([] if test_driver else [_DIVISION_2_ROLE, _BETA_ROLE])
    assert placed["lineups"] == [_DIVISION_2]
    assert str(placed["user_id"]) == "4242"
    assert placed["audit"]["new_value"]["confirmed"] is True


@pytest.mark.xfail(strict=True, reason="#724: a seat cannot yet be saved confirmed at once")
@pytest.mark.parametrize("committed", [None, 0], ids=["never-placed", "placed-unconfirmed"])
async def test_a_seat_confirmed_at_once_is_refused_a_driver_holding_no_confirmed_seat(
    tmp_path, committed
):
    """#724. The driver holds no confirmed seat: he was never placed, or sits at Alpha in Division
    1 unconfirmed. `/driver assign`'s save of a seat at Beta in Division 2 confirmed at once
    refuses him, and places him nowhere new."""
    from leaguebot.framework.models.refusal import Refused

    db_path = await _make_db(tmp_path)
    if committed is not None:
        await _place(db_path, committed=committed)
    await _add_division_2(db_path)

    with pytest.raises(Refused):
        await _confirm_at_once(db_path)

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM driver_season_assignments WHERE division_id = ?",
            (_DIVISION_2,),
        )
        assert (await cursor.fetchone())["n"] == 0


# ── Unassigning ────────────────────────────────────────────────────────────────────


async def test_removing_an_uncommitted_placement_revokes_nothing_and_posts_nothing(tmp_path):
    """The driver sits unconfirmed at Alpha in Division 1. Taking him out names no role to
    take back and no lineup to post."""
    db_path = await _make_db(tmp_path)
    await _place(db_path, committed=0)

    result = await _unassign(db_path)

    assert result["revoke"] == []
    assert result["lineups"] == []


async def test_a_committed_placement_is_refused_where_only_uncommitted_ones_may_be_removed(tmp_path):
    """The driver sits confirmed at Alpha in Division 1. Taking him out where only unconfirmed
    placements may be removed is refused, pointing to `/driver move`, and he stays confirmed."""
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path)
    await _place(db_path)  # committed, in the ACTIVE fixture season

    with pytest.raises(Refused, match="/driver move"):
        await _unassign(db_path, uncommitted_only=True)

    assert await _committed(db_path) == 1


# ── The commands ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "command, stage_name",
    [
        pytest.param(command, stage_name, id=f"{stage_name}-{command}")
        for stage_name in ("CONFIGURATION", "SIGNUPS", "ONGOING", "PENDING_COMPLETION")
        for command in ("assign", "unassign")
        # Mid-season `/driver assign` gives a seated driver a further seat (#724).
        if (command, stage_name) != ("assign", "ONGOING")
    ],
)
async def test_the_placement_commands_are_refused_outside_the_placing_stages(command, stage_name):
    """The season is in Configuration, Signups, Ongoing or Pending completion. `/driver assign`
    (Ongoing aside, where a seated driver may be given a further seat) and `/driver unassign` are
    refused at once, saying they are available only while the season is in placements, and
    nothing is asked of the queue."""
    from types import SimpleNamespace

    from leaguebot.core.cogs.driver_cog import DriverCog
    from leaguebot.core.models.season import SeasonStage
    from tests.support.undecorate import undecorate

    cog = DriverCog.__new__(DriverCog)
    cog.bot = MagicMock()
    # Any account names the driver (issue #243); these tests name the current one.
    cog.bot.driver_service.current_account = AsyncMock(side_effect=lambda a: str(a))
    cog.bot.season_service.get_setup_or_active_season = AsyncMock(
        return_value=SimpleNamespace(id=1, stage=SeasonStage(stage_name))
    )
    interaction = MagicMock()
    interaction.guild_id = SERVER_ID
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    args = (MagicMock(), "Division 1", "Alpha") if command == "assign" else (MagicMock(), "Division 1")
    await undecorate(getattr(DriverCog, command))(cog, interaction, *args)

    assert "available only while the season is in placements" in (
        interaction.followup.send.await_args.args[0]
    )
    assert cog.bot.change_queue.method_calls == []

