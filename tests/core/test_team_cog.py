"""Unit tests for TeamCog — /team list and /team lineup; the commands that change the team list
are `test_team_changes.py`'s."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.support.undecorate import undecorate


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_interaction(guild_id: int = 1) -> MagicMock:
    """An interaction whose response knows whether it has been used, as Discord's does, so that
    a refusal answers by `response` until the interaction is answered or deferred (#482)."""
    state = {"done": False}

    async def _answer(*_args, **_kwargs):
        state["done"] = True

    interaction = MagicMock()
    interaction.guild_id = guild_id
    interaction.user.id = 42
    interaction.user.display_name = "Admin"
    interaction.user.__str__ = lambda self: "admin#0001"
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.send_message = AsyncMock(side_effect=_answer)
    interaction.response.defer = AsyncMock(side_effect=_answer)
    interaction.followup.send = AsyncMock()
    return interaction


def _make_season(season_number: int = 3, season_id: int = 1, stage=None) -> MagicMock:
    from leaguebot.core.models.season import SeasonStage
    season = MagicMock()
    season.id = season_id
    season.season_number = season_number
    season.stage = stage if stage is not None else SeasonStage.PLACEMENTS
    return season


def _make_bot(
    *,
    setup_season=None,
    teams_with_roles: list | None = None,
) -> MagicMock:
    from leaguebot.core.services.drivers.team_service import TeamService

    bot = MagicMock()
    # Held to the service's real methods, so a stub cannot outlive the method it stands for.
    bot.team_service = MagicMock(spec_set=TeamService)
    bot.team_service.get_teams_with_roles = AsyncMock(return_value=teams_with_roles or [])
    bot.season_service.get_setup_season = AsyncMock(return_value=setup_season)
    bot.output_router.post_log = AsyncMock()
    return bot


def _unwrap(cmd):
    """Return the innermost callback, past whatever tier guard the command wears."""
    return undecorate(cmd)


# ---------------------------------------------------------------------------
# /team list
# ---------------------------------------------------------------------------

class TestTeamList:
    async def test_no_teams_returns_empty_state(self):
        from leaguebot.core.cogs.team_cog import TeamCog
        bot = _make_bot(teams_with_roles=[], setup_season=None)
        cog = TeamCog(bot)
        interaction = _make_interaction()

        await _unwrap(cog.team_list)(cog, interaction)

        interaction.followup.send.assert_awaited_once()
        args, kwargs = interaction.followup.send.call_args
        content = args[0] if args else kwargs["content"]
        assert "No teams" in content

    async def test_teams_no_season_shows_server_list(self):
        from leaguebot.core.cogs.team_cog import TeamCog
        teams = [
            {"name": "Ferrari", "full_name": "Ferrari Racing", "max_seats": 2, "is_reserve": False, "role_id": 111},
            {"name": "Alpine", "full_name": "Alpine Racing", "max_seats": 2, "is_reserve": False, "role_id": None},
        ]
        bot = _make_bot(teams_with_roles=teams, setup_season=None)
        cog = TeamCog(bot)
        interaction = _make_interaction()

        await _unwrap(cog.team_list)(cog, interaction)

        args, kwargs = interaction.followup.send.call_args
        content = args[0] if args else kwargs["content"]
        assert content.startswith("**Server team list:**")
        assert "Ferrari" in content
        assert "Alpine" in content
        assert "⚠️" not in content

    @pytest.mark.parametrize(
        "stage",
        [
            pytest.param(
                "CONFIGURATION",
                id="setup_season_in_configuration",
            ),
            pytest.param(
                "SIGNUPS",
                id="setup_season_past_configuration",
            ),
        ],
    )
    async def test_the_server_list_is_shown_whatever_the_season(self, stage):
        """A division copies the server list as it is added, so a season's list is never other
        than the server's: while a season is in setup, at any stage, the command shows the server
        list alone, with no warning and no caveat."""
        from leaguebot.core.cogs.team_cog import TeamCog
        from leaguebot.core.models.season import SeasonStage
        teams = [
            {"name": "Ferrari", "full_name": "Ferrari Racing", "max_seats": 2, "is_reserve": False, "role_id": 111},
            {"name": "Alpine", "full_name": "Alpine Racing", "max_seats": 2, "is_reserve": False, "role_id": None},
        ]
        season = _make_season(season_number=3, stage=SeasonStage(stage))
        bot = _make_bot(teams_with_roles=teams, setup_season=season)
        cog = TeamCog(bot)
        interaction = _make_interaction()

        await _unwrap(cog.team_list)(cog, interaction)

        content = " ".join(
            (call.args[0] if call.args else call.kwargs.get("content", ""))
            for call in interaction.followup.send.await_args_list
        )
        assert content.startswith("**Server team list:**")
        lines = [line.strip() for line in content.splitlines()]
        # Each team is shown by all three of its names: full name, shorthand and role.
        assert "Ferrari Racing — `Ferrari` → <@&111>" in lines
        assert "Alpine Racing — `Alpine` → no role" in lines
        assert "⚠️" not in content
        assert "will use this list" not in content


# ---------------------------------------------------------------------------
# /team lineup — the pictures of several divisions go out ten to a message
#
# Which divisions are drawn, the refusal and the release of every picture drawn are
# `lineups_for_command`'s, tested in `test_lineup_command.py`; the reply is the command's.
# ---------------------------------------------------------------------------

class TestTeamLineupSendsItsPictures:
    @staticmethod
    def _artifact(tmp_path, div_id):
        directory = tmp_path / f"f1bot_render_lineup{div_id}"
        directory.mkdir()
        png = directory / "lineup_template.png"
        png.write_bytes(b"\x89PNG")
        return png

    @staticmethod
    def _division(div_id, tier):
        division = MagicMock()
        division.id = div_id
        division.tier = tier
        division.name = f"Division {tier}"
        return division

    def _cog_and_bot(self, divisions, drawing):
        from leaguebot.core.cogs.team_cog import TeamCog

        bot = _make_bot()
        bot.season_service.get_confirmed_season = AsyncMock(return_value=_make_season())
        bot.season_service.get_divisions = AsyncMock(return_value=divisions)
        bot.image_drawing = drawing
        return TeamCog(bot), bot

    @pytest.mark.parametrize(
        ("divisions", "messages", "public"),
        [
            pytest.param(2, [2], False, id="two"),
            pytest.param(10, [10], False, id="ten"),
            pytest.param(11, [10, 1], False, id="eleven"),
            pytest.param(11, [10, 1], True, id="eleven_public"),
            pytest.param(21, [10, 10, 1], False, id="twenty_one"),
        ],
    )
    async def test_the_pictures_of_every_division_go_out_ten_to_a_message(
        self, tmp_path, divisions, messages, public
    ):
        """Every division of the season is drawn, the season handing them over last tier first.
        The pictures go out in tier order, ten to a message, the most Discord takes (#962), each
        message seen as `public` asks and carrying nothing else: each picture names its own
        division (#929). Every file is closed and every picture released."""
        from tests.support.lineup_drawing import LineupDrawingStub

        tiers = range(1, divisions + 1)
        pngs = [self._artifact(tmp_path, tier) for tier in tiers]
        drawing = LineupDrawingStub(
            by_division={tier: {"picture": png} for tier, png in zip(tiers, pngs)}
        )
        cog, _bot = self._cog_and_bot(
            [self._division(tier, tier) for tier in reversed(tiers)], drawing
        )

        interaction = _make_interaction()
        await _unwrap(cog.team_lineup)(cog, interaction, division=None, public=public)

        calls = interaction.followup.send.await_args_list
        assert [len(call.kwargs["files"]) for call in calls] == messages
        for call in calls:
            assert call.args == () and "content" not in call.kwargs
            assert call.kwargs["ephemeral"] is (not public)
        files = [each for call in calls for each in call.kwargs["files"]]
        assert [each.fp.name for each in files] == [str(png) for png in pngs]
        assert all(each.fp.closed for each in files)
        assert drawing.discarded == pngs
