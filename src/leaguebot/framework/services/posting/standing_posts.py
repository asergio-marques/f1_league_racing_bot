"""What every standing post shares: the job that deletes the message a post replaced.

A standing post (a calendar, a lineup, an attendance sheet, a results table, a forecast) is two
jobs of a change [ARC-CHG-018, ARC-CHG-020]. The *post* job reads, as it runs, the message it
replaces from the place the owning module keeps it, posts (the picture on the first try alone, text
on every later one) and returns `{"new": <id>, "old": <id or None>, "old_channel_id": <id or None>,
"channel_id": <id>, ...}`. Its `record` saves the new id, with the channel it was posted in, in the
save that marks the job done, and it plans, through `StepResult.then`, the `delete_replaced` job
that `replaced` builds for the old message, in the channel the old one was posted in. A post
discarded plans nothing, so nothing is deleted; a deletion discarded leaves both posts standing,
and `not_deleted` names the earlier one for deletion by hand.

A post too long for one message stands in several, and its post job hands back a list of ids in
place of one. `replaced` still plans one job for them, which deletes them all, through
`bulk_delete.delete_several`, keeps those Discord refused (`left`, with a link to each in
`links`) and tries those alone again. Whatever names a deletion left undone names every link
(`left_behind`). No function under these flows commits
its own id.

A try after a `record` that failed removes the copy it sent first: each post job begins with
`remove_kept`, which deletes the ids in the job's kept result and raises `StepFailedOnDiscord`,
keeping what is left, where Discord refuses. A post that is not a standing one may hand it the
delete of its own kind, as the heading over a round's verdicts does.

The delete itself is the standing-post handler's (`standing_post_handler.delete_standing`, and
`delete_standings` for several), which `_delete_replaced` goes through, and `remove_kept` where
its caller hands it no other; this module keeps the jobs.

There are three delete sites, and this is the generic one. `review_posting`'s `delete_message` is
what a review uses for its tables, its sheet and its lineup, and weather's `delete_forecast` has a
`record` of its own, since a forecast's row is keyed by phase and is forgotten with its message.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any, overload

import discord

from leaguebot.framework.models.change import (
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
)
from leaguebot.framework.services.queue.change_types import Step, StepContext, StepView
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.framework.services.posting.bulk_delete import delete_several
from leaguebot.framework.services.posting.standing_post_handler import (
    delete_standing,
    delete_standings,
)
from leaguebot.framework.utils.league_bot import LeagueBot
from leaguebot.framework.utils.league_server import league_guild

DELETE_REPLACED = "delete_replaced"


@overload
def posted_in(recorded: int | str | None, present: int) -> int: ...
@overload
def posted_in(recorded: int | str | None, present: int | None) -> int | None: ...
def posted_in(recorded: int | str | None, present: int | None) -> int | None:
    """The channel a replaced post is looked for in: the one recorded beside its id, else *present*.

    A division's channel can move after a post is made, and the next post goes to the new one; the
    old post stands in the channel it was posted in, so that is where its delete is aimed. Where no
    channel is recorded the delete falls back to the division's present channel, as weather's
    does, and no database constraint pairs a message id with its channel. A NULL comes only from a
    row written before the column existed; a channel left beside a cleared id is never read, since
    no id is looked for there, and the next record overwrites both. Pinned by
    `test_replaced_plans_one_delete_of_the_old_message_in_the_channel_it_was_posted_in`, whose
    "none recorded" case is this fallback."""
    return present if recorded is None else int(recorded)


def _ids(value: int | str | Sequence[int] | None) -> list[int]:
    """The message ids *value* names: one, a list of them, or none."""
    if value is None:
        return []
    if isinstance(value, (int, str)):
        return [int(value)]
    return [int(each) for each in value]


def replaced(
    channel_id: int | None, old: int | str | Sequence[int] | None,
    new: int | Sequence[int] | None, *, what: str,
    division_name: str, name: str = DELETE_REPLACED, old_channel_id: int | str | None = None,
) -> tuple[PlannedStep, ...]:
    """The one job that deletes *old*, the message or messages a post replaced, or none where
    there is nothing to delete: no old message, none of the old that is not also *new*, or no
    channel to look in. *channel_id* is the division's present channel and *old_channel_id* the
    one *old* was posted in (see `posted_in`). A module whose deletion wears a name of its own
    (weather's `delete_forecast_part`) plans it as *name*."""
    kept = set(_ids(new))
    gone = [each for each in _ids(old) if each not in kept]
    if not gone or channel_id is None:
        return ()
    named: dict[str, Any] = (
        {"message_id": gone[0]} if len(gone) == 1 else {"message_ids": gone}
    )
    return (PlannedStep(name, {
        "channel_id": posted_in(old_channel_id, channel_id), **named, "what": what,
        "division_name": division_name,
    }),)


async def _guild(bot: LeagueBot) -> discord.Guild:
    guild = await league_guild(bot)
    if guild is None:
        raise GuildUnavailable("the league's server is not in the cache")
    return guild


async def _delete_replaced(ctx: StepContext) -> StepResult:
    """Delete the replaced message or messages. A channel no longer on the server completes the
    job (they went with it). One message already gone raises `NotFound`, which the queue
    completes; one of several is passed over. Any other Discord refusal stops the queue, keeping
    the link of each message left for a Discard to name, and, of several, their ids for the next
    try."""
    payload = ctx.step_payload
    channel = as_text_channel(ctx.bot.get_channel(int(payload["channel_id"])))
    if channel is None:
        # Not in the cache at all: the league's server is asked, so that a server not yet cached
        # stops the queue rather than counting the message as gone with its channel.
        guild = await _guild(ctx.bot)
        channel = as_text_channel(guild.get_channel(int(payload["channel_id"])))
    if channel is None:
        return StepResult(result={"gone": True})
    if "message_ids" in payload:
        return await _delete_each(ctx, channel)
    message = channel.get_partial_message(int(payload["message_id"]))
    try:
        await delete_standing(message)
    except discord.NotFound:
        raise
    except discord.HTTPException as exc:
        raise StepFailedOnDiscord(
            f"the earlier {payload.get('what', 'message')} could not be deleted",
            result={"link": message.jump_url},
        ) from exc
    return StepResult(result={"deleted": True})


async def _delete_each(ctx: StepContext, channel: discord.TextChannel) -> StepResult:
    """Delete the several messages of one replaced post, those an earlier try left alone where
    there was one, every one tried whatever Discord refuses of the others."""
    payload = ctx.step_payload
    ids = [int(each) for each in (ctx.kept or {}).get("left") or payload["message_ids"]]
    left, failures = await delete_several(
        channel, ids, now=ctx.now, one=delete_standing, together=delete_standings,
    )
    if left:
        raise StepFailedOnDiscord(
            f"the earlier {payload.get('what', 'message')} could not be deleted",
            result={
                "left": left,
                "links": [channel.get_partial_message(each).jump_url for each in left],
            },
        ) from failures[0]
    return StepResult(result={"deleted": True})


async def _describe_delete(ctx: StepContext) -> str:
    payload = ctx.step_payload
    return (
        f"deleting the earlier {payload.get('what', 'message')} of "
        f"**{payload.get('division_name', 'the division')}** in <#{payload['channel_id']}>"
    )


def delete_replaced_step(name: str = DELETE_REPLACED) -> Step:
    """The `delete_replaced` job, for a change type's `steps`. A change type whose delete wears
    another name in its job list (the check-in call's `delete_earlier`) builds the same step
    under *name*, so that every standing message comes down through the one delete."""
    return Step(
        name, StepKind.DELETE, _delete_replaced, describe=_describe_delete,
    )


async def remove_kept(
    bot: LeagueBot, kept: dict[str, Any] | None, *,
    delete: Callable[[Any], Awaitable[None]] = delete_standing,
) -> None:
    """Delete the messages a post job's last try sent and could not record, before it posts again.

    *kept* is the job's kept result: `new`, one id or a list, in `channel_id`. A message already
    gone, or its channel, is as good as removed. One Discord refuses to delete fails the job
    again, keeping what is left in `new`. The channel is looked up in the league's server, or
    among those the bot knows where the server is not cached. *delete* deletes one message: a
    notice's post hands its own, so that the notice comes down as one [ARC-PST-001].

    *kept*'s `new` is emptied as the messages come down, and the queue saves it where the try then
    fails, so that no Discard names a message already gone.
    """
    if not kept:
        return
    raw = kept.get("new")
    channel_id = kept.get("channel_id")
    if raw is None or channel_id is None:
        return
    ids = [int(i) for i in (raw if isinstance(raw, (list, tuple)) else [raw])]
    guild = await league_guild(bot)
    if guild is not None:
        channel = as_text_channel(guild.get_channel(int(channel_id)))
    else:
        channel = as_text_channel(bot.get_channel(int(channel_id)))
        if channel is None:
            raise GuildUnavailable("the league's server is not in the cache")
    if channel is None:
        kept["new"] = []
        return
    standing = list(ids)
    left: list[int] = []
    failure: discord.HTTPException | None = None
    for message_id in ids:
        try:
            await delete(channel.get_partial_message(message_id))
        except discord.NotFound:
            pass
        except discord.HTTPException as exc:
            left.append(message_id)
            failure = failure or exc
            continue
        standing.remove(message_id)
        kept["new"] = list(standing)
    if left:
        raise StepFailedOnDiscord(
            f"{len(left)} message{'' if len(left) == 1 else 's'} of the earlier try could not be removed",
            result={"new": left, "channel_id": int(channel_id)},
        ) from failure


def left_behind(view: StepView) -> tuple[str, str]:
    """Where the messages a discarded delete left standing are, and the word for them ("it" or
    "them"): a link to each, else, for a job that kept none, its channel, with each message's
    number where the job was to delete several."""
    result = view.result or {}
    links = [str(each) for each in result.get("links") or ()]
    if not links and result.get("link"):
        links = [str(result["link"])]
    if not links:
        channel = f"in <#{view.payload['channel_id']}>"
        several = view.payload.get("message_ids") or ()
        links = [f"message {each} {channel}" for each in several] or [channel]
    return ", ".join(links), "them" if len(links) > 1 else "it"


def not_deleted(view: StepView, name: str = DELETE_REPLACED) -> str | None:
    """The line naming a discarded `delete_replaced` (or the step of *name* a module built through
    `delete_replaced_step`) for deletion by hand, or None for any other step or one not
    discarded."""
    if view.name != name or not (view.result or {}).get("discarded"):
        return None
    payload = view.payload
    where, them = left_behind(view)
    return (
        f"**{payload.get('division_name', 'the division')}** — its earlier "
        f"{payload.get('what', 'message')} could not be deleted ({where}): delete {them} by hand."
    )
