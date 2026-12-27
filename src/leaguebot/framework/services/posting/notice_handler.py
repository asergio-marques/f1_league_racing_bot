"""The notice handler: the one place the bot sends, edits and deletes a notice.

A notice is a message posted to say something to whoever is waiting in a channel. It is one of
the output handlers [ARC-PST-001], and the handler sends and nothing else: **the caller says
whom the notice may notify** (*mentions*, required, so that no notice leaves it to the bot's
default), the handler gives back every message it posted, and whatever Discord raises reaches
the caller unchanged, a `discord.NotFound` included, so that the change queue's own handling of a refusal
goes on as before. A caller that wants a reason of its own wraps the failure in
`StepFailedOnDiscord` itself. Every function runs in a job of the change queue and carries
`posts_in_a_job`; a post off the queue cannot go through it.

**The "drawing graphics" notice is one use of it**, and the one this file began as.
Rendering is slow — Inkscape on the Raspberry Pi the bot runs on takes seconds per
graphic, and several of the bot's jobs draw eight or more in a row. That is a long
silence in a channel somebody is watching, with nothing to say the bot is still working.

**That notice goes where the command that caused it was issued**, not where the graphics
land. A batch may post into three different channels — results, standings and verdicts
each have their own — but the person waiting is the one who ran the command, and the
readers of a standings channel are not waiting for anything. So there are two homes in
practice: the bot interaction channel for what a manager types, and the round's results
submission channel for what the results flow does, that flow's "command" being a button
press inside it.

That notice is **deleted**, never edited into a summary. Nothing it says survives, so
nothing worth keeping may go in it: faults belong in the posts themselves and in the log,
which is where they already go. It is posted and taken down by two jobs of the change that draws
the graphics; `send_notice` and `delete_notice` are what those jobs call.

**`send_notice` is also the season review's posting point** (`season_review_changes`): its
pictures, report sections and question are sent through it with their other parts (*parts*), so
that core keeps one send of its own rather than a second beside it for the review alone.
A text too long for one message is posted as several (`long_posts`). `edit_notice` edits one
message in place, its embed, buttons and attachments: the check-in call is, as drivers answer and
when its buttons come off at the deadline. An edit of a post's text goes through `long_posts`, as
`edit_standing` and `edit_in_owned_channel` do.

A cancellation's own notice is posted and found through `cancellation_notice_service`
(`post_cancellation_notice`, `require_division`), core's own part of a cancellation, not through
this file: posting one calls `send_notice` for the actual send, but answering "no channel is
set" and finding the division are not sending, so they stay out of the handler that does only
that.
"""

from __future__ import annotations

from collections.abc import Sequence

import discord

from leaguebot.framework.services.posting.long_posts import post_whole
from leaguebot.framework.utils.in_a_job import posts_in_a_job


@posts_in_a_job
async def send_notice(
    channel, text: str | Sequence[str] | None, *, mentions: discord.AllowedMentions, **parts
) -> list[discord.Message]:
    """Send the notice *text* to *channel* and give every message posted, in order, raising
    whatever Discord raises. *text* is one string or the pieces of one (`messages_of`), and is
    None for a notice that is its parts alone, the check-in call's embed with no role to mention.

    *mentions* says whom the notice may notify, and is required: a caller that wants nobody
    notified says so with ``AllowedMentions.none()``. *parts* are the message's other parts (a
    ``file``, a ``view``, ``silent``) for a post that is more than a line: the season review's
    pictures and question, and a cancellation note sent silently.
    """
    return await post_whole(
        channel, text, parts,
        send=lambda content, given: channel.send(content, allowed_mentions=mentions, **given),
        delete=delete_notice,
    )


@posts_in_a_job
async def edit_notice(message, *, mentions: discord.AllowedMentions, **parts) -> None:
    """Edit the notice *message* in place with *parts* (its ``embed``, ``view`` or
    ``attachments``), raising whatever Discord raises, a message already gone
    (``discord.NotFound``) included. A post's text is not edited here: that goes through
    `long_posts`, which divides it.

    *mentions* says whom the edited notice may notify, and is required.
    """
    await message.edit(allowed_mentions=mentions, **parts)


@posts_in_a_job
async def delete_notice(message) -> None:
    """Delete the notice *message*, raising whatever Discord raises, a message already gone
    (``discord.NotFound``) included.

    The delete of a notice, for a caller that decides for itself what a notice
    already gone, or one that cannot be deleted, means.
    """
    await message.delete()


@posts_in_a_job
async def delete_notices(channel, message_ids: list[int]) -> None:
    """Delete the notices *message_ids* of *channel* in one request, raising whatever Discord
    raises: a refusal, or the channel gone (``discord.NotFound``).

    The bulk counterpart of `delete_notice`, for `bulk_delete.delete_several` to hand a batch of
    messages young enough to qualify (at least two, at most a hundred, the bot holding Manage
    Messages); the choice between the two, and what a refusal leaves, is that service's.
    """
    await channel.delete_messages([discord.Object(message_id) for message_id in message_ids])
