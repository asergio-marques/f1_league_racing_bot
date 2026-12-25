"""The lineup a round keeps: who held a confirmed seat of its division as it started (#947).

A round's results are judged by the seats held as the round started, never by the seats held now, so
core keeps them for each round: one row for each driver, with the team they held, written by
`record_round_lineup_on` and read by `TeamService.get_round_lineup`. It is a record of a moment:
nothing that happens to a seat later changes it, and it is replaced whole where it is recorded again.
Who asks for it, and when, is results', pinned in `tests/results/test_round_lineup.py`.

The league is `test_driver_move`'s: Pro (division 11) fields Alpha, Bravo and Reserve. Here 4242
holds a confirmed seat at Alpha, 4343 one at Reserve, and 4444 a seat at Bravo not yet confirmed.
Round 1 is in Pro.
"""
from __future__ import annotations

from typing import Any

import pytest

from leaguebot.core.services.drivers.team_service import TeamService
from leaguebot.framework.db.database import get_connection
from tests.core.test_driver_move import (
    PRO,
    PROFILE_ID,
    SEASON_ID,
    _seat,
    _service,
    db_path,  # noqa: F401 — the fixture
)

ROUND_ID = 1
STARTS_AT = "2026-10-04T18:00:00+00:00"
NO_LINEUP = "#947: a round keeps no lineup of the seats held as it started"

#: The lineup of the module docstring, as `_lineup` reads it.
AS_IT_STARTED = {"Alpha": ["4242"], "Bravo": [], "Reserve": ["4343"]}


async def _write(path: str, sql: str, *args: Any) -> None:
    async with get_connection(path) as db:
        await db.execute(sql, args)
        await db.commit()


async def _started(path: str) -> None:
    """The seats of the module docstring taken, and round 1's lineup recorded as it starts."""
    for profile_id, account in ((6, "4343"), (7, "4444")):
        await _write(
            path,
            "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
            "VALUES (?, ?, 'ASSIGNED')", profile_id, account,
        )
    await _seat(path, PRO, "Alpha")
    await _seat(path, PRO, "Reserve", 6)
    await _seat(path, PRO, "Bravo", 7, committed=0)
    await _write(
        path,
        "INSERT INTO rounds (id, division_id, round_number, format, scheduled_at) "
        "VALUES (?, ?, 1, 'NORMAL', ?)", ROUND_ID, PRO, STARTS_AT,
    )
    await _record(path)


async def _record(path: str) -> None:
    from leaguebot.core.services.drivers.team_service import record_round_lineup_on

    async with get_connection(path) as db:
        await record_round_lineup_on(db, ROUND_ID, PRO)
        await db.commit()


async def _lineup(path: str) -> dict[str, list[str]]:
    """Each team of round 1's lineup, by shorthand, with its drivers' accounts."""
    return {
        team["name"]: [seat["discord_user_id"] for seat in team["seats"]
                       if seat["discord_user_id"] is not None]
        for team in await TeamService(path).get_round_lineup(ROUND_ID)
    }


async def _recorded_for(path: str) -> str | None:
    async with get_connection(path) as db:
        row = await (await db.execute(
            "SELECT lineup_recorded_for FROM rounds WHERE id = ?", (ROUND_ID,)
        )).fetchone()
    return row["lineup_recorded_for"]


@pytest.mark.xfail(strict=True, reason=NO_LINEUP)
async def test_a_round_s_lineup_holds_each_confirmed_driver_under_their_team(db_path):  # noqa: F811
    """Round 1's lineup is recorded: 4242 stands at Alpha and 4343 at Reserve, and 4444, whose
    seat at Bravo is not yet confirmed, is left out. The round notes the moment the lineup was
    recorded for, its own start."""
    await _started(db_path)

    assert await _lineup(db_path) == AS_IT_STARTED
    assert await _recorded_for(db_path) == STARTS_AT


async def _sack(service: Any, db: Any) -> None:
    await service.sack_seats_on(db, driver_profile_id=PROFILE_ID, season_id=SEASON_ID)


async def _release(service: Any, db: Any) -> None:
    await service.unassign_on(
        db, driver_profile_id=PROFILE_ID, division_id=PRO, season_id=SEASON_ID,
    )


async def _move(service: Any, db: Any) -> None:
    await service.move_seat_on(
        db, driver_profile_id=PROFILE_ID, season_id=SEASON_ID, from_division_id=PRO,
        to_division_id=PRO, team_name="Bravo",
    )


@pytest.mark.xfail(strict=True, reason=NO_LINEUP)
@pytest.mark.parametrize("change", [
    pytest.param(_sack, id="sacked"),
    pytest.param(_release, id="released"),
    pytest.param(_move, id="moved"),
])
async def test_a_later_change_of_seat_leaves_the_round_s_lineup_as_it_was(db_path, change):  # noqa: F811
    """Round 1's lineup is recorded, and 4242 is then sacked, released from Pro, or moved from Alpha
    to Bravo. The lineup still gives them at Alpha."""
    await _started(db_path)

    async with get_connection(db_path) as db:
        await change(_service(db_path), db)
        await db.commit()

    assert await _lineup(db_path) == AS_IT_STARTED


@pytest.mark.xfail(strict=True, reason=NO_LINEUP)
async def test_a_round_s_lineup_names_a_driver_by_the_account_they_use_now(db_path):  # noqa: F811
    """Round 1's lineup is recorded, and 4242 then changes to account 5252. The lineup gives them
    at Alpha under 5252."""
    await _started(db_path)

    await _write(
        db_path, "UPDATE driver_profiles SET discord_user_id = '5252' WHERE id = ?", PROFILE_ID,
    )

    assert await _lineup(db_path) == {**AS_IT_STARTED, "Alpha": ["5252"]}


@pytest.mark.xfail(strict=True, reason=NO_LINEUP)
async def test_a_lineup_recorded_again_replaces_the_first(db_path):  # noqa: F811
    """Round 1's lineup is recorded; 4242 is sacked, 4444's seat at Bravo is confirmed and the
    round is moved a week on. Recorded again, the lineup holds 4444 at Bravo and 4343 at Reserve
    and no longer 4242, and the round notes the new start as the moment it was recorded for."""
    await _started(db_path)
    async with get_connection(db_path) as db:
        await _sack(_service(db_path), db)
        await db.commit()
    await _write(db_path, "UPDATE driver_season_assignments SET committed = 1")
    later = "2026-10-11T18:00:00+00:00"
    await _write(db_path, "UPDATE rounds SET scheduled_at = ? WHERE id = ?", later, ROUND_ID)

    await _record(db_path)

    assert await _lineup(db_path) == {"Alpha": [], "Bravo": ["4444"], "Reserve": ["4343"]}
    assert await _recorded_for(db_path) == later
