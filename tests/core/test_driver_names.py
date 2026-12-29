"""Whom core's one reader of a driver's name asks Discord for, and that it names everybody.

The results, standings, attendance and verdict posts read their names through `read_driver_names`; the
lineup picture finds its members itself.
"""
from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock

import discord

from leaguebot.core.services.drivers.driver_names import read_driver_names
from leaguebot.framework.db.database import run_migrations
from leaguebot.framework.utils.hooks import AwaitedHook
from tests.support.change_queue import http_error

LIAM, KEVIN, GONE = 4001, 4002, 4003


async def test_only_a_member_out_of_the_cache_is_fetched_and_every_driver_is_named(tmp_path):
    """Liam Lavoie (4001) is in the bot's cache of the server's members; Kevin Keller (4002) is on
    the server but not in the cache, as before the bot has loaded the member list; driver 4003
    has left, and the league recorded no name for them. Liam and Kevin are each named as they are
    on the server [IMG-SHW-005], and 4003 by their Discord ID [IMG-SHW-010], since a name left out
    would fail the picture that looks it up. Discord is asked for Kevin and 4003 alone: asking for
    Liam too would cost a request a driver for every picture drawn."""
    db_path = os.path.join(str(tmp_path), "names.db")
    await run_migrations(db_path)
    liam = MagicMock(spec=discord.Member, display_name="Liam Lavoie")
    kevin = MagicMock(spec=discord.Member, display_name="Kevin Keller")
    on_the_server = {LIAM: liam, KEVIN: kevin}

    async def _fetch(user_id: int) -> discord.Member:
        if user_id not in on_the_server:
            raise http_error(discord.NotFound, status=404, text="Unknown Member")
        return on_the_server[user_id]

    guild = MagicMock(spec=discord.Guild)
    guild.get_member = MagicMock(side_effect={LIAM: liam}.get)
    guild.fetch_member = AsyncMock(side_effect=_fetch)

    names = await read_driver_names(db_path, AwaitedHook(), guild, [LIAM, KEVIN, GONE])

    assert names == {LIAM: "Liam Lavoie", KEVIN: "Kevin Keller", GONE: str(GONE)}
    assert [call.args[0] for call in guild.fetch_member.await_args_list] == [KEVIN, GONE]
