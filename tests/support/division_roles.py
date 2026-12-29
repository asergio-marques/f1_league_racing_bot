"""The roles a division is refused, and a server whose roles the bot can grant or cannot, for the
tests of `/division add`, `/division duplicate` and `/division amend` (#1111); and the division
role of a season that has ended, for those tests and the tests of the four `/bot` role commands.

A division's role is judged as `/team add` judges a team's: at the ask, that it is on the server
and one the bot can grant (`role_grant_refusal`); and at the ask and again as the change starts,
that nothing else has it: another division of the season, the league itself or a team. The role
the tests give a division is `WANTED`; `HELD` and `UNGRANTABLE` are the cases of each refusal.

The role a division of an ended season had is refused to nobody: `held_by_an_ended_season` gives the
statements that make one.
"""
from __future__ import annotations

import re
from typing import Any
from unittest.mock import MagicMock

import discord
import pytest

from leaguebot.framework.db.database import get_connection

#: The role the tests give a division.
WANTED = 870


def make_grantable(role: Any) -> Any:
    """*role*, a double of a server's role, made one the bot can grant: neither `@everyone` nor
    managed by an integration, beneath the bot's highest role, the bot holding Manage Roles."""
    role.managed = False
    role.is_default.return_value = False
    role.guild.me.guild_permissions.manage_roles = True
    role.guild.me.top_role.__gt__ = lambda _self, _other: True
    return role


def server_role(
    role_id: int, *, everyone: bool = False, managed: bool = False, above_the_bot: bool = False,
    manage_roles: bool = True,
) -> Any:
    """Role *role_id* as a server gives it, one the bot can grant unless it is `@everyone`,
    *managed* by an integration or *above_the_bot*, or the bot is without *manage_roles*."""
    role = make_grantable(MagicMock(spec=discord.Role))
    role.id = role_id
    role.name = f"Role {role_id}"
    role.mention = f"<@&{role_id}>"
    role.managed = managed
    role.is_default.return_value = everyone
    role.guild.me.guild_permissions.manage_roles = manage_roles
    role.guild.me.top_role.__gt__ = lambda _self, _other: not above_the_bot
    return role


def role_server(bot: Any, *, gone: tuple[int, ...] = (), **fault: bool) -> Any:
    """Make *bot*'s league server one holding every role but those *gone*, each as `server_role`
    gives it with *fault*, and return it. Called again mid-test, it replaces the server, so that a
    role can change between a command's ask and the change queue's run of it."""
    guild = MagicMock()
    guild.get_role = MagicMock(
        side_effect=lambda role_id: None if role_id in gone else server_role(role_id, **fault)
    )
    bot.get_guild = MagicMock(return_value=guild)
    return guild


async def write_each(db_path: str, statements: tuple[str, ...]) -> None:
    """Run *statements* on the database directly, as nothing the bot offers would."""
    async with get_connection(db_path) as db:
        for sql in statements:
            await db.execute(sql)
        await db.commit()


def refused_as(held: str, role_id: int = WANTED) -> str:
    """The refusal of *role_id* for a division, the role being *held* already."""
    return f"⛔ <@&{role_id}> is already {held}, so it cannot be a division's role."


def refused_as_the_role_of(division: str, role_id: int = WANTED) -> str:
    """The refusal of *role_id* for a division, another, *division*, having it."""
    return (
        f"⛔ <@&{role_id}> is already the role of division **{division}**. "
        "A role belongs to one division only."
    )


def as_logged(text: str) -> str:
    """*text* as the log channel writes it: every mention in code, one already in code left as it
    is, so that it notifies nobody."""
    return re.sub(r"(?<!`)(<@&?\d+>)", r"`\1`", text)


def _setting(*columns: str) -> tuple[str, ...]:
    return tuple(f"UPDATE server_configs SET {column} = {WANTED}" for column in columns)


