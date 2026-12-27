"""Posting a round's approval question on the round's lane (#439, slice 6b, C56).

No Penalties / Confirm, and clearing the staged penalties and confirming, end the penalty review's
staging with a question: the approval message, whose Approve commits the review as it stands. It is
a change, `results.review.confirm`, asked with the press and run on the round's lane (the
submission channel's, `channel:<id>`), behind any staging asked before it. The manager is told it
is under way at once.

Its one job, `post_approval`, posts the message and holds its id on the review, and its record
saves the id on `round_submission_channels.approval_message_id`, where a later staging reads it to
withdraw the message (`review_stage_change`). A message Discord refuses stops the round's lane alone
at that job, with Retry and Discard; no id is saved.

**The check** is the review's own (`_review_moved_on`, as a staging's), and that the submission
channel can still be reached: where it cannot, the press is refused, the manager told the
approval question could not be posted, and nothing is started [RES-REV-083]. It is asked again as
the change comes up to run.

**A replaced question is deleted after the new one is up** (#783). Pressing again, on either
stage, posts the new question first and records it; a step of its own, `withdraw_approval`, then
deletes the parts of the one it replaced, the state's and the row's, so that both stand until it
has run. A post Discord refuses leaves the old question standing, still the one the row names, and
a deletion it refuses stops the lane there with both standing, until Retry. The old one's Approve
is refused meanwhile, as it is no longer the recorded one.

An amendment's review is confirmed alike, in its amend channel, its message kept in memory alone.

**Both stages ask.** The payload's ``appeals`` names the stage: the appeals review's No Changes /
Confirm posts its question the same way (#783), its message the appeals approval question, whose
Approve commits the appeals. The one job posts either, and the check is the stage's own.

The payload is ``round_id``, ``division_id``, ``channel_id`` (the lane), ``amendment``, ``appeals``, ``doing`` and ``reply``
(what the manager is told while it is under way and once it is posted), and ``log`` (the line the
press leaves in the log channel, ``what`` and ``detail``; None where the staging asked just before
it wrote the press's line).
"""
from __future__ import annotations

