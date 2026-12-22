"""`PlacementService.assign_on` — putting a driver in a seat.

Issue #208. `/driver assign` is a change on the league's lane (#283), and this is its save: the
seat, the assignment and the driver's state written on the connection handed, committed by no one
here, the audit entry left to the change. The capacity and test-mode guards read templates and
the server's flag off the loop, so they run in the change's check rather than here.

**A race team's seats are finite; the reserve team's are not.** An ordinary team has a fixed
number of seats created when the division was seeded, and filling the last one means the next
driver is refused. The reserve team has no such bound — a division can carry as many reserves
as turn up — so when its seats run out the method creates another rather than refusing. The two
branches are near-identical SQL and are tested separately for that reason:
`test_a_full_race_team_refuses_the_next_driver` and
`test_the_reserve_team_makes_another_seat_rather_than_refusing` are the pair.

**Seats are filled in number order.** A driver placed into seat 2 while seat 1 stands empty
would draw a hole in the lineup graphic, which addresses a seat by its ordinal.

**A driver may hold one seat per division, and no more.** The duplicate check names the division
rather than the team, because a manager placing somebody twice has usually forgotten *where*
they already are, not which team.

**Only an Unassigned or Assigned driver may be placed.** Somebody mid-signup, awaiting approval
or already sacked is in a state a seat would contradict, and the refusal quotes the state back
so a manager can see which.
"""
from __future__ import annotations

import os

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.core.models.driver_profile import DriverState
from leaguebot.core.services.drivers.placement_service import PlacementService
from tests.support.teams import reserve_team_has_a_role


SERVER_ID = 11008
SEASON_ID = 1
DIVISION_ID = 11
ACTOR_ID = 77
PROFILE_ID = 101


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


async def _make_db(
    tmp_path,
    *,
    state: str = "UNASSIGNED",
    team_seats: int = 2,
    reserve_seats: int = 1,
    is_test_driver: bool = False,
    reserve_role: bool = True,
) -> str:
    """A division of a race team and a Reserve team, and one driver. The Reserve team holds a
    role unless *reserve_role* is False, the league then running without reserves."""
    db_path = os.path.join(str(tmp_path), "assign.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 900, 100, 101)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', 'ACTIVE')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Division 1', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (10, ?, 'Alpha', 'Alpha', ?, 0)",
            (DIVISION_ID, team_seats),
        )
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (11, ?, 'Reserve', 'Reserve', -1, 1)",
            (DIVISION_ID,),
        )
        for seat in range(1, team_seats + 1):
            await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                "VALUES (10, ?, NULL)",
                (seat,),
            )
        for seat in range(1, reserve_seats + 1):
            await db.execute(
                "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
                "VALUES (11, ?, NULL)",
                (seat,),
            )
        await db.execute(
            "INSERT INTO driver_profiles "
            "(id, discord_user_id, current_state, is_test_driver) "
            "VALUES (?, '4242', ?, ?)",
            (PROFILE_ID, state, int(is_test_driver)),
        )
        await db.commit()
    if reserve_role:
        await reserve_team_has_a_role(db_path)
    return db_path


def _service(db_path: str) -> PlacementService:
    return PlacementService(db_path)  # handed no drawing, it asks no capacity guard


async def _assign(service, *, team: str = "Alpha", profile_id: int = PROFILE_ID) -> dict:
    """Place a driver through `assign_on` on a connection of its own, committed once it returns:
    `/driver assign`'s save without the change around it."""
    async with get_connection(service._db_path) as db:
        placed = await service.assign_on(
            db,
            driver_profile_id=profile_id,
            division_id=DIVISION_ID,
            team_name=team,
            season_id=SEASON_ID,
        )
        await db.commit()
    return placed


async def _seat_of(db_path: str, profile_id: int = PROFILE_ID):
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT ts.seat_number, ti.name FROM team_seats ts "
            "JOIN team_instances ti ON ti.id = ts.team_instance_id "
            "WHERE ts.driver_profile_id = ?",
            (profile_id,),
        )
        row = await cursor.fetchone()
    return (row["seat_number"], row["name"]) if row else None


async def _add_driver(db_path: str, profile_id: int, state: str = "UNASSIGNED") -> None:
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO driver_profiles "
            "(id, discord_user_id, current_state, is_test_driver) "
            "VALUES (?, ?, ?, 0)",
            (profile_id, str(4000 + profile_id), state),
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Who may be placed
# ---------------------------------------------------------------------------


async def test_an_unassigned_driver_is_placed(tmp_path):
    db_path = await _make_db(tmp_path, state="UNASSIGNED")

    result = await _assign(_service(db_path))

    assert result["team_name"] == "Alpha"
    assert result["division_name"] == "Division 1"
    assert result["was_unassigned"] is True


