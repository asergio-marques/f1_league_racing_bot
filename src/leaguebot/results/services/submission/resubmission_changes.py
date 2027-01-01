"""`results.resubmission.start`: a round's results resubmitted, started on the change queue
(#439, 6b, C51).

A league manager's press of **🔄 Resubmit Initial Results** on the penalty review's prompt asks
this change with the press's interaction, answered privately as under way. It runs on the round's
own lane (``channel:<submission channel>``), the conversation it begins. Its jobs, in order:

1. **`mark`** flags the round's submission channel `resubmitting` and records who started it (a
   restart reads both), and writes the one line the log channel keeps of the press, naming the
   penalties and pardons the press discards: once they are gone it is the only record they were
   staged. The line is queued in the save, so a log channel that refuses it holds nothing up.
   **It cannot be discarded** (#439, slice 8): dropped, the resubmission would run unrecorded, its
   pastes refused and its review left with no prompt until the bot restarts, so a Discard on it is
   refused (a change stopped at its check on it included), and only a Retry or one of the bot's
   own tries moves it.
2. **`delete_prompt`** and **`delete_approval`** take the review's prompt and any approval message
   down, so that nobody can approve the results being replaced or start a second resubmission
   (#402); a message already gone completes the job.
3. **`post_announcement`** posts the announcement with its Cancel button and saves its id with the
   job's mark (a restart takes the button down by it).
4. **`first_prompt`** reads the first session the resubmission expects and plans the
   **`post_prompt`** that asks for it. Both are due only while the round is still being
   resubmitted.
5. **`close`**, where either of those was discarded, ends the resubmission as failed
   [RES-REV-069, RES-REV-070]. It cannot be discarded, and the press's reply is read from it.

**The pastes that follow** are `results.resubmission.turn`s on the same lane
(`submission_turn_change`), each held as a draft. The last hands **`results.resubmission.swap`**
to the league lane, which replaces the round's results with the drafts, deletes them, records in the
audit, in that same save, who started the resubmission and each session's full results before and
after [RES-LOG-012, RES-LOG-015], and asks the review again, naming the announcement so that its
Cancel button comes down with the prompt's posting; with every session cancelled it asks the round's
cancelled sessions posted and the channel closed instead. **Cancel** asks the review back as
cancelled (`ask_resubmission_cancel`). The swap and Cancel's request act only on the resubmission
they were asked for, never on a later one of the round (`resubmission_failure`).

**The swap's Discard fails the resubmission** [RES-REV-069], as that of any request for a session
does, the start's or a paste's: the change's last job asks the review back as failed
(`resubmission_failure`).
Wherever the swap replaced nothing, its last job also asks the last paste's ⏳ taken off.

The round's results stand meanwhile: nothing is deleted or replaced until every session has been
entered again. **A channel that cannot be found refuses the press** before anything is discarded:
with nowhere to collect in, the review is all the round has. The press clears the review's staged
penalties, pardons and approval message in memory once the queue has accepted the request.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import aiosqlite
import discord

from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    AuditRecord,
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.framework.services.queue.change_queue import (
    ChangeQueue,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    tell_image_notices,
)
from leaguebot.core.services.seasons import season_service
from leaguebot.results.services.submission import resubmission_failure
from leaguebot.results.services.submission import result_submission_service as submissions
from leaguebot.results.services.submission.results_record import round_record_on
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.publishing.results_post_service import (
    withdraw_unentered_session_posts_on,
)
from leaguebot.results.services.review import review_open_change, review_posting
from leaguebot.results.services.review.verdict_announcement_service import describe_penalty
from leaguebot.results.services.review.review_posting import DELETE_MESSAGE, posting_steps
from leaguebot.results.services.review.review_message_parts import standing_parts
from leaguebot.results.services.review.review_state import PARDON_LABELS, ReadServerConfig
from leaguebot.results.services.submission.submission_changes import ALL_CANCELLED_KIND
from leaguebot.results.services.submission.submission_turn_change import SWAP_KIND
from leaguebot.results.services.submission.submission_steps import (
    POST_PROMPT,
    post_choice_step,
    post_prompt_step,
)
from leaguebot.results.stores import submission_store

KIND = "results.resubmission.start"
SWAP = "swap"
MARK = "mark"
DELETE_PROMPT = "delete_prompt"
DELETE_APPROVAL = "delete_approval"
POST_ANNOUNCEMENT = "post_announcement"
FIRST_PROMPT = "first_prompt"

ANNOUNCEMENT = (
    "⚠️ **Results resubmission started.** "
    "The results already submitted stand until every session has been entered again. "
    "Press **Cancel** to stop and keep them."
)

__all__ = [
    "KIND", "ask_resubmission_cancel", "ask_resubmission_start",
    "resubmission_start_change", "resubmission_swap_change",
]


@dataclass(frozen=True)
class ReviewRef:
    """What the Cancel button needs of the review it belongs to, to refuse a press that is not a
    league manager's and to name the review in the log: the penalty review's state is in memory
    and not the announcement's to hold."""

    bot: Any
    db_path: str
    round_id: int
    round_number: int
    division_name: str
    queue: ChangeQueue
    server_config: ReadServerConfig


