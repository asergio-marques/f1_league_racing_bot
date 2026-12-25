"""A driver whose placement is not yet confirmed is not scored or classified (issue #220).

Placed mid-season in Ongoing, placements, a driver cannot be entered in a round's results and
stands in no standings until placements are confirmed. A seat whose occupant holds no placement
row at all reads as it always did.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from leaguebot.framework.db.database import get_connection
from leaguebot.core.services.drivers.team_service import TeamService
from tests.attendance.test_uncommitted_drivers_outside_attendance import (
    DIVISION_ID,
    db_path,  # noqa: F401 — the fixture
)


async def test_the_listing_of_confirmed_seats_reads_an_uncommitted_drivers_seat_as_empty(db_path):
    teams = await TeamService(db_path).get_division_teams(DIVISION_ID, committed_only=True)

    seated = [seat["discord_user_id"] for seat in teams[0]["seats"]]
    assert seated == ["1001", None, "1003"]


async def test_the_team_listing_still_shows_every_seat_by_default(db_path):
    teams = await TeamService(db_path).get_division_teams(DIVISION_ID)

    assert [seat["discord_user_id"] for seat in teams[0]["seats"]] == ["1001", "1002", "1003"]


@pytest.mark.xfail(
    strict=True, reason="#947: a paste's validation reads the seats held now, not the round's lineup"
)
async def test_the_submission_roster_does_not_admit_an_uncommitted_driver(db_path):
    """The round started with 1002's seat at Alpha not yet confirmed: they are not among the drivers
    a paste may name."""
    from leaguebot.core.services.drivers.team_service import record_round_lineup_on
    from leaguebot.results.services.submission.paste_reading import _build_division_validation_data

    round_id = 1
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, scheduled_at) "
            "VALUES (?, ?, 1, 'NORMAL', '2026-10-04T18:00:00+00:00')", (round_id, DIVISION_ID),
        )
        await record_round_lineup_on(db, round_id, DIVISION_ID)
        await db.commit()

    bot = SimpleNamespace(
        team_service=TeamService(db_path),
        db_path=db_path,
    )
    from unittest.mock import AsyncMock

    bot.team_service.get_teams_with_roles = AsyncMock(
        return_value=[{"name": "Alpha", "role_id": 555, "is_reserve": False}]
    )

    division_driver_ids, *_ = await _build_division_validation_data(round_id, bot.team_service)

    assert division_driver_ids == {1001, 1003}


async def test_the_opening_standings_leave_out_an_uncommitted_driver(db_path):
    from leaguebot.results.services.standings import standings_service

    snapshots = await standings_service.opening_driver_standings(db_path, DIVISION_ID)

    assert sorted(s.driver_user_id for s in snapshots) == [1001, 1003]


# ── Lineups ────────────────────────────────────────────────────────────────────────



def _drawing(db_path):
    """Image's drawing over the league's own configuration, the image module on, as the
    drawing hands itself to the lineup's builder."""
    from unittest.mock import AsyncMock, MagicMock

    from leaguebot.image.services.config.image_config_service import ImageConfigService
    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from tests.support.switches import answer_switch

    modules = MagicMock()
    answer_switch(modules, "images", True)
    return ImageDrawing(
        modules, ImageConfigService(db_path), MagicMock(),
        renderer=MagicMock(), post_log=AsyncMock(), db_path=db_path,
    )


def _hook(db_path):
    """The hook signup answers how a driver is named, as the builder signs it up."""
    from types import SimpleNamespace

    from tests.support.review_workflows import sign_up_driver_names_read

    holder = SimpleNamespace(db_path=db_path)
    sign_up_driver_names_read(holder)
    return holder.driver_names_read


async def test_the_lineup_graphic_does_not_draw_an_uncommitted_driver(db_path):
    from leaguebot.image.services.aspects.image_lineup_post import build_drawing
    from unittest.mock import patch

    captured = {}

    def _resolve(**kwargs):
        captured.update(kwargs)
        return "drawing"

    with patch("leaguebot.image.services.aspects.image_lineup_service.resolve_drawing", side_effect=_resolve):
        await build_drawing(db_path, _hook(db_path), None, DIVISION_ID, drawing=_drawing(db_path))

    seated = [
        seat.discord_user_id
        for team in captured["teams"]
        for seat in team.seats
        if seat.discord_user_id is not None
    ]
    assert sorted(seated) == ["1001"]


async def test_the_mid_season_review_draws_the_lineup_as_it_will_stand(db_path):
    """The review of mid-season placements draws what confirming will post, with the new
    drivers in it, so a lineup that will not draw withholds its button (#374). A seat with no
    placement row at all is still empty."""
    from leaguebot.image.services.aspects.image_lineup_post import build_drawing
    from unittest.mock import patch

    captured = {}

    def _resolve(**kwargs):
        captured.update(kwargs)
        return "drawing"

    with patch("leaguebot.image.services.aspects.image_lineup_service.resolve_drawing", side_effect=_resolve):
        await build_drawing(
            db_path, _hook(db_path), None, DIVISION_ID,
            include_uncommitted=True, drawing=_drawing(db_path),
        )

    seated = [
        seat.discord_user_id
        for team in captured["teams"]
        for seat in team.seats
        if seat.discord_user_id is not None
    ]
    assert sorted(seated) == ["1001", "1002"]
