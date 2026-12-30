"""How a resubmission that fails brings the penalty review back (#792), and which resubmission a
request left on the queue belongs to.

**A resubmission fails** where a league admin discards the job that replaces the round's results,
or one that asks for a session [RES-REV-069]. The change that carried the job ends with
`close_step`, which asks for the review again as failed (`failed_return`,
`review_open_change`), in its own save. A request for a session is itself due only while the round
is still being resubmitted (`still_resubmitting`).

A request can wait behind a stopped job while its resubmission ends and another starts on the same
round. The round's submission row names the change that started the resubmission in hand
(``resubmission_change``); the swap, the Cancel button's request for the review and the request
for it after a failure carry that id, and each is due only while the round is being resubmitted
under it (`in_hand`). A request that names none, one the bot makes at a restart or a replaced
channel, or one saved before the update, is judged by the round's flag alone. A request for the
review left behind that way posts nothing, so neither a restart's recovery (`round_in_hand`) nor a
replaced channel's `ask_review` counts it (`review_openings_on`).

**The last paste's ⏳** is taken off by the review its replacement asks. Where the replacement does
nothing, discarded or its resubmission ended, `clear_mark_change` takes it off instead, on the
round's lane.
"""
from __future__ import annotations

from typing import Any

import aiosqlite

from leaguebot.core.services.seasons import season_service
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import FollowOn, PlannedStep, StepKind, StepResult, Verdict
from leaguebot.framework.services.queue import typed_turns
from leaguebot.framework.services.queue.queue_records import unfinished_on
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.results.services.submission.submission_steps import REVIEW_OPEN_KIND

__all__ = [
    "CLEAR_MARK_KIND", "CLOSE", "clear_mark_change", "close_step", "failed_return", "in_hand",
    "review_openings_on", "still_resubmitting",
]

#: The last job of a change of a resubmission that can fail.
CLOSE = "close"

CLEAR_MARK_KIND = "results.resubmission.clear_mark"


def in_hand(payload: dict[str, Any], resubmitting: int | None, change: int | None) -> bool:
    """Whether the resubmission *payload* belongs to is the one in hand, *resubmitting* and
    *change* being the round's row's flag and ``resubmission_change``."""
    asked = payload.get("resubmission_change")
    return bool(resubmitting) and (asked is None or asked == change)


async def review_openings_on(db: aiosqlite.Connection, round_id: int) -> list[dict[str, Any]]:
    """The payloads of the requests for round *round_id*'s review (`results.review.open`) that are
    in hand and will be carried out.

    One not yet started that would end a resubmission no longer in hand is left out: its check
    drops it and it posts nothing, so a replaced channel or a restart that counted it would leave
    the round with no working prompt. One that has started has passed its check, and is counted
    whatever the round's flag says by now, as it clears the flag itself."""
    row = await (
        await db.execute(
            "SELECT resubmitting, resubmission_change FROM round_submission_channels "
            "WHERE round_id = ?",
            (round_id,),
        )
    ).fetchone()
    flag, change = (None, None) if row is None else (
        row["resubmitting"], row["resubmission_change"]
    )
    started = await unfinished_on(db, (REVIEW_OPEN_KIND,), started=True)
    waiting = [
        payload for payload in await unfinished_on(db, (REVIEW_OPEN_KIND,), started=False)
        if not payload.get("while_resubmitting") or in_hand(payload, flag, change)
    ]
    return [payload for payload in (*started, *waiting) if payload.get("round_id") == round_id]


async def still_resubmitting(ctx: StepContext) -> bool:
    """The `still_due` of a job of a resubmission that asks something of the league manager, a
    session or a points configuration, read by the job's ``channel_id``: it is due only while
    the round is still being resubmitted.

    One that Cancel or a restart ended while the job waited would otherwise ask for a session
    nobody can enter, or stand with live buttons after the opening that closes a resubmission's
    pickers had read its rows.

    A picker's post already under way when that opening reads the rows is not caught: it lands
    after the read, and its record is dropped as this is asked again at the save, so the picker
    stands untracked with live buttons. A press on it is refused by the choice's check, which
    refuses a resubmission's picker that is not recorded, so it cannot enter its paste into a
    later resubmission (`submission_turn_change._picker_recorded`). Pinned, for the waiting
    post, by `test_a_resubmission_s_picker_is_not_posted_once_cancel_has_ended_the_resubmission`
    and `test_a_request_for_a_session_is_not_posted_once_cancel_has_ended_the_resubmission`."""
    async with get_connection(ctx.db_path) as db:
        row = await (
            await db.execute(
                "SELECT resubmitting FROM round_submission_channels WHERE channel_id = ?",
                (int(ctx.step_payload["channel_id"]),),
            )
        ).fetchone()
    return row is not None and bool(row["resubmitting"])


