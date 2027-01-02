"""A post too long for one message, divided, posted and edited for the three handlers that post
[ARC-PST-020]: the notice, standing-post and bot-owned channel handlers.

**It never calls Discord.** It is a service, not a handler, so each handler hands it its own send,
edit and delete of one message, as `bulk_delete.delete_several` is handed its deletes, and the
three handlers stay the only ways to post. The text is divided by `utils.messages.messages_of`.

**A post is whole or absent** [ARC-PST-022]. Where a later message fails, those already sent are
deleted at once, and what Discord raised is raised. A message that cannot be deleted is noted on
that failure (`note_left_standing`), for the queue to keep on the job it stops.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import discord
from discord.utils import MISSING

from leaguebot.framework.models.change import note_left_standing
from leaguebot.utils.messages import messages_of

log = logging.getLogger(__name__)

#: Where `edit_whole` notes on its failure how many of the messages it had to add were sent.
_SENT_BEFORE = "_messages_sent_before"

#: The parts of a post that go on its last message alone; every other part goes on each.
_ON_THE_LAST = frozenset({"embed", "embeds", "file", "files", "view"})


async def post_whole(
    channel: Any,
    text: str | Sequence[str] | None,
    parts: Mapping[str, Any],
    *,
    send: Callable[[str | None, dict[str, Any]], Awaitable[Any]],
    delete: Callable[[Any], Awaitable[None]],
) -> list[Any]:
    """Post *text* to *channel* in as many messages as it needs, in order, and give every
    message sent.

    *send* sends one message, given its text and its other parts, and *delete* deletes one it
    sent. The buttons, the picture and the embed among *parts* go on the last message. *text* is
    None for a post that is its parts alone.
    """
    messages: list[str] | list[None] = [None] if text is None else messages_of(text)
    sent: list[Any] = []
    try:
        for number, message in enumerate(messages, start=1):
            given = {
                name: part for name, part in parts.items()
                if number == len(messages) or name not in _ON_THE_LAST
            }
            sent.append(await send(message, given))
    except Exception as failure:
        await _take_down(channel, sent, failure, delete)
        raise
    return sent


async def edit_whole(
    channel: Any,
    message_ids: Sequence[int],
    text: str | Sequence[str],
    view: discord.ui.View | None,
    *,
    send: Callable[[str, discord.ui.View | None], Awaitable[Any]],
    edit: Callable[[Any, dict[str, Any]], Awaitable[Any]],
    delete: Callable[[Any], Awaitable[None]],
) -> tuple[list[int], list[int]]:
    """Edit the post standing in *message_ids* of *channel*, in order, to show *text*, and give
    the ids it now stands in and those it no longer needs, which the caller deletes.

    *send* sends one message with its buttons or none, *edit* changes one, and *delete* deletes
    one. Any messages more than stand are posted first, so that a refusal leaves the post as it
    was. *view* left out (`MISSING`) leaves the buttons as they are; given, it goes on the last
    message and the buttons come off the others. A failure after the extra messages are sent,
    a message found gone included, takes them down.
    """
    messages = messages_of(text)
    standing = [int(each) for each in message_ids]
    kept, surplus = standing[:len(messages)], standing[len(messages):]
    extra = messages[len(standing):]
    sent: list[Any] = []
    try:
        for number, message in enumerate(extra, start=1):
            last = number == len(extra) and view is not MISSING
            sent.append(await send(message, view if last else None))
        for number, (message_id, message) in enumerate(zip(kept, messages), start=1):
            changes: dict[str, Any] = {"content": message}
            if view is not MISSING:
                changes["view"] = view if not extra and number == len(kept) else None
            await edit(channel.get_partial_message(message_id), changes)
    except Exception as failure:
        setattr(failure, _SENT_BEFORE, len(sent))
        await _take_down(channel, sent, failure, delete)
        raise
    return [*kept, *(each.id for each in sent)], surplus


def sent_before(error: BaseException) -> int | None:
    """How many of the messages an edit had to add were sent before it failed with *error*, each
    of them then taken down; None where *error* is not `edit_whole`'s."""
    return getattr(error, _SENT_BEFORE, None)


async def _take_down(
    channel: Any,
    sent: list[Any],
    failure: BaseException,
    delete: Callable[[Any], Awaitable[None]],
) -> None:
    """Delete the messages *sent* before *failure*, every one tried whatever the others raise,
    and note on *failure* those still standing."""
    left: list[int] = []
    for message in sent:
        try:
            await delete(message)
        except discord.NotFound:
            pass  # gone already
        except Exception:  # noqa: BLE001 — the failure that stopped the post is what is raised
            log.exception("could not take down message %s of a post that failed", message.id)
            left.append(message.id)
    if left:
        note_left_standing(failure, channel.id, left)
