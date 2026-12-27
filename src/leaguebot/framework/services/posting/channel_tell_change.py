"""`channel.tell`: a change that tells a channel one line, on the change queue.

A job or a start-up step that needs a one-line notice in a channel asks this change, as the bot's.
Its one job, `tell`, posts the payload's `text` in the channel `channel_id`, and stops the queue
where Discord refuses the post or the channel is gone, to be tried again on the schedule or
discarded. The line mentions nobody but the member the payload's `mention` names, by id. It is
repeatable: two requests for the same line are two lines.

**A line too long for one message is posted as several** by the notice handler [ARC-PST-020].
Where one of them fails, those already sent are taken down and the next try posts the whole line;
one Discord would not delete is kept on the job, and that try removes it first
(`standing_posts.remove_kept`) [ARC-PST-022]. Pinned by `test_a_long_tell_is_posted_in_parts`.
Every message posted is kept on the job too, for a line posted and then not saved as done.

The mid-season confirmation uses it, to tell the review's channel that the placements were not
confirmed.
`season_approval_tell_change` is left as it is: folding it in would be a refactor.
"""
from __future__ import annotations

import discord

from leaguebot.framework.models.change import (
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_types import ChangeType, CheckContext, Step, StepContext
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.posting.notice_handler import send_notice
from leaguebot.framework.utils.in_a_job import posts_in_a_job

KIND = "channel.tell"
TELL = "tell"


@posts_in_a_job
async def _tell(ctx: StepContext) -> StepResult:
    """Post the line, first removing what the last try left standing. A channel no longer on the
    server stops the queue naming it; whatever Discord refuses raises through, and the worker
    stops the queue at the job."""
    await standing_posts.remove_kept(ctx.bot, ctx.kept)
    channel_id = int(ctx.payload["channel_id"])
    channel = ctx.bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await ctx.bot.fetch_channel(channel_id)
        except discord.NotFound as exc:
            raise StepFailedOnDiscord(
                f"the channel <#{channel_id}> no longer exists or cannot be posted in"
            ) from exc
    mention = ctx.payload.get("mention")
    allowed = (
        discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(id=int(mention))])
        if mention is not None
        else discord.AllowedMentions.none()
    )
    sent = await send_notice(channel, str(ctx.payload["text"]), mentions=allowed)
    return StepResult(
        result={"told": True, "new": [each.id for each in sent], "channel_id": channel_id}
    )


async def _describe(ctx: StepContext) -> str:
    return f"telling <#{ctx.payload['channel_id']}> one line"


async def _check(_ctx: CheckContext) -> Verdict:
    return Verdict.go()


def channel_tell_change() -> ChangeType:
    """The `channel.tell` change type, for the builder to register."""
    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(TELL),),
        steps={TELL: Step(TELL, StepKind.ACT, _tell, describe=_describe)},
        check=_check,
        key=lambda payload: (
            f"{KIND}:{payload['channel_id']}:{payload.get('mention')}:{payload['text']}"
        ),
        doing=lambda payload: f"Telling <#{payload['channel_id']}> one line",
        outcome=lambda _ctx: "",
        repeatable=True,
    )