def _team(name: str) -> tuple[str, ...]:
    return (
        "INSERT INTO team_role_configs (team_name, role_id, updated_at) "
        f"VALUES ('{name}', {WANTED}, '2026-10-01T00:00:00+00:00')",
    )


def held_by_an_ended_season(role_id: int = WANTED) -> tuple[str, ...]:
    """The statements that make *role_id* the role of Rookie, at tier 9 of a season that is
    completed: it is Season 1, and any season standing already is numbered after it."""
    return (
        "UPDATE seasons SET season_number = season_number + 1",
        "INSERT INTO seasons (start_date, status, season_number, stage) "
        "VALUES ('2025-01-01', 'COMPLETED', 1, 'COMPLETED')",
        "INSERT INTO divisions (season_id, name, mention_role_id, tier) "
        f"VALUES ((SELECT id FROM seasons WHERE status = 'COMPLETED'), 'Rookie', {role_id}, 9)",
    )


#: What makes `WANTED` the league admin role, which `/bot admin-role` may do at any moment.
MADE_THE_LEAGUE_ADMIN_ROLE = _setting("league_admin_role_id")

#: What may have `WANTED` that no division's role may be: the statements that give it, and the
#: refusal. The other division is Rookie, at tier 9 of the one season.
HELD = [
    pytest.param(MADE_THE_LEAGUE_ADMIN_ROLE, refused_as("the league admin role"),
                 id="league-admin"),
    pytest.param(_setting("manager_role_id"), refused_as("the manager role"), id="manager"),
    pytest.param(
        _setting("league_admin_role_id", "manager_role_id"),
        refused_as("the league admin role and the manager role"), id="league-admin-and-manager",
    ),
    pytest.param(_setting("base_role_id"), refused_as("the base role"), id="base"),
    pytest.param(_setting("driver_role_id"), refused_as("the driver role"), id="driver"),
    pytest.param(_team("Echo Racing"), refused_as('the role of "Echo Racing"'), id="team"),
    pytest.param(_team("Reserve"), refused_as('the role of "Reserve"'), id="reserve-team"),
    pytest.param(
        ("INSERT INTO divisions (season_id, name, mention_role_id, tier) "
         f"VALUES ((SELECT id FROM seasons), 'Rookie', {WANTED}, 9)",),
        refused_as_the_role_of("Rookie"), id="another-division",
    ),
]

#: Why the bot could not grant `WANTED`: the server as `role_server` takes it, and the refusal.
UNGRANTABLE = [
    pytest.param(
        {"everyone": True},
        "⛔ `@everyone` is everybody on the server, so it cannot stand for a division. "
        "Choose a role of the division's own.",
        id="everyone",
    ),
    pytest.param(
        {"managed": True},
        f"⛔ <@&{WANTED}> is managed by Discord or a bot, so it can't be given to a division.",
        id="managed",
    ),
    pytest.param(
        {"above_the_bot": True},
        f"⛔ <@&{WANTED}> sits at or above my own highest role, so Discord will not let me grant "
        "it. Move my role above it in the server's role list, then try again.",
        id="above-the-bot",
    ),
    pytest.param(
        {"manage_roles": False},
        "⛔ I cannot grant any role: the bot is missing the **Manage Roles** permission. "
        "Grant it, then try again.",
        id="no-manage-roles",
    ),
    pytest.param(
        {"gone": (WANTED,)},
        f"⛔ <@&{WANTED}> is no longer a role on the server. Choose a role of the division's own.",
        id="gone",
    ),
]

#: What may befall `WANTED` on the server while a change waits, as `role_server` takes it.
LOST_MEANWHILE = [
    pytest.param({"managed": True}, id="managed"),
    pytest.param({"above_the_bot": True}, id="above-the-bot"),
    pytest.param({"manage_roles": False}, id="no-manage-roles"),
    pytest.param({"gone": (WANTED,)}, id="gone"),
]
