"""The team parameter's autocomplete (#381).

A team is typed by its shorthand, and every command that takes one offers the shorthands as the
manager types. Each suggestion carries both names and matches either, but what it sends is always
the shorthand — the one thing the command accepts.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.utils.team_autocomplete import team_autocomplete, team_choices
from leaguebot.framework.db.database import run_migrations
from tests.support.teams import reserve_team_has_a_role

TEAMS = [
    {"name": "GLF", "full_name": "Golf GP", "is_reserve": False},
    {"name": "IND", "full_name": "India Motorsport", "is_reserve": False},
    {"name": "Reserve", "full_name": "Reserve", "is_reserve": True},
]


def _offered(current, *, include_reserve=True, teams=TEAMS):
    return [(c.name, c.value) for c in team_choices(teams, current, include_reserve=include_reserve)]


async def _bot(tmp_path, *, reserves: bool = True):
    """A bot offering `TEAMS`, on a database whose Reserve team holds a role unless *reserves* is
    False, the league then running without reserves."""
    db_path = str(tmp_path / "teams.db")
    await run_migrations(db_path)
    if reserves:
        await reserve_team_has_a_role(db_path)
    return SimpleNamespace(
        db_path=db_path, team_role_service=TeamRoleService(db_path),
        team_service=SimpleNamespace(get_teams_with_roles=AsyncMock(return_value=TEAMS)),
    )


def test_team_autocomplete_offers_the_shorthand_named_with_the_full_name():
    assert _offered("")[:2] == [
        ("GLF — Golf GP", "GLF"),
        ("IND — India Motorsport", "IND"),
    ]


def test_a_team_whose_names_are_one_is_offered_under_it_once():
    assert ("Reserve", "Reserve") in _offered("")


@pytest.mark.parametrize("typed", ["nd", "INDIA", "motorsport"])
def test_team_autocomplete_matches_either_name(typed):
    assert _offered(typed) == [("IND — India Motorsport", "IND")]


def test_team_autocomplete_leaves_out_the_reserve_team_where_it_is_refused():
    assert "Reserve" not in [value for _, value in _offered("", include_reserve=False)]


def test_team_autocomplete_offers_at_most_twenty_five():
    many = [{"name": f"T{i}", "full_name": f"Team {i}", "is_reserve": False} for i in range(40)]

    assert len(_offered("", teams=many)) == 25


async def test_the_offer_is_read_from_the_server_s_list():
    bot = SimpleNamespace(team_service=SimpleNamespace(get_teams_with_roles=AsyncMock(return_value=TEAMS)))

    choices = await team_autocomplete(bot, "glf", include_reserve=True)

    assert [c.value for c in choices] == ["GLF"]


@pytest.mark.parametrize(
    "command,parameter",
    [
        ("leaguebot.core.cogs.driver_cog:DriverCog.assign", "team"),
        ("leaguebot.core.cogs.driver_cog:DriverCog.move", "team"),
        ("leaguebot.core.cogs.driver_test_cog:DriverTestCog.assign", "team"),
        ("leaguebot.core.cogs.driver_test_cog:DriverTestCog.move", "team"),
        ("leaguebot.core.cogs.team_cog:TeamCog.team_modify", "team"),
        ("leaguebot.core.cogs.team_cog:TeamCog.team_remove", "team"),
    ],
)
async def test_every_command_taking_a_team_offers_the_shorthands(tmp_path, command, parameter):
    """The field's autocomplete, called as discord.py calls it, offers the server's team list by
    shorthand: "nd" typed offers India's alone."""
    import importlib

    module_name, attribute = command.split(":")
    owner, name = attribute.split(".")
    command_object = getattr(getattr(importlib.import_module(module_name), owner), name)
    autocomplete = command_object._params[parameter].autocomplete
    assert autocomplete is not None

    bot = await _bot(tmp_path)
    binding = (SimpleNamespace(bot=bot),) if getattr(autocomplete, "pass_command_binding", False) else ()
    choices = await autocomplete(*binding, SimpleNamespace(client=bot), "nd")

    assert [(c.name, c.value) for c in choices] == [("IND — India Motorsport", "IND")]


@pytest.mark.parametrize(
    "command, offered",
    [
        pytest.param("team_modify", [("Reserve", "Reserve")], id="modify"),
        pytest.param("team_remove", [], id="remove"),
    ],
)
async def test_team_modify_offers_the_reserve_team_and_team_remove_does_not(command, offered):
    """The server's list holds Golf, India and the Reserve team, and the manager types "res"
    in the team field. `/team modify`, on whose form the Reserve team's role is set, offers the
    Reserve team; `/team remove`, which may never remove it, offers nothing."""
    from leaguebot.core.cogs.team_cog import TeamCog

    autocomplete = getattr(TeamCog, command)._params["team"].autocomplete
    bot = SimpleNamespace(team_service=SimpleNamespace(get_teams_with_roles=AsyncMock(return_value=TEAMS)))
    binding = (SimpleNamespace(bot=bot),) if getattr(autocomplete, "pass_command_binding", False) else ()
    choices = await autocomplete(*binding, SimpleNamespace(client=bot), "res")

    assert [(c.name, c.value) for c in choices] == offered


_PLACING = (
    "leaguebot.core.cogs.driver_cog:DriverCog.assign",
    "leaguebot.core.cogs.driver_cog:DriverCog.move",
    "leaguebot.core.cogs.driver_test_cog:DriverTestCog.assign",
    "leaguebot.core.cogs.driver_test_cog:DriverTestCog.move",
)
_MODIFY = "leaguebot.core.cogs.team_cog:TeamCog.team_modify"
_OFFERED = [("Reserve", "Reserve")]


@pytest.mark.parametrize(
    "command, reserves, offered",
    [
        *(pytest.param(command, True, _OFFERED, id=f"{command.split(':')[1]}-with-a-role")
          for command in _PLACING),
        *(pytest.param(command, False, [], id=f"{command.split(':')[1]}-with-no-role")
          for command in _PLACING),
        pytest.param(_MODIFY, False, _OFFERED, id="TeamCog.team_modify-with-no-role"),
    ],
)
async def test_the_placing_commands_offer_the_reserve_team_only_while_it_has_a_role(
    tmp_path, command, reserves, offered
):
    """The server's list holds Golf, India and the Reserve team, with a role or with none,
    and the manager types "res" in the team field. `/driver assign` and `/driver move`, and their
    test mode forms, offer the Reserve team while it has a role and nothing while it has none;
    `/team modify`, which sets the role, offers it with none."""
    import importlib

    module_name, attribute = command.split(":")
    owner, name = attribute.split(".")
    command_object = getattr(getattr(importlib.import_module(module_name), owner), name)
    autocomplete = command_object._params["team"].autocomplete
    bot = await _bot(tmp_path, reserves=reserves)
    binding = (SimpleNamespace(bot=bot),) if getattr(autocomplete, "pass_command_binding", False) else ()

    choices = await autocomplete(*binding, SimpleNamespace(client=bot), "res")

    assert [(c.name, c.value) for c in choices] == offered
