"""Whether a driver has left the league's server (#1110).

`has_left_server` is the one judge of whether a driver has left, for core's `/driver` refusals and
replies and the placements reviews.
"""
from __future__ import annotations

import logging

import aiohttp
import discord

log = logging.getLogger(__name__)


async def has_left_server(guild: discord.Guild | None, account: int) -> bool:
    """Whether *account* is no longer a member of *guild*.

    The member cache first, then Discord. **Only Discord's not-found says that they have left**: a
    refusal or a failure is no answer, so it answers False and is logged on the host, rather than
    have a league told that somebody has gone who may not have. A dropped connection or a timeout
    is such a failure, and discord.py hands it on as aiohttp raises it, not as its own exception:
    raised from here, it would stop the queue after a change had saved. No *guild* answers False,
    for the same reason. It asks Discord, so no database connection is to be open where it is
    awaited.
    """
    if guild is None or guild.get_member(account) is not None:
        return False
    try:
        await guild.fetch_member(account)
    except discord.NotFound:
        return True
    except (discord.HTTPException, aiohttp.ClientError, OSError):  # a timeout is an OSError
        log.warning(
            "whether account %s has left the server could not be read, so it is not said to have",
            account,
            exc_info=True,
        )
    return False
