"""The one place signup sends a line into a channel of its own [ARC-PST-001].

Every post signup makes as a job goes through here, so the module has one posting step to list and
every post states who it may notify. The posting itself is core's: a line in a driver's signup
channel, a channel the bot made for that driver, goes through the bot-owned channel handler
(`post` and `delete_channel`), and the information message and the closed notice, which the bot
keeps standing in the signup channel, through the standing-post handler (`post_standing_message`,
and `delete_standing_parts` for the information message, which runs to as many messages as its
text needs). What is signup's is the wrap: where Discord refuses a post, the job fails with the
reason the caller gives.

The edits signup makes to messages it did not just post are decoration, so a refusal of one is
handed back for the caller to note, never raised: `replace_view` swaps the buttons of one message
the caller knows by id, and `take_buttons_down` reads a driver's signup channel back and takes the
buttons off the bot's own messages in it. That read is the exception [ARC-CHG-021] states for a
channel holding one driver's dialogue. Each edit goes through the bot-owned channel handler's
`edit_in_owned_channel`.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Literal

import discord

from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.framework.services.posting.owned_channel_handler import (
    delete_owned_channel,
    post_in_owned_channel,
    set_owned_buttons,
)
from leaguebot.framework.services.posting.bulk_delete import delete_several
from leaguebot.framework.services.posting.standing_post_handler import (
    delete_standing,
    delete_standings,
    post_standing,
)
from leaguebot.framework.utils.in_a_job import posts_in_a_job

__all__ = [
    "ButtonsTaken", "delete_channel", "delete_standing_parts", "post", "post_standing_message",
    "replace_view", "take_buttons_down",
]


@posts_in_a_job
async def post(
    channel: discord.TextChannel, text: str, *, mentions: discord.AllowedMentions,
    refused: str, view: discord.ui.View | None = None,
) -> list[int]:
    """Send *text*, with *view* where given, to the driver's signup *channel*, notifying only what
    *mentions* allows, and give the ids of the messages posted, in order, *view* on the last.
    A job that may post several keeps them all [ARC-PST-021]. Raises `StepFailedOnDiscord` with
    *refused* where Discord refuses one."""
    try:
        return await post_in_owned_channel(channel, text, mentions=mentions, view=view)
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(refused) from error


@posts_in_a_job
async def post_standing_message(
    channel: discord.TextChannel, text: str | Sequence[str] | None = None, *,
    mentions: discord.AllowedMentions, refused: str, view: discord.ui.View | None = None,
) -> list[int]:
    """Send the standing post of *text* and *view*, whichever are given, to the signup *channel*,
    notifying only what *mentions* allows, and give the ids of the messages posted, in order.
    *text* is one string or the pieces of one, posted as several messages where it is too long
    for one, *view* on the last [ARC-PST-020].

    Raises `StepFailedOnDiscord` with *refused* where Discord refuses one. Those already sent are
    taken down, and any Discord would not delete is noted on the failure, for the job to keep
    [ARC-PST-022]."""
    try:
        return await post_standing(channel, text, mentions=mentions, view=view)
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(refused) from error


@posts_in_a_job
async def delete_standing_parts(
    channel: discord.TextChannel, message_ids: Iterable[int], *, now: datetime, what: str,
) -> None:
    """Delete the standing messages *message_ids* from the signup *channel*, a message already
    gone passed over and every other deletion attempted. Messages under fourteen days old at
    *now*, the job's clock, go in one request where the bot may manage messages in the channel,
    and the rest one at a time (`bulk_delete.delete_several`).

    Raises `StepFailedOnDiscord` naming *what*, once the rest are tried, where Discord refuses a
    deletion; its `result` holds the ids still standing (``leftover``)."""
    left, failures = await delete_several(
        channel, [int(each) for each in message_ids], now=now,
        one=delete_standing, together=delete_standings,
    )
    if left:
        raise StepFailedOnDiscord(
            f"the {what} could not be taken down", result={"leftover": left},
        ) from failures[0]


@posts_in_a_job
async def delete_channel(channel: discord.abc.GuildChannel, *, reason: str) -> None:
    """Delete *channel*, a driver's signup channel, for *reason*.

    The one place signup deletes a channel of its own as a job. Raises `discord.NotFound` where
    the channel is already gone and `discord.HTTPException` where Discord refuses; each job says
    what either means for it.
    """
    await delete_owned_channel(channel, reason=reason)


@posts_in_a_job
async def replace_view(
    channel: discord.TextChannel, message_id: int, view: discord.ui.View | None,
) -> Literal["done", "gone", "refused"]:
    """Give the message *message_id* of the driver's signup *channel* the buttons of *view*, or
    none where *view* is None, notifying no one, and say what became of it: ``"done"``,
    ``"gone"`` where the message no longer stands, or ``"refused"`` where Discord will not let
    it. The message is addressed by its id and not read, so no history is needed. Only
    `discord.HTTPException` is caught, by name: any other fault raises and stops the job's lane.
    """
    try:
        await set_owned_buttons(channel.get_partial_message(message_id), view)
    except discord.NotFound:
        return "gone"
    except discord.HTTPException:
        return "refused"
    return "done"


@dataclasses.dataclass(frozen=True)
class ButtonsTaken:
    """What `take_buttons_down` found of the buttons it was to take down: the messages it found
    gone when it edited them (*gone*), and the refusals of Discord, to read the channel or to edit
    a message, it met (*refused*)."""

    gone: int = 0
    refused: int = 0


@posts_in_a_job
async def take_buttons_down(
    channel: discord.TextChannel, *, me: discord.ClientUser | None,
    matches: Callable[[str | None], bool],
    leaving: Callable[[], discord.ui.View] | None = None,
) -> ButtonsTaken:
    """Take the buttons off every message *me* posted in the driver's signup *channel* that
    carries one whose `custom_id` satisfies *matches*, by reading the channel back and editing
    each such message to carry *leaving*'s view, made afresh for each message, or no view at all
    where *leaving* is None, notifying no one.

    Without *leaving*, every button of such a message goes with it, whole row and all. A message
    found gone is counted in `ButtonsTaken.gone`; a refusal by Discord to read the channel or to
    edit a message, in `ButtonsTaken.refused`, the rest of the messages still being tried after a
    refused edit. Only `discord.HTTPException` is caught, by name: any other fault raises and
    stops the job's lane as it should.
    """
    gone = refused = 0
    try:
        async for message in channel.history(limit=None):
            if message.author != me or not _carries(message, matches):
                continue
            try:
                await set_owned_buttons(message, None if leaving is None else leaving())
            except discord.NotFound:
                gone += 1
            except discord.HTTPException:
                refused += 1
    except discord.HTTPException:
        refused += 1
    return ButtonsTaken(gone=gone, refused=refused)


def _carries(message: discord.Message, matches: Callable[[str | None], bool]) -> bool:
    """Whether *message* carries a button whose `custom_id` satisfies *matches*."""
    return any(
        matches(getattr(button, "custom_id", None))
        for row in message.components if isinstance(row, discord.ActionRow)
        for button in row.children
    )