async def failed_return(
    db: aiosqlite.Connection, round_id: int, resubmission_change: int | None,
    *, pressed_by: str | None = None,
) -> FollowOn:
    """The request for round *round_id*'s penalty review back, its resubmission
    (*resubmission_change*) failed: nothing is published, the announcement's Cancel button comes
    down, and the request is due only while that resubmission is still in hand. *pressed_by* is
    who pressed Resubmit, as the log names them, given where the failure is that press's own
    [RES-REV-070]."""
    facts = await season_service.round_facts_on(db, round_id)
    row = await (
        await db.execute(
            "SELECT resubmit_prompt_message_id FROM round_submission_channels WHERE round_id = ?",
            (round_id,),
        )
    ).fetchone()
    if facts is None or row is None:
        raise LookupError(f"round {round_id} has no resubmission to end")
    press = {} if pressed_by is None else {
        "started_by_named": pressed_by,
        "round_label": f"round {facts.round_number} ({facts.division_name})",
    }
    return FollowOn(
        REVIEW_OPEN_KIND,
        {
            "round_id": round_id,
            "round_number": facts.round_number,
            "division_name": facts.division_name,
            "publish": False,
            "returning": "failed",
            "cancel_message_id": row["resubmit_prompt_message_id"],
            "while_resubmitting": True,
            "resubmission_change": resubmission_change,
            **press,
        },
        f"the penalty review of round {facts.round_number}, its resubmission having failed",
    )


def close_step(ending_jobs: tuple[str, ...], *, starting: bool = False) -> Step:
    """The `close` job of a change of a resubmission, its last, so that it runs whatever a league
    admin discarded before it. *ending_jobs* are the jobs of the change whose Discard ends the
    resubmission. *starting* is set for the start's: its resubmission is the change itself, and a
    failure of it is the press's own, naming who pressed.

    The round and the resubmission are read from the change's payload and, where it names neither,
    as a paste's turn does not, from the first of those jobs'. A turn that planned none of them
    names neither, so the refusal of a Discard on its `close` finds the round by the channel.

    Where one of them was discarded and the resubmission is still in hand, it asks for the review
    back as failed, and its result says ``failed``; where the resubmission is no longer in hand,
    its result says ``ended``; else it does nothing, as where the change carried none of them.

    **It cannot be discarded** [RES-REV-022]: dropped, the round would be left being resubmitted
    with no prompt until the bot restarts."""

    def asked_for(ctx: StepContext) -> dict[str, Any]:
        named = next((view.payload for view in ctx.steps if view.name in ending_jobs), {})
        return {**named, **ctx.payload}

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        watched = [view for view in ctx.steps if view.name in ending_jobs]
        if not watched:
            return StepResult()
        payload = asked_for(ctx)
        round_id = int(payload["round_id"])
        row = await (
            await db.execute(
                "SELECT resubmitting, resubmission_change FROM round_submission_channels "
                "WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        if starting:
            payload = {**payload, "resubmission_change": ctx.change_id}
        if row is None or not in_hand(payload, row["resubmitting"], row["resubmission_change"]):
            return StepResult(result={"ended": True})
        if not any("discarded" in (view.result or {}) for view in watched):
            return StepResult()
        return StepResult(
            result={"failed": True},
            follow_ons=(await failed_return(
                db, round_id, row["resubmission_change"],
                pressed_by=ctx.named if starting else None,
            ),),
        )

    async def describe(_ctx: StepContext) -> str:
        return "checking whether the resubmission has failed"

    async def would_be_left(ctx: StepContext) -> str:
        payload = asked_for(ctx)
        round_id = payload.get("round_id")
        if round_id is None:
            async with get_connection(ctx.db_path) as db:
                row = await (
                    await db.execute(
                        "SELECT round_id FROM round_submission_channels WHERE channel_id = ?",
                        (int(payload["channel_id"]),),
                    )
                ).fetchone()
            round_id = None if row is None else row["round_id"]
        called = (
            "the round" if round_id is None
            else await season_service.round_called(ctx.db_path, int(round_id))
        )
        return f"{called} could be left with no penalty review prompt until the bot restarts"

    return Step(CLOSE, StepKind.SAVE, close, describe=describe, undiscardable=would_be_left)


async def _channel_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    row = await (
        await db.execute(
            "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND channel_id = ? "
            "AND closed = 0",
            (int(payload["round_id"]), int(payload["channel_id"])),
        )
    ).fetchone()
    return row is not None


def clear_mark_change() -> ChangeType:
    """The `results.resubmission.clear_mark` change type, for the builder to register: the ⏳
    taken off the last paste of a resubmission whose replacement replaced nothing, and so asked no
    review to take it off. The payload is ``round_id``, ``round_number``, ``channel_id`` and
    ``message_id``.

    It runs on the round's lane, so that a mark Discord refuses to take off stops that lane and
    never the league's, and it is dropped where the round's channel is closed or gone. It is not
    among `review_recovery.SUBMISSION_KINDS`: a mark that will not come off must not keep a
    restart from putting the review back."""

    async def check(_ctx: CheckContext) -> Verdict:
        return Verdict.go()

    def outcome(_ctx: OutcomeContext) -> str:
        return ""

    return ChangeType(
        kind=CLEAR_MARK_KIND,
        opening=(PlannedStep(typed_turns.CLEAR_MARK),),
        steps={typed_turns.CLEAR_MARK: typed_turns.clear_mark_step()},
        check=check,
        key=lambda payload: f"{CLEAR_MARK_KIND}:{payload['message_id']}",
        doing=lambda payload: (
            f"Taking the ⏳ off the last paste of round {payload['round_number']}'s resubmission"
        ),
        outcome=outcome,
        lane=lambda payload: f"channel:{int(payload['channel_id'])}",
        conversation_open=_channel_open,
        writes=(),
    )
