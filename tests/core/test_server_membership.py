"""Whether a driver has left the league's server, which one function judges for every refusal, reply
and review that says so (#1110)."""
from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from tests.support.change_queue import http_error

ALICE = 4242


def _server(answer: object) -> discord.Guild | None:
    """The league's server as it answers for Alice: holding her in its cache ("cached"), out of the
    cache but fetched ("fetched"), or failing the fetch with the exception *answer*; None is no
    server at all."""
    if answer is None:
        return None
    guild = MagicMock(spec=discord.Guild)
    guild.get_member = MagicMock(return_value=MagicMock() if answer == "cached" else None)
    guild.fetch_member = AsyncMock(
        side_effect=answer if isinstance(answer, BaseException) else None,
    )
    return guild


@pytest.mark.parametrize("answer, left, logged", [
    pytest.param("cached", False, False, id="in-the-cache"),
    pytest.param("fetched", False, False, id="fetched"),
    pytest.param(
        http_error(discord.NotFound, status=404, text="Unknown Member"), True, False,
        id="not-found",
    ),
    pytest.param(
        http_error(discord.Forbidden, status=403, text="Missing Access"), False, True,
        id="forbidden",
    ),
    pytest.param(http_error(status=500), False, True, id="a-server-error"),
    pytest.param(None, False, False, id="no-server"),
])
async def test_only_a_member_discord_does_not_find_has_left_the_server(
    caplog, answer, left, logged,
):
    """Alice (4242) is in the server's cache; or out of it, and Discord hands her over when asked,
    answers that it knows no such member, refuses the bot, or fails; or the bot has no server to
    ask. She is said to have left only where Discord answers that it knows no such member. A
    refusal or a failure is no answer: she is not said to have left, and the fault is logged on
    the host."""
    from leaguebot.core.services.drivers.server_membership import has_left_server

    with caplog.at_level(logging.INFO, logger="leaguebot"):
        assert await has_left_server(_server(answer), ALICE) is left

    assert bool(caplog.records) is logged


@pytest.mark.parametrize("fault", ["a-dropped-connection", "a-timeout"])
async def test_a_network_fault_says_nothing_of_whether_a_driver_has_left(caplog, fault):
    """Alice (4242) is out of the server's cache, and the connection drops, or times out, as
    Discord is asked for her. discord.py hands either on as it came, not as its own HTTP
    exception. She is not said to have left, nothing is raised to stop the change that asked, and
    the fault is logged on the host."""
    import aiohttp

    from leaguebot.core.services.drivers.server_membership import has_left_server

    raised = aiohttp.ServerDisconnectedError() if fault == "a-dropped-connection" else TimeoutError()

    with caplog.at_level(logging.INFO, logger="leaguebot"):
        assert await has_left_server(_server(raised), ALICE) is False

    assert caplog.records
