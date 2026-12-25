"""A driver's pick on the preferred teammate question (#864).

A real driver answers that question on Discord's member picker, `PickTeammateView`. These give the
pick as Discord does, on the leagues of `tests/support/season_league.py` where Kevin (`SIGNING_UP`)
is part-way through signing up, and set the league's base role, which decides who may be picked.
"""
from __future__ import annotations

from typing import Any

import discord

from tests.support.change_queue import member_interaction
from tests.support.season_league import BASE_ROLE, SIGNING_UP, SIGNUP_CHANNEL_BASE, SeasonLeague

#: The picker as the log channel names it, by its placeholder.
PICKER = "Pick a member"


async def base_role_held(league: SeasonLeague, *holders: int) -> None:
    """Set the league's base role (819), held on the server by *holders* alone."""
    await league.write("UPDATE server_configs SET base_role_id = ?", BASE_ROLE)
    for held in league.roles_held.values():
        held.discard(BASE_ROLE)
    for user_id in holders:
        league.roles_held.setdefault(user_id, set()).add(BASE_ROLE)


async def pick(view: discord.ui.View, press: Any, member: Any) -> None:
    """*press* picks *member* on *view*'s member picker."""
    [menu] = [item for item in view.children if isinstance(item, discord.ui.UserSelect)]
    menu._values = [member]
    press.data = {"custom_id": menu.custom_id, "component_type": 5, "values": [str(member.id)]}
    await menu.callback(press)


async def kevin_picks(league: SeasonLeague, member_id: int, *, view: Any = None,
                     message: Any = None) -> Any:
    """Kevin picks member *member_id* in his signup channel, on *view* where given, else on a
    picker built for him, and on *message* where given, as the question the picker sits on. Gives
    his press."""
    from leaguebot.signup.services.signup_views import PickTeammateView

    press = member_interaction(league.bot, user=league._member(SIGNING_UP),
                               created_at=league.clock.now)
    press.guild = league.guild
    press.channel_id = SIGNUP_CHANNEL_BASE + SIGNING_UP
    press.channel = league.channel(press.channel_id)
    if message is not None:
        press.message = message
    if view is None:
        view = PickTeammateView(str(SIGNING_UP), league.bot.change_queue)
    await pick(view, press, league._member(member_id))
    return press
