"""The one place signup sends a line into a channel of its own (docs/design/architecture.md,
"Posting to Discord").

Every post signup makes as a job goes through here, so the module has one posting step to list and
every post states who it may notify. The posting itself is core's: a line in a driver's signup
channel, a channel the bot made for that driver, goes through the bot-owned channel handler
(`post` and `delete_channel`), and the information message and the closed notice, which the bot
keeps standing in the signup channel, through the standing-post handler (`post_standing_message`).
What is signup's is the wrap: where Discord refuses a post, the job fails with the reason the
caller gives.

The edits signup makes to messages it did not just post are decoration, so a refusal of one is
handed back for the caller to note, never raised: `replace_view` swaps the buttons of one message
the caller knows by id, and `take_buttons_down` reads a driver's signup channel back and takes the
buttons off the bot's own messages in it. That read is the exception the architecture states for a
channel holding one driver's dialogue. Each edit goes through the bot-owned channel handler's
`edit_in_owned_channel`.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Literal

import discord

from leaguebot.framework.models.change import StepFailedOnDiscord
from leaguebot.framework.services.posting.owned_channel_handler import (
    delete_owned_channel,
    edit_in_owned_channel,
    post_in_owned_channel,
)
from leaguebot.framework.services.posting.standing_post_handler import post_standing
from leaguebot.framework.utils.in_a_job import posts_in_a_job

__all__ = [
    "ButtonsTaken", "delete_channel", "post", "post_standing_message", "replace_view",
    "take_buttons_down",
]


@posts_in_a_job
async def post(
    channel: discord.TextChannel, text: str, *, mentions: discord.AllowedMentions,
    refused: str, view: discord.ui.View | None = None,
) -> int:
    """Send *text*, with *view* where given, to the driver's signup *channel*, notifying only what
    *mentions* allows, and give the id of the message posted. Raises `StepFailedOnDiscord` with
    *refused* where Discord refuses it."""
    try:
        return await post_in_owned_channel(channel, text, mentions=mentions, view=view)
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(refused) from error


@posts_in_a_job
async def post_standing_message(
    channel: discord.TextChannel, text: str | None = None, *, mentions: discord.AllowedMentions,
    refused: str, embed: discord.Embed | None = None, view: discord.ui.View | None = None,
) -> int:
    """Send the standing post of *text*, *embed* and *view*, whichever are given, to the signup
    *channel*, notifying only what *mentions* allows, and give the id of the message posted. Raises
    `StepFailedOnDiscord` with *refused* where Discord refuses it."""
    try:
        return await post_standing(channel, text, mentions=mentions, embed=embed, view=view)
    except discord.HTTPException as error:
        raise StepFailedOnDiscord(refused) from error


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
        await edit_in_owned_channel(
            channel.get_partial_message(message_id), mentions=discord.AllowedMentions.none(),
            view=view,
        )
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
                await edit_in_owned_channel(
                    message, mentions=discord.AllowedMentions.none(),
                    view=None if leaving is None else leaving(),
                )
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
