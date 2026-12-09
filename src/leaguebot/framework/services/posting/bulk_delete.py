"""Several of the bot's messages in one channel, deleted together where Discord allows it.

A change that takes down several messages of one channel, planning one job and one request for
each, runs into Discord's per-channel limit on deletes: nothing is lost, but the take-down takes
seconds and the host log fills with rate-limit warnings. `delete_several` deletes them in as few
requests as Discord will take.

**It deletes nothing itself.** It is a service, not a handler (`docs/design/architecture.md`,
"Posting to Discord"), so it is handed the handler's single delete (*one*, given a message) and
bulk delete (*together*, given the channel and the ids), and every deletion goes through one of
them, in the job that called it. The caller's handler decides what a failure raises; this module
catches `discord.NotFound` and `discord.HTTPException` by name, never anything broader.

**Which messages go in bulk.** Discord bulk-deletes only messages under fourteen days old, and
rejects the whole request, not the one old message, if any is older. Age is judged from the
message's id, which holds its time of posting, against the *now* the caller passes (the change
queue's clock), with a minute's margin so that a message ageing past the line mid-run does not
spoil a request. Young messages go in requests of at most a hundred, the most Discord takes;
every other message is deleted on its own, in the order given. A request of one message is a
single delete, so a lone young message goes on its own too.

**Manage Messages is never asked for.** A bulk delete needs it, and results deliberately does not
request it of a league's channels. So messages go in bulk only where the bot already holds the
permission in the channel; a bot member that cannot be resolved counts as not holding it. Where
it does not, every message is deleted on its own, as before.

**A refused bulk request falls back.** Where Discord refuses a request for any reason other than
the channel being gone, its messages are tried one at a time, so that what is left names exactly
the messages Discord refused rather than the whole batch. A message already gone (`NotFound` on a
single delete) is not left; a bulk request on a channel that is gone (`NotFound`) leaves none of
its messages, and ids already gone inside a bulk request are harmless to Discord.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timedelta
from typing import Any

import discord

#: Discord bulk-deletes only messages younger than fourteen days. A minute's margin keeps a
#: message that ages past the line mid-run out of a bulk request that would then be refused.
BULK_AGE = timedelta(days=14) - timedelta(minutes=1)

#: The most messages one bulk request takes.
BULK_MOST = 100


def qualifies(message_id: int, now: datetime) -> bool:
    """Whether the message *message_id* is young enough, at *now*, for a bulk request."""
    return now - discord.utils.snowflake_time(message_id) < BULK_AGE


def _may_manage_messages(channel: Any) -> bool:
    """Whether the bot holds Manage Messages in *channel*; False where its member is not found."""
    me = channel.guild.me
    return me is not None and bool(channel.permissions_for(me).manage_messages)


async def delete_several(
    channel: Any,
    message_ids: Sequence[int],
    *,
    now: datetime,
    one: Callable[[Any], Awaitable[Any]],
    together: Callable[[Any, list[int]], Awaitable[Any]],
) -> tuple[list[int], list[discord.HTTPException]]:
    """Delete the messages *message_ids* of *channel*, as the module docstring says, and give
    back the ids left standing and the refusals that left them, in the order they happened.

    *one* deletes a single message, given it (`channel.get_partial_message`); *together* deletes
    the ids it is given in one request. A message already gone is not left.
    """
    left: list[int] = []
    failures: list[discord.HTTPException] = []
    alone = set(message_ids)

    if _may_manage_messages(channel):
        young = [i for i in message_ids if qualifies(i, now)]
        for start in range(0, len(young), BULK_MOST):
            batch = young[start:start + BULK_MOST]
            if len(batch) < 2:
                continue
            try:
                await together(channel, batch)
            except discord.NotFound:
                pass  # the channel is gone, and its messages with it
            except discord.HTTPException:
                continue  # refused: each is tried on its own below
            alone.difference_update(batch)

    for message_id in [i for i in message_ids if i in alone]:
        try:
            await one(channel.get_partial_message(message_id))
        except discord.NotFound:
            pass  # gone already
        except discord.HTTPException as error:
            left.append(message_id)
            failures.append(error)
    return left, failures
