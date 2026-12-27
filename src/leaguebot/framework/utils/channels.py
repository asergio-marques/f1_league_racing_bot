"""channels.py - what the bot's configuration guarantees of a channel it looks up, and whether one
has been deleted.

The framework owns the cast because it rests on a guarantee of the bot's own configuration, not
on anything true of channels in general, and the check for a deleted channel because what a
server's cache says of an absent channel is the same for every module.
"""

from __future__ import annotations

from typing import cast

import discord


def as_text_channel(channel: object) -> discord.TextChannel | None:
    """*channel*, looked up by an id the league configured, as the text channel it is.

    Every channel the bot is configured with is set by a command whose parameter is a
    ``discord.TextChannel`` — one per setting — and the only channels the bot makes are text
    channels, so one resolved from a stored id is a text channel by construction. discord.py
    types a lookup by id as any kind of channel, since it cannot know that; this says what the
    configuration guarantees, once, rather than at every post. None stays None: a channel deleted
    since it was set is the caller's to report.

    A cast rather than an ``isinstance`` check. The tests hand stand-in channels through every
    path that posts, and a check would quietly turn each of them into a missing channel.
    """
    return cast("discord.TextChannel | None", channel)


def channel_gone(guild: discord.Guild, channel_id: int) -> bool:
    """Whether the channel *channel_id* has been deleted from *guild*: absent from a server that is
    available.

    Discord marks a server unavailable during an outage and until it is sent again after a
    reconnect, and the cache then holds it with no channels at all, so absence from it says
    nothing. Read ``is not True`` so that the tests' stand-in servers count as available.
    """
    return guild.unavailable is not True and guild.get_channel(channel_id) is None