def _lane(payload: dict[str, Any]) -> str:
    return f"channel:{int(payload['channel_id'])}"


async def _conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    row = await (
        await db.execute(
            "SELECT 1 FROM round_submission_channels WHERE round_id = ? AND channel_id = ? "
            "AND closed = 0",
            (int(payload["round_id"]), int(payload["channel_id"])),
        )
    ).fetchone()
    return row is not None


async def _check(ctx: CheckContext) -> Verdict:
    payload = ctx.payload
    if ctx.bot.get_channel(int(payload["channel_id"])) is None:
        return Verdict.refuse(
            "❌ The submission channel could not be found, so the results cannot be resubmitted."
        )
    async with get_connection(ctx.db_path) as db:
        row = await (
            await db.execute(
                "SELECT resubmitting FROM round_submission_channels "
                "WHERE round_id = ? AND channel_id = ? AND closed = 0",
                (int(payload["round_id"]), int(payload["channel_id"])),
            )
        ).fetchone()
    if row is None:
        return Verdict.refuse("⚠️ The round's submission is no longer open.")
    if row["resubmitting"]:
        return Verdict.refuse("⚠️ This round's results are already being resubmitted.")
    return Verdict.go()


def _plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
    channel_id = int(payload["channel_id"])
    steps = [PlannedStep(MARK, dict(payload))]
    # A prompt or approval question posted in several messages comes down whole (#722), the part
    # carrying the buttons last, each in one job.
    steps.extend(review_posting._deletes(
        channel_id,
        standing_parts(payload.get("prompt_message_ids") or [], payload.get("prompt_message_id")),
        "penalty review prompt", kind="owned", name=DELETE_PROMPT,
    ))
    steps.extend(review_posting._deletes(
        channel_id,
        standing_parts(payload.get("approval_message_ids") or [], payload.get("approval_message_id")),
        "approval message", kind="owned", name=DELETE_APPROVAL,
    ))
    steps.append(PlannedStep(POST_ANNOUNCEMENT, {
        "channel_id": channel_id, "text": ANNOUNCEMENT, "round_id": int(payload["round_id"]),
        "round_number": payload["round_number"], "division_name": payload["division_name"],
    }))
    steps.append(PlannedStep(FIRST_PROMPT, {
        "channel_id": channel_id, "round_id": int(payload["round_id"]),
    }))
    steps.append(PlannedStep(resubmission_failure.CLOSE))
    return tuple(steps)


#: How the resubmission is named in the log channel, as the review's other lines name the button.
_BUTTON = "the \u201cResubmit Initial Results\u201d button"


