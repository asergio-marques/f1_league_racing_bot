"""`/season placements-review` looks at the points ordering, and looks at it the same way approval does.

The review's job is to tell a manager what stands between their season and an approval.
It collected every other blocker and not this one — which was harmless only while the gate
was dead (#131), and stopped being harmless the moment the gate started refusing: a season
could review clean and then be refused for a fault the report had just said nothing about.

Both surfaces read results' `season_points_service.points_ordering_problems`, through results'
section of the placements review and results' refusals of a season's confirmation. What it answers
is pinned here.
"""
from __future__ import annotations

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.models.points_config import SessionType
from tests.support import saves
from tests.support.season_points import snapshot_points

SERVER_ID = 5500
SEASON_ID = 12


@pytest.fixture
async def db_path(tmp_path):
    path = str(tmp_path / "review.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (?, 1, 2, 3)",
            (SERVER_ID,),
        )
        await db.execute(
            "INSERT INTO seasons (id, start_date, status, season_number) "
            "VALUES (?, '2026-03-01', 'SETUP', 1)",
            (SEASON_ID,),
        )
        await db.commit()
    return path


async def _problems(db_path) -> list[str]:
    """Every place the season's points would score a lower position above a higher one, the
    gate handed the database alone (issue #240: a reader that grew a second dependency could not
    be given one here)."""
    from leaguebot.results.services.points import season_points_service

    return await season_points_service.points_ordering_problems(db_path, SEASON_ID)


async def _attach(db_path, config_name: str, points: list[tuple[int, int]]) -> None:
    await saves.create_config(db_path, config_name)
    for position, pts in points:
        await saves.set_session_points(
            db_path, config_name, SessionType.FEATURE_RACE, position, pts
        )
    await saves.attach_config(
        db_path, SEASON_ID, config_name, "SETUP"
    )


# ── The shared helper ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_well_built_table_raises_nothing(db_path):
    await _attach(db_path, "GOOD", [(1, 25), (2, 18), (3, 15)])

    assert await _problems(db_path) == []


@pytest.mark.asyncio
async def test_a_table_the_season_has_not_copied_yet_is_still_found(db_path):
    """The whole of #131: the season's own table is empty until approval copies into it."""
    await _attach(db_path, "BROKEN", [(1, 10), (2, 25)])

    faults = await _problems(db_path)

    assert len(faults) == 1
    assert "BROKEN" in faults[0]


@pytest.mark.asyncio
async def test_entries_left_by_an_earlier_approval_are_found_too(db_path):
    """The snapshot clears nothing, so a re-approval can hold rows no config mentions."""
    await _attach(db_path, "GOOD", [(1, 25), (2, 18)])
    async with get_connection(db_path) as db:
        for position, pts in [(1, 10), (2, 25)]:
            await db.execute(
                "INSERT INTO season_points_entries "
                "(season_id, config_name, session_type, position, points) "
                "VALUES (?, 'GONE', 'FEATURE_RACE', ?, ?)",
                (SEASON_ID, position, pts),
            )
        await db.commit()

    faults = await _problems(db_path)

    assert any("GONE" in fault for fault in faults)


@pytest.mark.asyncio
async def test_a_fault_visible_from_both_sides_is_named_once(db_path):
    await _attach(db_path, "BROKEN", [(1, 10), (2, 25)])
    await snapshot_points(db_path, SEASON_ID)

    faults = await _problems(db_path)

    assert len(faults) == 1
