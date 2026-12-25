"""Unit tests for the lineup's portraits and what stays out of the lineup — T043, T044.

The posting of a lineup is core's: it asks the image module's drawing and posts what comes back,
and the message it replaces is deleted by a job of the change queue after it (#439), so a failed
rebuild leaves the league the lineup it had. That is tested in `tests/core/` against a stand-in
drawing, and the drawing itself, its gate and the portraits a review obtains among it, in
`tests/image/test_image_drawing_lineup.py`. What stays here is the seated members whose portraits
are refreshed, the one order the picture and the text take a division's teams in, and the places
that must not redraw a lineup or ask for missing portraits.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"


# ── FR-024: the RSVP reserve distribution must not redraw ─────────────────


def test_the_attendance_reserve_distribution_does_not_refresh_the_lineup():
    """FR-024 — it composes one round's grid, not the season's assignment."""
    source = (SRC / "leaguebot" / "attendance" / "services" / "check_in" / "rsvp_service.py").read_text(encoding="utf-8")
    assert "_refresh_lineup_post" not in source


# ── Portraits are refreshed for the seats about to be drawn ───────────────


def test_seated_members_reads_every_occupied_seat():
    from leaguebot.image.services.aspects.image_lineup_post import seated_members

    guild = MagicMock()
    members = {5: MagicMock(name="a"), 6: MagicMock(name="b")}
    guild.get_member.side_effect = members.get
    teams = [
        SimpleNamespace(seats=[
            SimpleNamespace(discord_user_id="5"),
            SimpleNamespace(discord_user_id=None),      # unoccupied
        ]),
        SimpleNamespace(seats=[
            SimpleNamespace(discord_user_id="6"),
            SimpleNamespace(discord_user_id="99"),      # a driver who has left
        ]),
    ]

    assert sorted(seated_members(guild, teams)) == ["5", "6"]


def test_seated_members_is_empty_without_a_guild():
    from leaguebot.image.services.aspects.image_lineup_post import seated_members

    teams = [SimpleNamespace(seats=[SimpleNamespace(discord_user_id="5")])]
    assert seated_members(None, teams) == {}


def test_team_lineup_does_not_ask_for_missing_portraits():
    """Only the placements review may override the league's choice of trigger."""
    source = (SRC / "leaguebot" / "core" / "cogs" / "team_cog.py").read_text(encoding="utf-8")
    assert "obtain_missing_portraits" not in source


# ── The picture and the text agree on the order of the teams (#909) ───────


@pytest.mark.xfail(strict=True, reason="#909: the picture and the text list the teams in different orders")
async def test_the_picture_and_the_text_list_the_teams_in_one_order(tmp_path):
    """Season 1 is active and its division Pro holds Merc, "Mercedes", made first, and Sauber,
    "Kick Sauber", a driver in each. The teams the lineup picture draws, the lines of the lineup
    posted as text and the division's teams as `get_division_teams` gives them all run Kick Sauber,
    then Mercedes, so a picture that falls back to text moves no team."""
    from leaguebot.core.services.drivers.team_service import TeamService
    from leaguebot.framework.db.database import get_connection
    from leaguebot.image.services.aspects.image_lineup_post import seated_teams
    from tests.core.test_lineup_post_refresh import (
        DIVISION_ID, SEASON_ID, _channel, _embed, _guild, _make_db, _refresh,
    )
    from tests.support.review_workflows import sign_up_driver_names_read

    db_path = await _make_db(
        tmp_path,
        drivers=(("Merc", False, 101, False, None), ("Sauber", False, 201, False, None)),
    )
    async with get_connection(db_path) as db:
        for shorthand, full_name in (("Merc", "Mercedes"), ("Sauber", "Kick Sauber")):
            await db.execute(
                "UPDATE team_instances SET full_name = ? WHERE name = ?", (full_name, shorthand)
            )
        await db.commit()
    names = SimpleNamespace(db_path=db_path)
    sign_up_driver_names_read(names)
    channel = _channel()

    drawn = await seated_teams(db_path, names.driver_names_read, DIVISION_ID, SEASON_ID)
    await _refresh(db_path, _guild(channel=channel))
    listed = await TeamService(db_path).get_division_teams(DIVISION_ID)

    assert _embed(channel).description == "**Kick Sauber**: <@201>\n**Mercedes**: <@101>"
    assert [team.full_name for team in drawn] == ["Kick Sauber", "Mercedes"]
    assert [team["full_name"] for team in listed] == ["Kick Sauber", "Mercedes"]
