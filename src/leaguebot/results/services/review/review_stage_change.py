"""Staging a round's penalty review, carried out on the round's lane (#439, slice 6b, C54).

A round's penalty review runs in its submission channel, a conversation with a lane of its own
(`channel:<id>`). What a league manager stages there (a penalty, a pardon, an appeal correction)
is a change, `results.review.stage`, asked with the form or press that staged it. The manager is
told it is under way at once; when its turn comes the item is applied to the review held in memory
(decision 21: the staging stays in memory, and a restart still loses what was staged), the approval
message standing is withdrawn by a job of its own, and the prompt is redrawn by another. A redraw
Discord refuses stops the round's lane alone, with the item already staged, and Retry draws it
again without staging it twice.

**What the lane applies the item to.** The review's state is held by its views and forms, and a
change on the queue carries plain data only, so the form or press that asks hands the review it
stands for to `hold_review` first (`review_state`), keyed by round and stage. The change reads the
review it finds there when it runs. A restart finds none, as it finds no staged item: the change is
then no longer due, which keeps defect 1 of #439 fixed (a prompt put back after a restart is a new
one, and an old press staged nothing against it).

**The check** is the review's own: while the round is at the stage the review is of, and its prompt
is the one the channel records (`_review_moved_on`, `_appeals_review_moved_on`). It is asked again
as the change comes up to run, so a staging that waited behind a stop and found the prompt replaced
is dropped, and a stop is not left behind it. A removal is measured there too [RES-REV-047]: taking
off a time penalty is refused where the driver would be left with more time taken back than
penalties in that session, on the list the stage works on alone. A correction an amendment keeps for
its appeals stage cannot be removed in its report stage, and is measured when the appeals stage is
approved. A negative sanction is measured again, against the list as it then stands, in the form's
words [RES-REV-045]: the penalty the form measured it against may have been removed by a press ahead
of it on the lane.

**What is staged** (C54, C55) is a penalty, a pardon or a correction added; an entry removed (a
penalty, a pardon or a correction, named by the entry itself and not its place, which a removal
before it may have moved); the stage's staged list cleared; or none of these, for Make Changes, which
only brings the review back to staging. Whichever it is, the approval message standing, either
stage's (#783), is withdrawn and the prompt redrawn after it. The approval message is the state's, or the submission row's where
the state holds none (C56, `round_submission_channels.approval_message_id`, which the confirmation
saves with its post): the withdrawal's record clears the row. An amendment's review keeps its
approval message in memory alone, as its channel is not the submission's.

The payload is ``round_id``, ``division_id``, ``channel_id`` (the lane), ``amendment`` (whether the review is an amendment's,
held in its amend channel), ``appeals`` (whether the
item is staged for the appeals stage), ``prompt_message_id`` (the prompt it was staged against),
``item`` (what was staged, as plain data), ``reply`` (what the manager is told once it is staged),
and ``log`` (the line its staging leaves in the log channel: ``what`` and ``detail``).

**The appeals clear is a staging like any other** (#783). "🗑️ Clear and proceed with no
corrections" empties the appeals list as a job of the round's lane, and the approval question
follows it as a change of its own (`review_confirm_change`), asked just after it and carried
out after it on the round's lane, as the penalty review's is: the two are not saved together.
Another approval of the round in hand refuses the clear, as it refuses any staging.
"""
from __future__ import annotations

from typing import Any

import aiosqlite