async def test_an_already_assigned_driver_may_take_a_second_division(tmp_path):
    """A driver can race in more than one division, so being Assigned is not a refusal —
    and `was_unassigned` is what tells the caller which of the two happened."""
    db_path = await _make_db(tmp_path, state="ASSIGNED")

    result = await _assign(_service(db_path))

    assert result["was_unassigned"] is False


@pytest.mark.parametrize(
    "state",
    [
        "NOT_SIGNED_UP",
        "PENDING_SIGNUP_COMPLETION",
        "PENDING_ADMIN_APPROVAL",
        "PENDING_DRIVER_CORRECTION",
    ],
)
async def test_a_driver_not_yet_through_signup_cannot_be_placed(tmp_path, state):
    """A seat would contradict the state, and the refusal quotes it back so a manager can
    see which."""
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path, state=state)

    with pytest.raises(Refused, match="Unassigned or Assigned"):
        await _assign(_service(db_path))


async def test_a_driver_who_does_not_exist_is_refused(tmp_path):
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path)

    with pytest.raises(Refused, match="not found"):
        await _assign(_service(db_path), profile_id=9999)


async def test_a_driver_may_hold_only_one_seat_per_division(tmp_path):
    """The refusal names the division rather than the team, because a manager placing
    somebody twice has usually forgotten *where* they already are."""
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path)
    service = _service(db_path)
    await _assign(service)

    with pytest.raises(Refused, match="Division 1"):
        await _assign(service)


# ---------------------------------------------------------------------------
# Finding a seat in a race team
# ---------------------------------------------------------------------------


async def test_the_lowest_numbered_free_seat_is_taken(tmp_path):
    """A driver in seat 2 with seat 1 empty would draw a hole in the lineup graphic,
    which addresses a seat by its ordinal."""
    db_path = await _make_db(tmp_path, team_seats=3)

    await _assign(_service(db_path))

    assert await _seat_of(db_path) == (1, "Alpha")


async def test_the_next_driver_takes_the_next_seat(tmp_path):
    db_path = await _make_db(tmp_path, team_seats=3)
    service = _service(db_path)
    await _add_driver(db_path, 102)

    await _assign(service, profile_id=PROFILE_ID)
    await _assign(service, profile_id=102)

    assert await _seat_of(db_path, 102) == (2, "Alpha")


async def test_a_full_race_team_refuses_the_next_driver(tmp_path):
    """The seats are finite and were created when the division was seeded; there is no
    seat to make. The save refuses before it writes anything, so a refusal has to leave the
    division exactly as it stood — a half-placed driver has no command to finish or undo it."""
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path, team_seats=1)
    service = _service(db_path)
    await _add_driver(db_path, 102)
    await _assign(service, profile_id=PROFILE_ID)

    with pytest.raises(Refused, match="no available seats"):
        await _assign(service, profile_id=102)

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM driver_season_assignments WHERE driver_profile_id = 102"
        )
        assert (await cursor.fetchone())["n"] == 0


async def test_a_team_that_does_not_exist_is_refused_by_name(tmp_path):
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path)

    with pytest.raises(Refused, match="Ferrari"):
        await _assign(_service(db_path), team="Ferrari")


# ---------------------------------------------------------------------------
# The reserve team, which has no bound
# ---------------------------------------------------------------------------


async def test_a_reserve_takes_a_free_reserve_seat(tmp_path):
    db_path = await _make_db(tmp_path, reserve_seats=2)

    await _assign(_service(db_path), team="Reserve")

    assert await _seat_of(db_path) == (1, "Reserve")


async def test_the_reserve_team_makes_another_seat_rather_than_refusing(tmp_path):
    """A division can carry as many reserves as turn up, so running out is not a refusal —
    it is a seat to create. The near-identical SQL either side of this branch is why the
    two cases are tested apart."""
    db_path = await _make_db(tmp_path, reserve_seats=1)
    service = _service(db_path)
    await _add_driver(db_path, 102)
    await _assign(service, team="Reserve", profile_id=PROFILE_ID)

    await _assign(service, team="Reserve", profile_id=102)

    assert await _seat_of(db_path, 102) == (2, "Reserve")


async def test_a_created_reserve_seat_continues_the_numbering(tmp_path):
    """Taken from the highest existing number rather than the count, so a seat removed
    earlier does not cause a collision."""
    db_path = await _make_db(tmp_path, reserve_seats=0)
    # A seat numbered 7 already taken, with the numbers below it removed — the case a
    # count-based next number would collide on. The occupant has to be a real profile,
    # because `team_seats.driver_profile_id` is a foreign key.
    await _add_driver(db_path, 199)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (11, 7, 199)"
        )
        await db.commit()

    await _assign(_service(db_path), team="Reserve")

    assert await _seat_of(db_path) == (8, "Reserve")


