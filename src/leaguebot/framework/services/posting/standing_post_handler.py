"""The standing-post handler: the one place a standing post is posted, edited and deleted.

A standing post is one the bot keeps up to date in place: a calendar, a team lineup, the hub
panel, a weather forecast. It is one of the output handlers [ARC-PST-001], and the handler sends and
nothing else: **the caller says whom the post may notify** (*mentions*, required, so that no
standing post leaves it to the bot's default), `post_standing` gives back the id of every message it
posted for the caller to keep, a text too long for one message being posted as several
(`long_posts`), `edit_standing` edits them in place, and `delete_standing` deletes one a new
post replaced, `delete_standings` several of one channel in one request. Whatever Discord raises
reaches the caller unchanged, a `discord.NotFound` included, so that the change queue's own handling
of a message already gone goes on as before; a caller that wants a reason of its own wraps the
failure in `StepFailedOnDiscord` itself.

What the caller keeps is its own: the jobs that remember the new id and delete the old message
are `standing_posts`', or `poster`'s for a module on the shared part of posting, and a picture a
post carries is built and closed by the caller. Every function runs in a job of the change queue and
carries `posts_in_a_job`; a post off the queue cannot go through it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from itertools import count

import discord
from discord.utils import MISSING

from leaguebot.framework.services.posting.long_posts import edit_whole, post_whole
from leaguebot.framework.utils.in_a_job import posts_in_a_job


@posts_in_a_job
async def post_standing(
    channel,
    content: str | Sequence[str] | None = None,
    *,
    mentions: discord.AllowedMentions,
    embed: discord.Embed | None = None,
    file: discord.File | None = None,
    view: discord.ui.View | None = None,
    silent: bool = False,
    nonce: Callable[[int], str] | None = None,
) -> list[int]:
    """Post a standing post to *channel*, notifying only whom *mentions* names, and give the
    id of every message sent, in order, raising whatever Discord raises.

    The post is whichever of *content*, *embed*, *file* and *view* are given. *content* is one
    string or the pieces of one (`messages_of`), posted as several messages where it is too long
    for one, the embed, picture and buttons on the last.

    *silent* sends it without a notification. *nonce*, where given, is the tag of each message
    sent, by its place in the post (0, 1, ...): for the few minutes Discord knows a tag it gives
    back the message it already took under it, so that a try made then, after one whose answer was
    lost, posts no second copy.
    """
    parts: dict = {}
    if embed is not None:
        parts["embed"] = embed
    if file is not None:
        parts["file"] = file
    if view is not None:
        parts["view"] = view
    plain: dict = {"allowed_mentions": mentions}
    if silent:
        plain["silent"] = True
    places = count()
    sent = await post_whole(
        channel, content, parts,
        send=lambda text, given: channel.send(
            text, **plain, **given,
            **({} if nonce is None else {"nonce": nonce(next(places))})),
        delete=delete_standing,
    )
    return [message.id for message in sent]


@posts_in_a_job
async def edit_standing(
    channel,
    message_ids: Sequence[int],
    content: str | Sequence[str],
    *,
    mentions: discord.AllowedMentions,
    view: discord.ui.View | None = MISSING,
    attachments: list[discord.File] = MISSING,
    silent: bool = False,
    nonce: Callable[[int], str] | None = None,
) -> tuple[list[int], list[int]]:
    """Edit the standing post in the messages *message_ids* of *channel* to show *content*,
    notifying only whom *mentions* names, and give the ids it now stands in and those it no
    longer needs, which the caller deletes (`long_posts.edit_whole`). Raises whatever Discord
    raises, a message already gone (``discord.NotFound``) included.

    *view* left out leaves the buttons as they stand; given as ``None``, they are taken off, as
    the hub panel's are when nothing is offered. *attachments* left out leaves the files as they
    stand; given, each message edited holds those and no other, none where it is empty.

    *silent* and *nonce* are for the messages the edit has to send beyond those that stand, as
    `post_standing` has them.
    """
    places = count()
    plain: dict = {"allowed_mentions": mentions}
    if silent:
        plain["silent"] = True
    files: dict = {} if attachments is MISSING else {"attachments": attachments}
    return await edit_whole(
        channel, message_ids, content, view,
        send=lambda text, buttons: channel.send(
            text, **plain, **({} if buttons is None else {"view": buttons}),
            **({} if nonce is None else {"nonce": nonce(next(places))}),
        ),
        edit=lambda message, changes: message.edit(
            allowed_mentions=mentions, **changes, **files),
        delete=delete_standing,
    )


@posts_in_a_job
async def delete_standing(message) -> None:
    """Delete the standing post *message*, the one a new post replaced, raising whatever Discord
    raises, a message already gone (``discord.NotFound``) included. What a refusal means is the
    caller's to decide (`standing_posts`)."""
    await message.delete()


@posts_in_a_job
async def delete_standings(channel, message_ids: list[int]) -> None:
    """Delete the standing posts *message_ids* of *channel* in one request, raising whatever
    Discord raises: a refusal, or the channel gone (``discord.NotFound``).

    The bulk counterpart of `delete_standing`, for `bulk_delete.delete_several` to hand a batch of
    messages young enough to qualify (at least two, at most a hundred, the bot holding Manage
    Messages); the choice between the two, and what a refusal leaves, is that service's.
    """
    await channel.delete_messages([discord.Object(message_id) for message_id in message_ids])
