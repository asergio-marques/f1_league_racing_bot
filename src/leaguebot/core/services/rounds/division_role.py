"""Whether a role may be a division's: the one judgement, asked by the changes that set one.

The bot gives a division's role to every driver placed in it, so a role must be one the bot can
grant and one nothing else has: not another division of the season, not one of the league's own
four roles and not a team's [COR-DIV-026, COR-ROL-031, COR-ROL-032].

**What the bot can grant is judged at the ask and not again** [COR-ROL-009]
(`grant_refusal`). **What holds the role is judged at the ask, again as the change starts, and
in its save** (`held_refusal_on`): `/bot admin-role` and `/bot manager-role` overtake a stop, so
either may take the role while a save stands stopped.

There is no unique index behind the rule, as there is behind a team's role: nothing finds a
division by its role, so the rule is judged here, which can also name what holds the role.
"""

from __future__ import annotations

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import StepResult, Verdict
from leaguebot.framework.services.queue.change_types import CheckContext, StepContext
from leaguebot.core.services.drivers.team_role_service import TeamRoleService
from leaguebot.core.services.seasons.season_service import division_role_held_on
from leaguebot.core.services.settings.config_service import league_role_held_on
from leaguebot.core.utils.channel_guard import role_grant_refusal
from leaguebot.framework.utils.league_server import league_guild
from leaguebot.framework.utils.log_lines import refusal_line, reply_reason

#: What a refusal of a role the bot cannot give a division ends with.
_REMEDY = "Choose a role of the division's own."


def grant_refusal(role: discord.Role) -> str | None:
    """Why the bot could not grant *role* to a division's drivers, in the words it is refused in,
    or None where it can (`role_grant_refusal`)."""
    return role_grant_refusal(role, stands_for="a division", remedy=_REMEDY)


async def held_refusal_on(
    db: aiosqlite.Connection, role_id: int, *, division_id: int | None = None
) -> str | None:
    """The reply refusing *role_id* as a division's role for what holds it already, read on *db*,
    or None: a division of the live season other than *division_id*, one of the league's four
    roles, or a team's, the Reserve team included. It writes nothing and commits nothing."""
    division = await division_role_held_on(db, role_id, other_than=division_id)
    if division is not None:
        return (
            f"⛔ <@&{role_id}> is already the role of division **{division}**. "
            "A role belongs to one division only."
        )
    held = await league_role_held_on(db, role_id)
    if held is None:
        team = await TeamRoleService.team_holding_role_on(db, role_id)
        held = None if team is None else f'the role of "{team}"'
    if held is None:
        return None
    return f"⛔ <@&{role_id}> is already {held}, so it cannot be a division's role."


async def role_refusal(
    ctx: CheckContext, role_id: int, *, division_id: int | None = None
) -> Verdict | None:
    """The refusal of *role_id* for a division, for a change's check, or None. *division_id* is the
    division the role is being set on, whose holding it is no refusal.

    At the ask alone (`ctx.change_id` None), a role no longer on the server or one the bot cannot
    grant is refused; then, at the ask and as the change starts, one something else holds
    (`held_refusal_on`). Where the league's server is not in the cache only what holds the role is
    judged, as for a team."""
    if ctx.change_id is None:
        guild = await league_guild(ctx.bot)
        if guild is not None:
            role = guild.get_role(role_id)
            if role is None:
                return Verdict.refuse(
                    f"⛔ <@&{role_id}> is no longer a role on the server. {_REMEDY}"
                )
            refusal = grant_refusal(role)
            if refusal is not None:
                return Verdict.refuse(f"⛔ {refusal}")
    async with get_connection(ctx.db_path) as db:
        held = await held_refusal_on(db, role_id, division_id=division_id)
    return None if held is None else Verdict.refuse(held)


def refused_in_save(ctx: StepContext, reply: str) -> StepResult:
    """The result of a save that found a refusal: nothing written, the log channel given the
    refusal's line, and *reply* kept as `refused` for the change's outcome."""
    return StepResult(
        result={"refused": reply},
        lines=(refusal_line(ctx.named, ctx.what, reply_reason(reply)),),
    )


__all__ = ["grant_refusal", "held_refusal_on", "refused_in_save", "role_refusal"]
