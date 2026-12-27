"""The bot-owned channel handler: the one place the bot posts in a channel it made, edits or
deletes a message in it, and deletes that channel.

A bot-owned channel is one the bot creates for a piece of work and deletes when the work is
done, a round's results submission channel among them. It is one of the output handlers
[ARC-PST-001], and the handler sends and nothing else: **the caller says whom the post may notify**
(*mentions*, required, so that no line in such a channel leaves it to the bot's default),
`post_in_owned_channel` gives back the id of every message it posted for the caller to keep, a
text too long for one message being posted as several (`long_posts`), `edit_in_owned_channel`
edits them in place, `set_owned_buttons` changes one's buttons alone, `delete_in_owned_channel`
deletes one,
`delete_several_in_owned_channel` several in one request, and `delete_owned_channel` deletes the
channel whole, with the reason the audit log shows. Whatever Discord raises reaches the caller
unchanged, a `discord.NotFound` included; a caller that wants a reason of its own wraps the failure
in `StepFailedOnDiscord` itself.

Creating the channel, and what the dialogue in it says, are the caller's. Every function runs in
a job of the change queue and carries `posts_in_a_job`; a post off the queue cannot go through
it.
"""

from __future__ import annotations

from collections.abc import Sequence

import discord
from discord.utils import MISSING

from leaguebot.framework.services.posting.long_posts import edit_whole, post_whole
from leaguebot.framework.utils.in_a_job import posts_in_a_job


@posts_in_a_job
async def post_in_owned_channel(
    channel,
    text: str | Sequence[str],
    *,
    mentions: discord.AllowedMentions,
    view: discord.ui.View | None = None,
) -> list[int]:
    """Post *text* in the bot-owned *channel*, notifying only whom *mentions* names, and give
    the id of every message sent, in order, raising whatever Discord raises.

    *text* is one string or the pieces of one (`messages_of`). *view*, where given, is the
    buttons the post carries, on its last message."""
    parts: dict = {}
    if view is not None:
        parts["view"] = view
    sent = await post_whole(
        channel, text, parts,
        send=lambda content, given: channel.send(content, allowed_mentions=mentions, **given),
        delete=delete_in_owned_channel,
    )
    return [message.id for message in sent]


@posts_in_a_job
async def edit_in_owned_channel(
    channel,
    message_ids: Sequence[int],
    text: str | Sequence[str],
    *,
    mentions: discord.AllowedMentions,
    view: discord.ui.View | None = MISSING,
) -> tuple[list[int], list[int]]:
    """Edit the post in the messages *message_ids* of the bot-owned *channel* to show *text*,
    notifying only whom *mentions* names, and give the ids it now stands in and those it no
    longer needs, which the caller deletes (`long_posts.edit_whole`). Raises whatever Discord
    raises, a message already gone (``discord.NotFound``) included.

    *view* left out leaves the buttons as they stand; given as ``None``, they are taken off."""
    return await edit_whole(
        channel, message_ids, text, view,
        send=lambda content, buttons: channel.send(
            content, allowed_mentions=mentions, **({} if buttons is None else {"view": buttons})
        ),
        edit=lambda message, changes: message.edit(allowed_mentions=mentions, **changes),
        delete=delete_in_owned_channel,
    )


@posts_in_a_job
async def set_owned_buttons(message, view: discord.ui.View | None) -> None:
    """Give the message *message* of a bot-owned channel the buttons of *view*, or none where
    *view* is None, its text left as it is and nobody notified, raising whatever Discord raises,
    a message already gone (``discord.NotFound``) included."""
    await message.edit(allowed_mentions=discord.AllowedMentions.none(), view=view)


@posts_in_a_job
async def delete_in_owned_channel(message) -> None:
    """Delete the message *message* of a bot-owned channel, the channel left standing, raising
    whatever Discord raises, a message already gone (``discord.NotFound``) included."""
    await message.delete()


@posts_in_a_job
async def delete_several_in_owned_channel(channel, message_ids: list[int]) -> None:
    """Delete the messages *message_ids* of the bot-owned *channel* in one request, the channel
    left standing, raising whatever Discord raises: a refusal, or the channel gone
    (``discord.NotFound``).

    The bulk counterpart of `delete_in_owned_channel`, for `bulk_delete.delete_several` to hand a
    batch of messages young enough to qualify (at least two, at most a hundred, the bot holding
    Manage Messages); the choice between the two, and what a refusal leaves, is that service's.
    """
    await channel.delete_messages([discord.Object(message_id) for message_id in message_ids])


@posts_in_a_job
async def delete_owned_channel(channel, *, reason: str) -> None:
    """Delete the bot-owned *channel* whole, *reason* being what the server's audit log shows,
    raising whatever Discord raises, a channel already gone (``discord.NotFound``) included."""
    await channel.delete(reason=reason)