def _started_line(named: str, payload: dict[str, Any]) -> str:
    """The resubmission's log line: the button, the round by its number and division, and what
    the press discards, a line apiece in the words a verdict uses (the driver, the session and
    the sanction; the driver, the pardon's label as the review names it and the justification). A
    justification is shown as it was written, an accent or an emoji included, between quotation
    marks, since a manager reads it in Discord."""
    penalties = [
        f"    <@{penalty['driver_user_id']}> \u2014 {SessionType(penalty['session_type']).label()}: "
        f"{describe_penalty(penalty['penalty_type'], penalty['penalty_seconds'])}"
        for penalty in payload["discarded"]
    ]
    pardons = [
        f"    <@{pardon['driver_user_id']}> \u2014 {PARDON_LABELS[pardon['pardon_type']]}: "
        f"\u201c{pardon['justification']}\u201d"
        for pardon in payload["discarded_pardons"]
    ]
    return "\n".join([
        f"{named} | {_BUTTON} | Started",
        f"  round: {payload['round_number']} ({payload['division_name']})",
        f"  penalties discarded: {len(penalties)}",
        *penalties,
        f"  pardons discarded: {len(pardons)}",
        *pardons,
    ])


def resubmission_start_change(*, queue: ChangeQueue, server_config: ReadServerConfig) -> ChangeType:
    """The `results.resubmission.start` change type, for the builder to register; *queue* is
    handed to the Cancel button it posts, which asks the review back of it, and *server_config*
    reads the configuration its tier check reads.

    The payload is ``round_id``, ``division_id``, ``round_number``, ``division_name``,
    ``channel_id`` (the submission channel), ``started_by``, ``prompt_message_id`` and
    ``approval_message_id`` (each None where none stands) and what the press discards, ``discarded`` penalties and ``discarded_pardons``.

    **A Discard of ``first_prompt`` or ``post_prompt`` fails the resubmission** [RES-REV-069]:
    ``close``, the last job, asks for the review again as failed, naming who pressed
    [RES-REV-070] (`resubmission_failure.close_step`). The press's reply says that it failed, or,
    where the resubmission had ended before those jobs ran, that it had already ended.
    """

    async def mark(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        await submission_store.begin_resubmission(
            db, int(payload["round_id"]), int(payload["started_by"]), ctx.change_id
        )
        return StepResult(result={"marked": True}, lines=(_started_line(ctx.named, payload),))

    async def first_prompt(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        first = await submissions.expected_resubmitted_session_on(db, int(payload["round_id"]))
        if first is None:
            return StepResult(result={"prompted": False})
        return StepResult(
            result={"prompted": True},
            then=(PlannedStep(POST_PROMPT, {
                "channel_id": int(payload["channel_id"]), "round_id": int(payload["round_id"]),
                "session_type": first.value,
            }),),
        )

    async def describe_first_prompt(_ctx: StepContext) -> str:
        return "working out the first session to ask for"

    async def would_run_unrecorded(ctx: StepContext) -> str:
        called = await season_service.round_called(ctx.db_path, int(ctx.payload["round_id"]))
        return (
            f"{called}'s resubmission would run unrecorded: its pastes would be refused and its "
            "review left with no prompt until the bot restarts"
        )

    async def describe_mark(_ctx: StepContext) -> str:
        return "flagging the round's submission as being resubmitted"

    async def describe_announcement(_ctx: StepContext) -> str:
        return "posting the resubmission's announcement"

    async def announcement_view(ctx: StepContext) -> discord.ui.View:
        payload = ctx.step_payload
        return submissions.ResubmissionCancelView(
            ReviewRef(
                ctx.bot, ctx.db_path, int(payload["round_id"]), int(payload["round_number"]),
                str(payload["division_name"]), queue, server_config,
            )
        )

    async def record_announcement(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        """Only the restart sweep reads it, to take the button down."""
        await submission_store.record_resubmission_announcement(
            db, int(ctx.payload["round_id"]), int(result.result["message_id"])
        )

    deletion = posting_steps()[DELETE_MESSAGE]
    announcement = dataclasses.replace(
        post_choice_step(
            POST_ANNOUNCEMENT, announcement_view, describing="posting the resubmission's announcement"
        ),
        record=record_announcement,
    )

    def outcome(ctx: OutcomeContext) -> str:
        closed = next(
            (view.result or {} for view in ctx.steps if view.name == resubmission_failure.CLOSE),
            {},
        )
        which = f"round {ctx.payload['round_number']} ({ctx.payload['division_name']})"
        if closed.get("failed"):
            return (
                f"❌ The resubmission of {which} failed: its first session could not be asked "
                "for. The earlier results stand, and the penalty review is being opened again."
            )
        if closed.get("ended"):
            return f"ℹ️ The resubmission of {which} had already ended. The earlier results stand."
        return "🔄 Resubmission started. Please re-enter the session results in the submission channel."

    return ChangeType(
        kind=KIND,
        opening=(),
        plan=_plan,
        steps={
            MARK: Step(
                MARK, StepKind.SAVE, mark, describe=describe_mark,
                undiscardable=would_run_unrecorded,
            ),
            DELETE_PROMPT: dataclasses.replace(deletion, name=DELETE_PROMPT),
            DELETE_APPROVAL: dataclasses.replace(deletion, name=DELETE_APPROVAL),
            POST_ANNOUNCEMENT: announcement,
            FIRST_PROMPT: Step(
                FIRST_PROMPT, StepKind.SAVE, first_prompt, describe=describe_first_prompt,
                still_due=resubmission_failure.still_resubmitting,
            ),
            POST_PROMPT: dataclasses.replace(
                post_prompt_step(), still_due=resubmission_failure.still_resubmitting
            ),
            resubmission_failure.CLOSE: resubmission_failure.close_step(
                (FIRST_PROMPT, POST_PROMPT), starting=True
            ),
        },
        check=_check,
        key=lambda payload: f"{KIND}:{payload['round_id']}",
        doing=lambda payload: f"Resubmitting round {payload['round_number']}'s results",
        outcome=outcome,
        lane=_lane,
        conversation_open=_conversation_open,
        writes=("round_submission_channels", "resubmission_drafts"),
    )


def resubmission_swap_change(*, now: Callable[[], datetime]) -> ChangeType:
    """The `results.resubmission.swap` change type, for the builder to register, on the league
    lane: the last resubmitted paste, handed over by the round's lane.

    The payload is ``round_id``, ``channel_id``, ``division_id``, ``season_id``, ``round_number``,
    ``division_name``, ``cancel_message_id`` (the announcement, None where unrecorded),
    ``resubmission_change`` (the resubmission it belongs to, `resubmission_failure`),
    ``all_cancelled`` and the last paste's ``mark``. Its first job, ``swap``, is one save: the
    round's results replaced by the drafts (`replace_round_results_on`, which clears the
    resubmission's flag), the drafts deleted, and the next request asked in the same save. *now* is
    the queue's clock, which dates the sessions it saves (`ChangeQueue.now`). With a
    session held the review is asked again, publishing the new results as "Provisional Results",
    as any first submission is; with every session cancelled the cancelled sessions are asked
    posted and the channel closed (`results.submission.all_cancelled`), told that it follows a
    resubmission, so that the round's standings are withdrawn with it, and the tables of the
    earlier sessions the resubmission does not enter are taken down, their records deleted in the
    same save (`withdraw_unentered_session_posts_on`).

    It draws nothing itself. Its `tell_origin` is what has the queue lend it the points button's
    reply, which it passes on to the review it asks (`ChangeQueue._ask_on`).

    **A Discard of ``swap`` fails the resubmission** [RES-REV-069]: ``close``, the second job,
    asks for the review again as failed (`resubmission_failure.close_step`). Wherever ``swap``
    replaced nothing, discarded or dropped as its resubmission had ended, ``close`` also asks the
    last paste's ⏳ taken off, on the round's lane (`resubmission_failure.clear_mark_change`). The
    mark is not handed to the review's request, which a Cancel ahead of it would drop, mark and
    all.

    **Its check always goes**, and ``swap``'s `still_due` judges whether its own resubmission
    stands, finding the row by the round and not the channel, since a finished resubmission
    outlives a replaced channel. A check that raised would stop the change before it starts, and a
    Discard then drops the change whole, ``close`` included [COR-QUE-062], leaving the round being
    resubmitted with no prompt; `ChangeType.on_discarded` serves members' changes only. Pinned by
    `test_a_swap_that_cannot_read_its_round_brings_the_review_back_once_discarded`.
    """

    ending = resubmission_failure.close_step((SWAP,))

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        result: StepResult = await ending.run(db, ctx)
        mark = ctx.payload.get("mark")
        replaced = any(
            view.name == SWAP and "swapped" in (view.result or {}) for view in ctx.steps
        )
        if mark is None or replaced:
            return result
        number = ctx.payload["round_number"]
        clear = FollowOn(
            resubmission_failure.CLEAR_MARK_KIND,
            {"round_id": int(ctx.payload["round_id"]), "round_number": number, **mark},
            f"taking the ⏳ off the last paste of round {number}'s resubmission",
        )
        return dataclasses.replace(result, follow_ons=(*result.follow_ons, clear))

    async def check(_ctx: CheckContext) -> Verdict:
        return Verdict.go()

    async def still_due(ctx: StepContext) -> bool:
        async with get_connection(ctx.db_path) as db:
            row = await (
                await db.execute(
                    "SELECT resubmitting, resubmission_change FROM round_submission_channels "
                    "WHERE round_id = ?",
                    (int(ctx.payload["round_id"]),),
                )
            ).fetchone()
        return row is not None and resubmission_failure.in_hand(
            ctx.payload, row["resubmitting"], row["resubmission_change"]
        )

    async def swap(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        held = await submissions.resubmission_drafts_on(db, round_id)
        number = payload["round_number"]
        # The round's sessions, read before the replacement below deletes them: once this save is
        # made nothing else holds them.
        sessions_before = await round_record_on(db, round_id)
        channel = await (
            await db.execute(
                "SELECT resubmit_started_by FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        started_by = None if channel is None else channel["resubmit_started_by"]
        await submissions.replace_round_results_on(
            db, round_id, int(payload["division_id"]), int(payload["season_id"]), held,
            now=now(),
        )
        # The audit's entry, in this save [RES-LOG-012, RES-LOG-015].
        round_of = {"round_id": round_id, "round_number": number}
        audit = AuditRecord(
            "ROUND_RESUBMITTED",
            {**round_of, "sessions": sessions_before},
            {
                **round_of,
                "sessions": await round_record_on(db, round_id),
                "started_by": started_by,
            },
            int(payload["division_id"]),
        )
        if payload["all_cancelled"]:
            unplaced = await withdraw_unentered_session_posts_on(db, round_id)
            order = [session.session_type for session in held]
            entered = await (
                await db.execute(
                    "SELECT id, session_type FROM session_results WHERE round_id = ?", (round_id,)
                )
            ).fetchall()
            sessions = sorted(
                ({"session_id": int(each["id"]), "session_type": each["session_type"]}
                 for each in entered),
                key=lambda each: [value.value for value in order].index(each["session_type"]),
            )
            follow_on = FollowOn(
                ALL_CANCELLED_KIND,
                {
                    "round_id": round_id, "channel_id": int(payload["channel_id"]),
                    "round_number": number, "sessions": sessions,
                    "resubmission": True, "old_tables": unplaced,
                },
                f"posting round {number}'s cancelled sessions",
            )
        else:
            asked: dict[str, Any] = {
                "round_id": round_id,
                "round_number": number,
                "division_name": payload["division_name"],
                "label": "Provisional Results",
                "publish": True,
                "cancel_message_id": payload.get("cancel_message_id"),
            }
            if payload.get("mark") is not None:
                asked["mark"] = payload["mark"]
            follow_on = FollowOn(
                review_open_change.KIND, asked, f"the penalty review of round {number}"
            )
        return StepResult(result={"swapped": True}, audits=(audit,), follow_ons=(follow_on,))

    async def describe_swap(_ctx: StepContext) -> str:
        return "replacing the round's results with the resubmission"

    return ChangeType(
        kind=SWAP_KIND,
        opening=(PlannedStep(SWAP), PlannedStep(resubmission_failure.CLOSE)),
        steps={
            SWAP: Step(SWAP, StepKind.SAVE, swap, still_due=still_due, describe=describe_swap),
            resubmission_failure.CLOSE: dataclasses.replace(ending, run=close),
        },
        check=check,
        key=lambda payload: f"{SWAP_KIND}:{payload['round_id']}",
        doing=lambda payload: f"Replacing round {payload['round_number']}'s results",
        outcome=lambda _ctx: "",
        turn_channel=lambda payload: int(payload["channel_id"]),
        tell_origin=tell_image_notices,
        writes=(
            "session_results", "session_results_posts", "qualifying_session_results",
            "race_session_results",
            "round_submission_channels", "resubmission_drafts",
        ),
    )


async def ask_resubmission_start(
    interaction: discord.Interaction, state: Any, *, queue: ChangeQueue, what: str
) -> None:
    """Ask the queue to start the resubmission of *state*'s round, as the member who pressed.

    Once the queue has accepted it the review's staged penalties and pardons and its approval
    message are forgotten, as the change discards them; a request the queue refuses at once
    leaves the review as it was.
    """
    payload = {
        "round_id": state.round_id,
        "division_id": state.division_id,
        "round_number": state.round_number,
        "division_name": state.division_name,
        "channel_id": state.submission_channel_id,
        "started_by": interaction.user.id,
        "prompt_message_id": state.prompt_message_id,
        "prompt_message_ids": list(state.prompt_message_ids),
        "approval_message_id": state.approval_message_id,
        "approval_message_ids": list(state.approval_message_ids),
        "discarded": [
            {
                "driver_user_id": penalty.driver_user_id,
                "session_type": penalty.session_type.value,
                "penalty_type": penalty.penalty_type,
                "penalty_seconds": penalty.penalty_seconds,
            }
            for penalty in state.staged
        ],
        # The justification is logged as it was staged: the log channel is the one place it
        # may appear.
        "discarded_pardons": [
            {
                "driver_user_id": pardon.driver_user_id,
                "pardon_type": pardon.pardon_type,
                "justification": pardon.justification,
            }
            for pardon in state.staged_pardons
        ],
    }
    asked = await queue.ask(
        KIND, payload, interaction=interaction,
        what=f"resubmitting round {state.round_number}'s results", refusal_what=what,
    )
    if asked is None:
        return
    state.staged.clear()
    state.staged_pardons.clear()
    state.approval_message_id = None
    state.approval_message_ids = []


async def ask_resubmission_cancel(
    interaction: discord.Interaction, ref: ReviewRef, *, what: str
) -> bool:
    """Ask the queue for round *ref*'s penalty review back, the resubmission cancelled, as the
    member who pressed **Cancel**; whether it was asked.

    The round's results were never touched and are already posted, so nothing is published; the
    review's jobs clear the resubmission's flag, take the Cancel button off the announcement
    (named here by the id the start saved) and put the prompt back (`review_open_change`).
    """
    async with get_connection(ref.db_path) as db:
        row = await (
            await db.execute(
                "SELECT resubmit_prompt_message_id, resubmission_change "
                "FROM round_submission_channels WHERE round_id = ?",
                (ref.round_id,),
            )
        ).fetchone()
    announcement = None if row is None else row["resubmit_prompt_message_id"]
    if announcement is None and interaction.message is not None:
        announcement = interaction.message.id
    asked = await ref.queue.ask(
        review_open_change.KIND,
        {
            "round_id": ref.round_id,
            "round_number": ref.round_number,
            "division_name": ref.division_name,
            "publish": False,
            "returning": "cancelled",
            "cancel_message_id": announcement,
            "while_resubmitting": True,
            "resubmission_change": None if row is None else row["resubmission_change"],
        },
        interaction=interaction,
        what=f"cancelling round {ref.round_number}'s resubmission",
        refusal_what=what,
    )
    return asked is not None