from typing import Any

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.queue_records import (
    unfinished,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.results.services.review import (
    appeals_review_views, penalty_review_views, review_posting, review_state,
)
from leaguebot.results.services.review.penalty_review_views import approval_unreachable
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.results.services.review.review_message_parts import (
    delete_parts, ids_as_text, parts_left_by, parts_of, standing_parts,
)
from leaguebot.results.services.review.review_state import PenaltyReviewState, held_review
from leaguebot.results.services.review.review_stage_change import (
    KIND as STAGE_KIND,
    approval_on_the_row,
    approval_parts_on_the_row,
    conversation_open,
    lane_of,
)

__all__ = [
    "KIND",
    "approval_wait_refusal",
    "review_confirm_change",
    "staging_in_hand",
]

KIND = "results.review.confirm"

POST_APPROVAL = "post_approval"
WITHDRAW_APPROVAL = review_posting.WITHDRAW_APPROVAL

#: What an Approve answers while a change to the review is still to be shown (C56a).
STAGING_IN_HAND = (
    "\u23f3 A change to this review is still being shown. Press Approve once it appears."
)

#: What an Approve answers once the approval message it was pressed on has been replaced.
APPROVAL_REPLACED = (
    "\u274c This approval message has been replaced by a newer one in this channel. Use that one."
)


async def staging_in_hand(
    db_path: str,
    round_id: int,
    *,
    amendment: bool = False,
) -> bool:
    """Whether the review's lane holds a staging or a confirmation in hand, a stopped one included.

    A round's own review counts only those of the channel the submission row names: one left
    stopped on the lane of a channel since deleted and replaced holds nothing of the round
    [RES-REV-011].

    Both are asked with the press that made them and shown on the lane in their turn; an Approve
    pressed before they are shown would approve a review the manager has not yet seen as it stands
    (C56a). The review is the round's own, or the amendment's where *amendment* is set: the two
    keep their lanes apart, as their channels are.
    """
    held = [
        p for p in await unfinished(db_path, [STAGE_KIND, KIND])
        if int(p["round_id"]) == round_id and bool(p.get("amendment")) == amendment
    ]
    if not held or amendment:
        return bool(held)
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
    return row is None or any(int(p["channel_id"]) == int(row["channel_id"]) for p in held)


async def approval_wait_refusal(
    db_path: str,
    round_id: int,
    approval_message_id: int | None,
    *,
    amendment: bool = False,
) -> str | None:
    """Why an Approve must wait, or None: a staging or confirmation is in hand on the review's
    lane, or, for a round's own review, the approval message it was pressed on is no longer the one
    the submission row names. A press that carries no approval message (the prompt's Approve, its
    state's message cleared by a staging whose withdrawal was discarded) has none to be replaced,
    so the row's alone never refuses it. Read from the database alone, so the press and the change as it runs
    read one rule. An amendment keeps its approval message in memory alone, so only the first
    reason applies to it."""
    if await staging_in_hand(db_path, round_id, amendment=amendment):
        return STAGING_IN_HAND
    if (
        not amendment
        and approval_message_id is not None
        and await approval_on_the_row(db_path, round_id) != approval_message_id
    ):
        return APPROVAL_REPLACED
    return None


def _held(payload: dict[str, Any]) -> PenaltyReviewState | None:
    """The review the question is posted in: the round's, at the stage the payload names."""
    return held_review(int(payload["round_id"]), appeals=bool(payload.get("appeals")))


async def _post_approval(ctx: StepContext) -> StepResult:
    """Post the approval message, and plan the deletion of the one it replaces after it. Both
    stand until that step has run: the question standing is read before the post (the state's and
    the submission row's, an amendment's being the state's alone), and the post takes down
    nothing, so that a post Discord refuses leaves the review its old question. A try that posted
    some parts of the question and was refused at a later one left them standing: they are taken
    down before it is posted whole again."""
    state = _held(ctx.payload)
    if state is None:
        return StepResult(result={"dropped": True})
    # What a post refused part-way could not take down, then what a try posted whole and could
    # not record.
    await standing_posts.remove_kept(ctx.bot, ctx.kept)
    kept = parts_left_by(ctx.kept)
    channel = as_text_channel(state.bot.get_channel(state.submission_channel_id))
    if kept and channel is not None:
        await delete_parts(
            channel, kept, now=ctx.now, what="part of the approval question a refused try left"
        )
    replaced = standing_parts(state.approval_message_ids, state.approval_message_id)
    if not ctx.payload.get("amendment"):
        replaced += await approval_parts_on_the_row(ctx.db_path, state.round_id)
    if ctx.payload.get("appeals"):
        parts = await appeals_review_views._show_appeals_approval_step(None, state)
    else:
        parts = await penalty_review_views._show_approval_step(None, state)
    if parts is None:
        return StepResult(result={"unreachable": True})
    log = ctx.payload.get("log")
    lines: tuple[str, ...] = ()
    if log is not None:
        lines = (f"{ctx.named} | {log['what']} | Success" + "".join(
            f"\n  {detail}" for detail in log["detail"]
        ),)
    return StepResult(
        result={"message_id": parts[-1], "message_ids": parts},
        then=review_posting._deletes(
            state.submission_channel_id, [part for part in replaced if part not in parts],
            "approval message", kind="owned", name=WITHDRAW_APPROVAL, round_id=state.round_id,
        ),
        lines=lines,
    )


async def _save_the_id(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """The record of the post: the submission row names the approval message."""
    message_id = result.result.get("message_id")
    if message_id is None or ctx.payload.get("amendment"):
        return
    await db.execute(
        "UPDATE round_submission_channels SET approval_message_id = ?, "
        "approval_message_ids = ? WHERE round_id = ?",
        (
            int(message_id), ids_as_text(parts_of(result.result)),
            int(ctx.payload["round_id"]),
        ),
    )


async def _describe_post(ctx: StepContext) -> str:
    return f"posting the approval question in <#{ctx.payload['channel_id']}>"


def review_confirm_change() -> ChangeType:
    """The change that posts a round's approval question; see the module."""

    async def check(ctx: CheckContext) -> Verdict:
        state = _held(ctx.payload)
        if state is None:
            return Verdict.not_due("The review this was confirmed in is no longer held.")
        refusal = await (
            review_state._appeals_review_moved_on(state) if ctx.payload.get("appeals")
            else review_state._review_moved_on(state)
        )
        if refusal is not None:
            return Verdict.refuse(refusal)
        unreachable = approval_unreachable(state)
        if unreachable is not None:
            return Verdict.refuse(unreachable)
        return Verdict.go()

    def outcome(ctx: OutcomeContext) -> str:
        return str(ctx.payload["reply"])

    steps: dict[str, Step] = {
        POST_APPROVAL: Step(
            POST_APPROVAL, StepKind.ACT, _post_approval, describe=_describe_post,
            record=_save_the_id,
        ),
        WITHDRAW_APPROVAL: review_posting.delete_message_step(
            WITHDRAW_APPROVAL, record=review_posting.clear_approval_on_the_row,
        ),
    }
    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(POST_APPROVAL),),
        steps=steps,
        check=check,
        key=lambda payload: f"{KIND}:{payload['round_id']}",
        doing=lambda payload: str(payload["doing"]),
        outcome=outcome,
        repeatable=True,
        lane=lane_of,
        conversation_open=conversation_open,
        writes=("round_submission_channels",),
    )