async def test_a_reserve_team_with_no_seats_at_all_still_takes_a_driver(tmp_path):
    """A division seeded before the reserve team existed, or one whose seats were cleared."""
    db_path = await _make_db(tmp_path, reserve_seats=0)

    await _assign(_service(db_path), team="Reserve")

    assert await _seat_of(db_path) == (1, "Reserve")


@pytest.mark.xfail(strict=True, reason="#746: a driver is still seated in a Reserve team with no role")
async def test_a_reserve_team_with_no_role_takes_no_driver(tmp_path):
    """The Reserve team has no role, so the league runs without reserves, though Division 1's
    Reserve team has a free seat. Placing an Unassigned driver in it is refused, naming the
    command that sets the role; the driver holds no seat and no assignment, and stays
    Unassigned."""
    from leaguebot.framework.models.refusal import Refused
    db_path = await _make_db(tmp_path, reserve_role=False)

    with pytest.raises(Refused, match="/team modify team:Reserve"):
        await _assign(_service(db_path), team="Reserve")

    assert await _seat_of(db_path) is None
    async with get_connection(db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) AS n FROM driver_season_assignments")
        assert (await cursor.fetchone())["n"] == 0
        cursor = await db.execute(
            "SELECT current_state FROM driver_profiles WHERE id = ?", (PROFILE_ID,)
        )
        assert (await cursor.fetchone())["current_state"] == DriverState.UNASSIGNED.value


# ---------------------------------------------------------------------------
# What the placement records
# ---------------------------------------------------------------------------


async def test_the_seat_is_occupied_and_the_assignment_recorded(tmp_path):
    """Both, atomically — a seat held by a driver with no season assignment would draw on
    the lineup but score for nobody. The assignment points at the seat that was taken:
    `team_seat_id` is how everything downstream finds which car a driver is in."""
    db_path = await _make_db(tmp_path)

    await _assign(_service(db_path))

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM driver_season_assignments "
            "WHERE driver_profile_id = ? AND division_id = ?",
            (PROFILE_ID, DIVISION_ID),
        )
        assert (await cursor.fetchone())["n"] == 1
        cursor = await db.execute(
            "SELECT dsa.team_seat_id, ts.driver_profile_id FROM driver_season_assignments dsa "
            "JOIN team_seats ts ON ts.id = dsa.team_seat_id "
            "WHERE dsa.driver_profile_id = ?",
            (PROFILE_ID,),
        )
        row = await cursor.fetchone()
    assert row is not None
    assert row["driver_profile_id"] == PROFILE_ID
    assert await _seat_of(db_path) is not None


async def test_a_placed_driver_becomes_assigned(tmp_path):
    db_path = await _make_db(tmp_path, state="UNASSIGNED")

    await _assign(_service(db_path))

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT current_state FROM driver_profiles WHERE id = ?", (PROFILE_ID,)
        )
        assert (await cursor.fetchone())["current_state"] == DriverState.ASSIGNED.value


# ---------------------------------------------------------------------------
# Judging a pasted list of placements, in order (`/driver assign-bulk`)
# ---------------------------------------------------------------------------
#
# A check writes nothing, so judging each line against the database alone would pass two lines
# that fill one team's last seat, or one driver twice in one division. The paste is judged in
# order with a running tally of what its earlier lines would take, and a line refused is named
# by its number in the box, in the words a single `/driver assign` would use.


def _pasted(
    line: int,
    *,
    profile_id: int | None,
    user_id: str,
    team: str = "Alpha",
    division_id: int = DIVISION_ID,
    division: str = "Division 1",
) -> dict:
    """One line of a pasted list as the bulk change carries it."""
    return {
        "line": line,
        "driver_profile_id": profile_id,
        "discord_user_id": user_id,
        "driver_name": f"Driver {user_id}",
        "division_id": division_id,
        "division": division,
        "team_name": team,
        "team_full_name": team,
    }


async def _judge_paste(db_path: str, lines: list[dict], *, signup_off: bool = False) -> list[str]:
    async with get_connection(db_path) as db:
        return await _service(db_path).judge_assign_paste_on(
            db, lines, season_id=SEASON_ID, signup_off=signup_off
        )


async def test_a_clean_paste_is_judged_with_no_faults(tmp_path):
    """Three Unassigned drivers into a division whose Alpha has two free seats: two into Alpha,
    one into Reserve. Nothing is refused, and nothing is written."""
    db_path = await _make_db(tmp_path, team_seats=2)
    await _add_driver(db_path, 102)
    await _add_driver(db_path, 103)

    faults = await _judge_paste(db_path, [
        _pasted(1, profile_id=PROFILE_ID, user_id="4242"),
        _pasted(2, profile_id=102, user_id="4102"),
        _pasted(3, profile_id=103, user_id="4103", team="Reserve"),
    ])

    assert faults == []
    assert await _seat_of(db_path) is None