from leaguebot.framework.models.change import (
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.results.services.review.penalty_service import (
    StagedPenalty,
    seconds_carried_on,
    staged_seconds,
    to_remove_first,
    validate_penalty_input,
)
from leaguebot.results.services.review import review_state, appeals_review_views, penalty_review_views
from leaguebot.results.services.review.review_state import PenaltyReviewState, StagedPardon, held_review
from leaguebot.results.services.review import review_posting
from leaguebot.results.services.review.review_message_parts import (
    ids_as_text,
    ids_from_text,
    standing_parts,
)
from leaguebot.results.stores import submission_store

__all__ = ["KIND", "review_stage_change"]

KIND = "results.review.stage"

STAGE = "stage"
WITHDRAW_APPROVAL = review_posting.WITHDRAW_APPROVAL
REDRAW = "redraw"
DELETE_SUPERSEDED = "delete_superseded"

#: What an item staged is, as the payload names it.
PENALTY = "penalty"
PARDON = "pardon"
REMOVE = "remove"
CLEAR = "clear"
MAKE_CHANGES = "make_changes"

#: The lists a removal names, and where the review holds each.
STAGED = "staged"
PARDONS = "pardons"
APPEALS = "appeals"

NO_LONGER_THERE = "\u26a0\ufe0f That entry no longer exists (the list may have changed)."


def lane_of(payload: dict[str, Any]) -> str:
    """The round's lane: the submission channel's."""
    return f"channel:{int(payload['channel_id'])}"


def _review(payload: dict[str, Any]) -> PenaltyReviewState | None:
    return held_review(int(payload["round_id"]), appeals=bool(payload.get("appeals")))


def _list_of(state: PenaltyReviewState, name: str) -> list[Any]:
    """The staged list a removal names."""
    if name == STAGED:
        return state.staged
    if name == APPEALS:
        return state.staged_appeals
    if name == PARDONS:
        return state.staged_pardons
    raise ValueError(f"unknown list: {name!r}")


def _place_of(state: PenaltyReviewState, item: dict[str, Any]) -> int | None:
    """Where the entry a removal names stands in its list now, or None where it no longer does."""
    for place, entry in enumerate(_list_of(state, item["list"])):
        if entry.to_payload() == item["entry"]:
            return place
    return None


def _apply(state: PenaltyReviewState, payload: dict[str, Any]) -> None:
    """Put the item on the review's staged lists, or take it off them."""
    item = payload["item"]
    if item["op"] == PENALTY:
        penalty = StagedPenalty.from_payload(item["penalty"])
        (state.staged_appeals if payload.get("appeals") else state.staged).append(penalty)
    elif item["op"] == PARDON:
        state.staged_pardons.append(StagedPardon.from_payload(item["pardon"]))
    elif item["op"] == REMOVE:
        place = _place_of(state, item)
        if place is not None:
            _list_of(state, item["list"]).pop(place)
    elif item["op"] == CLEAR:
        (state.staged_appeals if payload.get("appeals") else state.staged).clear()
    elif item["op"] != MAKE_CHANGES:
        raise ValueError(f"unknown item staged: {item['op']!r}")


async def _removal_refusal(state: PenaltyReviewState, name: str, place: int) -> str | None:
    """Why the entry at *place* of the list *name* cannot be removed, or None where it can
    [RES-REV-047]. Only a time penalty can be what a negative sanction takes back: removing a
    pardon, a disqualification, no further action or a negative sanction is never refused."""
    if name == PARDONS:
        return None
    # A copy: the press's check runs beside the queue's worker, which may change the live list
    # during either read below. The check at the change's turn measures the list again.
    staged: list[StagedPenalty] = list(_list_of(state, name))
    removed = staged[place]
    seconds = removed.penalty_seconds
    if removed.penalty_type != "TIME" or seconds is None or seconds < 0:
        return None
    driver, session_type = removed.driver_user_id, removed.session_type
    async with get_connection(state.db_path) as db:
        carried = await seconds_carried_on(db, state.round_id, session_type, driver)
    first = to_remove_first(carried - seconds, staged, driver, session_type)
    if not first:
        return None
    named = (await review_state._named_drivers(state, [driver]))[driver]
    session = review_state.session_label(session_type, is_sprint=state.is_sprint)
    return (
        f"\u274c Removing this **{review_state._pen_label(removed)}** would leave {named} with "
        f"more time taken back than penalties in the **{session}**. "
        f"Remove {review_state._entries_named(staged, first)} first."
    )


async def _sanction_refusal(
    state: PenaltyReviewState, penalty: StagedPenalty, *, appeals: bool
) -> str | None:
    """Why a negative sanction can no longer be staged, in the form's own words, or None where it
    can [RES-REV-045]; None for anything but a negative time penalty."""
    seconds = penalty.penalty_seconds
    if penalty.penalty_type != "TIME" or seconds is None or seconds >= 0:
        return None
    driver, session_type = penalty.driver_user_id, penalty.session_type
    async with get_connection(state.db_path) as db:
        carried = await seconds_carried_on(db, state.round_id, session_type, driver)
    staged = state.staged_appeals if appeals else state.staged
    result = validate_penalty_input(
        driver, session_type, str(seconds),
        current_time_penalty_s=carried + staged_seconds(staged, driver, session_type),
    )
    return f"\u274c {result}" if isinstance(result, str) else None


async def approval_on_the_row(db_path: str, round_id: int) -> int | None:
    """The approval message the submission's row names, or None."""
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT approval_message_id FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
    return None if row is None or row["approval_message_id"] is None else int(
        row["approval_message_id"]
    )


async def approval_parts_on_the_row(db_path: str, round_id: int) -> list[int]:
    """Every part of the approval question the submission's row names, in the order posted, the
    one carrying the buttons last: none where it names none."""
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT approval_message_id, approval_message_ids FROM round_submission_channels "
                "WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
    if row is None or row["approval_message_id"] is None:
        return []
    return standing_parts(ids_from_text(row["approval_message_ids"]), int(row["approval_message_id"]))


async def _stage(ctx: StepContext) -> StepResult:
    """Apply the item to the review, and plan the withdrawal of the approval message standing and
    the prompt's redraw, in that order. The one line the staging leaves is written here, where it
    has happened."""
    state = _review(ctx.payload)
    if state is None:
        return StepResult(result={"dropped": True})
    _apply(state, ctx.payload)
    then: list[PlannedStep] = []
    # Either stage's question is withdrawn (#783). An amendment's is the state's alone: the row is
    # the submission's. A question posted in several messages is withdrawn whole by one job, the
    # part with the buttons last.
    approval = standing_parts(state.approval_message_ids, state.approval_message_id)
    state.approval_message_id, state.approval_message_ids = None, []
    if not approval and not ctx.payload.get("amendment"):
        approval = await approval_parts_on_the_row(ctx.db_path, state.round_id)
    then.extend(review_posting._deletes(
        state.submission_channel_id, approval, "approval message", kind="owned",
        name=WITHDRAW_APPROVAL, round_id=state.round_id,
    ))
    then.append(PlannedStep(REDRAW, {}))
    log = ctx.payload["log"]
    line = f"{ctx.named} | {log['what']} | Success" + "".join(
        f"\n  {detail}" for detail in log["detail"]
    )
    return StepResult(result={"staged": True}, then=tuple(then), lines=(line,))


async def _redraw(ctx: StepContext) -> StepResult:
    """Edit the review's prompt to show what is staged, as the review's own refresh does (it
    raises, to stop the round's lane at this job, where Discord refuses the edit). Where the text
    now needs more messages only the extra ones are posted; where it needs fewer, those no longer
    needed are deleted by a step of its own after this one, whose record names the messages the
    prompt stands in."""
    state = _review(ctx.payload)
    if state is None:
        return StepResult(result={"gone": True})
    appeals = bool(ctx.payload.get("appeals"))

    def standing() -> list[int]:
        return standing_parts(
            *(
                (state.appeals_prompt_message_ids, state.appeals_prompt_message_id) if appeals
                else (state.prompt_message_ids, state.prompt_message_id)
            )
        )

    kept = ctx.kept or {}
    # What a redraw refused part-way could not take down of the extra messages it posted. The
    # prompt's own messages are never among them.
    await standing_posts.remove_kept(ctx.bot, ctx.kept)
    # A try whose redraw returned but whose record failed has left the prompt standing in the
    # messages the state now names, and those it superseded still to delete.
    carried = [int(part) for part in kept.get("superseded") or []] if kept.get("drawn") else []

    before = standing()
    if appeals:
        await appeals_review_views._refresh_appeals_prompt(state)
    else:
        await penalty_review_views._refresh_prompt(state)
    parts = standing()
    superseded = list(dict.fromkeys(
        part for part in [*carried, *before] if part not in parts
    ))
    return StepResult(
        result={
            "drawn": True, "appeals": appeals, "persist": not state.is_amendment,
            "message_ids": list(parts), "superseded": superseded,
        },
        then=review_posting._deletes(
            state.submission_channel_id, superseded, "superseded part of the prompt",
            kind="owned", name=DELETE_SUPERSEDED, round_id=state.round_id,
        ),
    )


async def _record_redraw(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """The record of a redraw: the submission row names the parts the prompt now stands in, the
    last carrying the buttons. An amendment keeps its prompt in memory alone, and a redraw that
    found no prompt names none.

    The row's approval question is cleared here too, where the staging has withdrawn it: the
    withdrawal's own record clears it when the job ends, and this clears it where a league admin
    discarded that job, the parts left standing to be deleted by hand, so that the row never names
    a question the review no longer holds (#637)."""
    drawn = result.result or {}
    if drawn.get("persist"):
        await submission_store.forget_approval_question(db, int(ctx.payload["round_id"]))
    parts = [int(part) for part in drawn.get("message_ids") or []]
    if not parts or not drawn.get("persist"):
        return
    round_id = int(ctx.payload["round_id"])
    if drawn.get("appeals"):
        await submission_store.record_appeals_prompt(db, round_id, parts[-1], ids_as_text(parts))
    else:
        await submission_store.record_review_prompt(
            db, round_id, parts[-1], ids_as_text(parts), results_posted=False
        )


async def _describe_stage(ctx: StepContext) -> str:
    return "staging the item in the penalty review"


async def _describe_redraw(ctx: StepContext) -> str:
    return f"redrawing the penalty review prompt in <#{ctx.payload['channel_id']}>"


async def conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    """Whether the conversation the review is held in has not ended since: the round's submission
    row, or the amendment's where the review is an amendment's, names this channel and is not
    closed. A round with no row records nothing that ended it (a test's database has none)."""
    if payload.get("amendment"):
        query = "SELECT channel_id, closed_at IS NOT NULL AS closed FROM round_amend_channels"
    else:
        query = "SELECT channel_id, closed FROM round_submission_channels"
    row = await (
        await db.execute(f"{query} WHERE round_id = ?", (int(payload["round_id"]),))
    ).fetchone()
    return row is None or (
        int(row["channel_id"]) == int(payload["channel_id"]) and not row["closed"]
    )


def review_stage_change() -> ChangeType:
    """The change that stages an item in a round's penalty review; see the module."""

    async def check(ctx: CheckContext) -> Verdict:
        state = _review(ctx.payload)
        if state is None:
            return Verdict.not_due("The review this was staged in is no longer held.")
        refusal = await (
            review_state._appeals_review_moved_on(state)
            if ctx.payload.get("appeals")
            else review_state._review_moved_on(state)
        )
        if refusal is not None:
            return Verdict.refuse(refusal)
        item = ctx.payload["item"]
        if item["op"] == PENALTY:
            refusal = await _sanction_refusal(
                state, StagedPenalty.from_payload(item["penalty"]),
                appeals=bool(ctx.payload.get("appeals")),
            )
            if refusal is not None:
                return Verdict.refuse(refusal)
        elif item["op"] == REMOVE:
            place = _place_of(state, item)
            if place is None:
                return Verdict.refuse(NO_LONGER_THERE)
            refusal = await _removal_refusal(state, item["list"], place)
            if refusal is not None:
                return Verdict.refuse(refusal)
        return Verdict.go()

    def outcome(ctx: OutcomeContext) -> str:
        return str(ctx.payload["reply"])

    steps: dict[str, Step] = {
        STAGE: Step(STAGE, StepKind.ACT, _stage, describe=_describe_stage),
        WITHDRAW_APPROVAL: review_posting.delete_message_step(
            WITHDRAW_APPROVAL, record=review_posting.clear_approval_on_the_row,
        ),
        DELETE_SUPERSEDED: review_posting.delete_message_step(DELETE_SUPERSEDED),
        REDRAW: Step(
            REDRAW, StepKind.EDIT, _redraw, describe=_describe_redraw, record=_record_redraw,
        ),
    }
    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(STAGE),),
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