async def test_lines_past_a_teams_last_free_seat_are_refused(tmp_path):
    """Alpha has two free seats and three drivers are pasted into it, on lines 1, 2 and 4 (a
    blank line between). The first two fit; the third is refused as line 4, in the words a
    single assign uses for a full team."""
    db_path = await _make_db(tmp_path, team_seats=2)
    await _add_driver(db_path, 102)
    await _add_driver(db_path, 103)

    faults = await _judge_paste(db_path, [
        _pasted(1, profile_id=PROFILE_ID, user_id="4242"),
        _pasted(2, profile_id=102, user_id="4102"),
        _pasted(4, profile_id=103, user_id="4103"),
    ])

    assert len(faults) == 1
    assert faults[0].startswith("Line 4:")
    assert "**Alpha** in this division has no available seats." in faults[0]


async def test_a_driver_pasted_twice_into_one_division_is_refused_the_second_time(tmp_path):
    """The same driver on line 1 into Alpha and on line 2 into Reserve, both of Division 1. The
    second line is refused in a single assign's words for a driver already in the division."""
    db_path = await _make_db(tmp_path)

    faults = await _judge_paste(db_path, [
        _pasted(1, profile_id=PROFILE_ID, user_id="4242"),
        _pasted(2, profile_id=PROFILE_ID, user_id="4242", team="Reserve"),
    ])

    assert len(faults) == 1
    assert faults[0].startswith("Line 2:")
    assert "Driver is already assigned to a team in **Division 1**." in faults[0]


async def test_a_driver_pasted_into_two_divisions_is_not_refused(tmp_path):
    """The same driver on line 1 into Division 1's Alpha and on line 2 into Division 2's Alpha.
    A driver may race in more than one division, so neither line is refused."""
    db_path = await _make_db(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (12, ?, 'Division 2', 2, 556)",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
            "VALUES (20, 12, 'Alpha', 'Alpha', 2, 0)"
        )
        await db.execute(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (20, 1, NULL)"
        )
        await db.commit()

    faults = await _judge_paste(db_path, [
        _pasted(1, profile_id=PROFILE_ID, user_id="4242"),
        _pasted(2, profile_id=PROFILE_ID, user_id="4242", division_id=12, division="Division 2"),
    ])

    assert faults == []


async def test_the_reserve_team_never_runs_out_in_a_paste(tmp_path):
    """Reserve has one free seat and three drivers are pasted into it. None is refused: the
    reserve team makes another seat rather than refusing."""
    db_path = await _make_db(tmp_path, reserve_seats=1)
    await _add_driver(db_path, 102)
    await _add_driver(db_path, 103)

    faults = await _judge_paste(db_path, [
        _pasted(1, profile_id=PROFILE_ID, user_id="4242", team="Reserve"),
        _pasted(2, profile_id=102, user_id="4102", team="Reserve"),
        _pasted(3, profile_id=103, user_id="4103", team="Reserve"),
    ])

    assert faults == []


async def test_a_member_with_no_profile_pasted_twice_into_one_division_is_refused(tmp_path):
    """Signup is off. A member holding no profile yet is pasted on line 1 into Alpha and on line 2
    into Reserve, both of Division 1. Without a profile the tally follows the member's account,
    so the second line is refused in a single assign's words, as it would be for a driver with
    one."""
    db_path = await _make_db(tmp_path)

    faults = await _judge_paste(db_path, [
        _pasted(1, profile_id=None, user_id="5555"),
        _pasted(2, profile_id=None, user_id="5555", team="Reserve"),
    ], signup_off=True)

    assert len(faults) == 1
    assert faults[0].startswith("Line 2:")
    assert "Driver is already assigned to a team in **Division 1**." in faults[0]


@pytest.mark.xfail(strict=True, reason="#746: a pasted line into a Reserve team with no role is still accepted")
async def test_a_pasted_line_into_a_reserve_team_with_no_role_is_refused(tmp_path):
    """The Reserve team has no role. Three Unassigned drivers are pasted: the first into Alpha, the
    second into Reserve, the third into Alpha. Only line 2 is refused, by its number, naming the
    command that sets the role."""
    db_path = await _make_db(tmp_path, team_seats=2, reserve_role=False)
    await _add_driver(db_path, 102)
    await _add_driver(db_path, 103)

    faults = await _judge_paste(db_path, [
        _pasted(1, profile_id=PROFILE_ID, user_id="4242"),
        _pasted(2, profile_id=102, user_id="4102", team="Reserve"),
        _pasted(3, profile_id=103, user_id="4103"),
    ])

    [fault] = faults
    assert "2" in fault.split("/team modify team:Reserve")[0]
    assert "/team modify team:Reserve" in fault
