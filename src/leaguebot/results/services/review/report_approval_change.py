"""Approving a round's reports, carried out on the change queue (#439, slice 2).

`results.reports.approve` is stage one of a round's penalty review: the manager's staged penalties
and pardons are applied, the round's tables are posted again under "Post-Race Penalty Results",
each penalty is announced, and the round moves on to its appeals. It used to run inside the button
that asked for it, committing five to fifteen times, posting between the commits and keeping what
it was doing in memory; a stop part-way left penalties applied and never announced, attendance
never recorded, or penalties marked applied that never were. It is now a list of jobs the queue
saves and resumes:

1. **`names`**, which resolves the drivers' display names from Discord, so that the save after it
   awaits nothing but its connection.
2. **`apply`**, **one save for everything the approval writes**: the penalties and their records,
   the points (a session that cannot be scored **raises**, where it used to be logged to the host
   and the round published with its old points), the round's attendance through the hook (so a
   fault in it fails the whole approval), the standings snapshots of this round and every later
   one, the round's status and the audit's entry [RES-LOG-012]. A failure rolls the lot back:
   nothing is changed and the review is still open. It plans every job after it.
3. **The verdicts** (`review_verdicts`): the heading, then one `announce_verdict` for each penalty.
4. **The attendance sheet and the sanctions** (`review_verdicts`), read **at the latest round the
   cascade reached**, not the round approved: each round's stored total is the driver's total as
   at that round, so approving round 3 while round 4 is already final leaves the division's
   current standing on round 4, and it is the current standing a sheet must show and a threshold
   must be read from (decided with #238).
5. **`post_batch_notice`**, the posting jobs under "Post-Race Penalty Results" for this round and
   the standings of every later round, and **`delete_batch_notice`** (`review_posting`). They come
   **after** the attendance work, so that a driver a sanction has just sacked or moved to Reserve
   is drawn in the seat he now holds, not the one he has left (#712).
6. **`close`**, **an opening job**, so that it runs last whatever was discarded before it. It
   writes `Penalty review approved | Success`, or `| Incomplete` naming every job a league admin
   discarded, with what was applied and what it changed (`approval_record`). Where `names` or
   `apply` was discarded nothing was changed, and it asks for `results.review.open` as the bot, so
   that a fresh prompt replaces the dead one and the manager may press Approve again at once. Where
   the approval was made, it asks the round's lane for `results.review.prompt` (stage `appeals`):
   the submission channel is the conversation's, so the lane takes the review's prompt and approval
   message down and posts the appeals prompt, saving its id, and a prompt Discord refuses stops that
   lane alone (C44b).
   **It cannot be discarded**, however the approval went (#439, slice 8): dropped, it would leave
   the round in its penalty review, or waiting for its appeals, with no prompt and never final until
   the bot restarts, so a Discard on it is refused, saying which, and only a Retry or one of the
   bot's own tries moves it.

**The check** is the one every control of the review asks (`review_stage_refusal`: the round awaits
its report verdicts, no resubmission is collecting, the prompt is the current one), that no
amendment holds the division, and that no other approval of the round is in hand (`unfinished`,
a stopped one included), which is refused with the wording the review's controls use. An Approve
also waits for the review's lane: it is refused while a staging or a confirmation is still in
hand on it, and where the approval message it was pressed on is no longer the one the submission
row names (`approval_wait_refusal`, C56a).

The payload is ``round_id``, ``division_id``, ``staged`` and ``pardons`` (each as plain data,
`to_payload`), ``prompt_message_id`` and ``approval_message_id``. What is staged travels in it, so a
stop loses none of it once it has been asked for. The time every writer stamps is the queue's
clock, handed in, never `datetime.now`.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.models.change import (
    AuditRecord,
    FollowOn,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.framework.services.queue.queue_records import (
    unfinished,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    with_image_notices,
)
from leaguebot.core.services.seasons import season_service
from leaguebot.core.services.seasons.season_service import round_called, set_round_status_on
from leaguebot.results.services.review import review_posting, review_verdicts
from leaguebot.results.services.review.approval_record import (
    decisions,
    sanction_lines,
    sanctioned,
    sanctioned_lines,
)
from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
from leaguebot.results.services.review.penalty_service import StagedPenalty, apply_penalties_on
from leaguebot.results.services.review.review_state import (
    _BEING_APPROVED,
    StagedPardon,
    _named_drivers_on,
    latest_round_reached,
    review_stage_refusal,
)
from leaguebot.results.services.review.review_confirm_change import approval_wait_refusal
from leaguebot.results.services.review.review_message_parts import parts_ending_at
from leaguebot.results.services.review.review_prompts import _snapshot_staged_drivers_on
from leaguebot.results.services.round_amendment.amendment_writes import held_by_amendment
from leaguebot.results.services.points.scoring import _recompute_session_points_on
from leaguebot.results.services.review.review_posting import (
    NAMES,
    display_names,
    plan_posts,
    posting_steps,
)
from leaguebot.results.services.standings.standings_service import cascade_recompute_from_round_on

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing

__all__ = ["KIND", "report_approval_change"]

KIND = "results.reports.approve"
REVIEW_OPEN = "results.review.open"
APPEALS_OPEN = "results.appeals.open"
REVIEW_PROMPT = "results.review.prompt"

_APPLY = "apply"
_CLOSE = "close"


def _discarded(result: dict[str, Any] | None) -> bool:
    return "discarded" in (result or {})


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def report_approval_change(
    *, attendance: AttendanceAfterReview, drawing: ImageDrawing, now: Callable[[], datetime],
    driver_names_read: AwaitedHook | None = None,
) -> ChangeType:
    """The change that approves a round's reports; see the module. *attendance* is the hook the
    builder hands every change type of the review, *drawing* the image module's, which draws the
    verdicts' pictures, and *now* the queue's clock."""

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        round_id = int(payload["round_id"])
        in_hand = await unfinished(ctx.db_path, [KIND], excluding=ctx.change_id)
        if any(p.get("round_id") == round_id for p in in_hand):
            return Verdict.refuse(_BEING_APPROVED, "The round's reports are being approved.")
        refusal = await review_stage_refusal(
            ctx.db_path, round_id, payload.get("prompt_message_id")
        )
        if refusal is None:
            refusal = await held_by_amendment(
                ctx.db_path, round_id, int(payload["division_id"]),
                then="Approve the reports again then.",
            )
        if refusal is None:
            refusal = await approval_wait_refusal(
                ctx.db_path, round_id, payload.get("approval_message_id")
            )
        if refusal is not None:
            return Verdict.refuse(refusal)
        return Verdict.go()

    async def names_not_discarded(ctx: StepContext) -> bool:
        """The save is due only where the display names it reads were resolved: a discarded
        `names` leaves nothing changed, and the review is opened again."""
        return not any(view.name == NAMES and _discarded(view.result) for view in ctx.steps)

    async def apply(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
        staged = [StagedPenalty.from_payload(p) for p in payload["staged"]]
        pardons = [StagedPardon.from_payload(p) for p in payload["pardons"]]
        when = now()
        actor_id = ctx.actor_id or 0

        facts = await season_service.round_facts_on(db, round_id)
        channel = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?", (round_id,)
            )
        ).fetchone()
        if facts is None or channel is None or channel["channel_id"] is None:
            raise LookupError(f"round {round_id} has no submission channel to approve in")
        round_number, division_name = facts.round_number, facts.division_name

        before = await _snapshot_staged_drivers_on(db, round_id, division_id, sanctioned(staged))
        records: list[dict[str, Any]] = []
        if staged:
            records = await apply_penalties_on(
                db, round_id, division_id, staged, actor_id, now=when
            )
            # Raises where a session cannot be scored: the save is rolled back whole.
            await _recompute_session_points_on(db, round_id)
        # Report verdicts are in; the round now waits on appeals. Guarded against a round that
        # has ended (#167): a settled round is never dragged back into an awaiting state. It is
        # set before the attendance is recorded, so that a round approved after a later one counts
        # as approved when the later round's total is carried forward (#722).
        if not await set_round_status_on(db, round_id, RoundStatus.AWAITING_APPEAL_VERDICTS):
            raise RuntimeError(f"round {round_id} has ended, so its reports cannot be approved")
        # The round's attendance, the pardons and the points carried forward are the hook's, in
        # this save: a fault in them fails the approval whole ("Whole approval fails").
        await attendance.record_on(db, round_id, division_id, pardons, when)
        await cascade_recompute_from_round_on(db, division_id, round_id, display_names(ctx))
        after = await _snapshot_staged_drivers_on(db, round_id, division_id, sanctioned(staged))
        latest = await latest_round_reached(db, round_id, division_id)

        # The audit's entry, in this save [RES-LOG-012]. The pardons are those the round now
        # carries, not those staged: with attendance off, none staged was written.
        round_of = {"round_id": round_id, "round_number": round_number}
        audit = AuditRecord(
            "PENALTY_REVIEW_APPROVED",
            {**round_of, "status": facts.status.value, "affected_drivers": before},
            {
                **round_of,
                "status": RoundStatus.AWAITING_APPEAL_VERDICTS.value,
                "decisions": decisions(staged, actor_id, when),
                "pardons": await attendance.recorded_pardons_on(db, round_id),
                "affected_drivers": after,
            },
            division_id,
        )

        named = await _named_drivers_on(db, division_id, [p.driver_user_id for p in staged])
        is_sprint = facts.format is RoundFormat.SPRINT
        body = "\n".join([
            f"  round: {round_number} ({division_name})",
            *sanction_lines(staged, named, noun="penalties", is_sprint=is_sprint),
            *sanctioned_lines(before, after, named, is_sprint=is_sprint),
        ])

        then: list[PlannedStep] = []
        then.extend(
            review_verdicts.plan_verdicts(round_id, round_number, "penalty_records", records)
        )
        then.extend(review_verdicts.plan_attendance(
            latest, division_id, division_name, heading_round_id=round_id,
            subject_round_id=round_id,
        ))
        then.extend(
            await plan_posts(
                db, round_id, label="Post-Race Penalty Results", later_rounds=True, notice=True
            )
        )
        return StepResult(
            result={
                "round_number": round_number, "division_name": division_name,
                "penalties": len(staged), "pardons": len(pardons), "body": body,
            },
            audits=(audit,),
            then=tuple(then),
        )

    async def close(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        applied = next((view for view in ctx.steps if view.name == _APPLY), None)
        unapplied = (
            applied is None or _discarded(applied.result) or bool((applied.result or {}).get("dropped"))
        )
        if unapplied:
            # Nothing was changed and the review stands, its prompt dead beside nothing: ask for
            # it to open again, as the bot, so that a fresh prompt replaces the dead one.
            row = await (
                await db.execute(
                    "SELECT results_posted FROM round_submission_channels WHERE round_id = ?",
                    (int(ctx.payload["round_id"]),),
                )
            ).fetchone()
            reopen = FollowOn(
                REVIEW_OPEN,
                {
                    "round_id": int(ctx.payload["round_id"]),
                    "label": "Provisional Results",
                    "publish": not (row is not None and row["results_posted"]),
                    "old_prompt_id": ctx.payload.get("prompt_message_id"),
                    "old_prompt_ids": await parts_ending_at(
                        db, int(ctx.payload["round_id"]), "prompt_message_ids",
                        ctx.payload.get("prompt_message_id"),
                    ),
                    "round_number": ctx.payload.get("round_number"),
                    "division_name": ctx.payload.get("division_name"),
                },
                what="the penalty review, opened again after its approval was discarded",
            )
            return StepResult(result={"closed": True, "reopened": True}, follow_ons=(reopen,))
        assert applied is not None
        left = [*review_posting.not_done(ctx), *review_verdicts.not_done(ctx)]
        outcome = "Incomplete" if left else "Success"
        line = (
            f"{ctx.named} | Penalty review approved | {outcome}\n"
            + str((applied.result or {}).get("body", ""))
            + "".join(f"\n  {text}" for text in left)
        )
        return StepResult(
            result={"closed": True}, lines=(line,),
            follow_ons=(await _appeals_prompt_request(db, ctx, applied.result or {}),),
        )

    async def _appeals_prompt_request(
        db: aiosqlite.Connection, ctx: StepContext, applied: dict[str, Any]
    ) -> FollowOn:
        """The round's lane is asked, in the last save, to take the review's two screens down and
        put the appeals stage's prompt up: the submission channel is the conversation's, so its
        lane posts there (C44b), and a prompt Discord refuses stops that lane alone. The round's
        number and division are those the approval read in its save (*applied*), so that the
        prompt's lines name the round whatever the press carried."""
        payload = ctx.payload
        row = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?",
                (int(payload["round_id"]),),
            )
        ).fetchone()
        if row is None or row["channel_id"] is None:
            raise LookupError(f"round {payload['round_id']} has no submission channel")
        # A message posted in several comes down whole, the part carrying the buttons last: the
        # press names that part alone, the rest are read from the row.
        takedowns = [
            {"message_id": part, "what": what}
            for key, column, what in (
                ("prompt_message_id", "prompt_message_ids", "penalty review prompt"),
                ("approval_message_id", "approval_message_ids", "penalty approval message"),
            )
            for part in await parts_ending_at(db, int(payload["round_id"]), column, payload.get(key))
        ]
        return FollowOn(
            REVIEW_PROMPT,
            {
                "stage": "appeals",
                "round_id": int(payload["round_id"]),
                "division_id": int(payload["division_id"]),
                "channel_id": int(row["channel_id"]),
                "takedowns": takedowns,
                "round_number": applied.get("round_number", payload.get("round_number")),
                "division_name": applied.get("division_name", payload.get("division_name")),
            },
            what="the appeals review prompt, with the penalty review taken down",
        )

    async def would_have_no_prompt(ctx: StepContext) -> str:
        """What dropping `close` would leave: the next prompt unasked, whichever way the approval
        went, so the job can only be retried."""
        called = await round_called(ctx.db_path, int(ctx.payload["round_id"]))
        applied = next((view for view in ctx.steps if view.name == _APPLY), None)
        if applied is None or _discarded(applied.result) or (applied.result or {}).get("dropped"):
            return (
                f"{called} could be left in its penalty review with no prompt, never final, "
                "until the bot restarts"
            )
        return (
            f"{called} could be left waiting for its appeals with no prompt, never final, "
            "until the bot restarts"
        )

    async def describe_apply(_ctx: StepContext) -> str:
        return "approving the round's reports"

    async def describe_close(_ctx: StepContext) -> str:
        return "recording that the round's reports are approved"

    def outcome(ctx: OutcomeContext) -> str:
        views = {view.name: view for view in ctx.steps}
        applied = views.get(_APPLY)
        if applied is None or _discarded(applied.result) or (applied.result or {}).get("dropped"):
            return (
                "Nothing was changed. The penalty review is posted again: press Approve again "
                "on it."
            )
        result = applied.result or {}
        penalties, pardons = int(result.get("penalties", 0)), int(result.get("pardons", 0))
        done: list[str] = []
        if penalties:
            done.append(f"{_plural(penalties, 'penalty', 'penalties')} applied")
        if pardons:
            done.append(f"{_plural(pardons, 'pardon', 'pardons')} granted")
        what = " and ".join(done) if done else "nothing was staged"
        reply = (
            f"✅ Round {result.get('round_number', '?')}'s reports are approved "
            f"({result.get('division_name', '?')}): {what}."
        )
        reply += " Its appeals review is posted below."
        left = [*review_posting.not_done(ctx), *review_verdicts.not_done(ctx)]
        return with_image_notices(ctx, "\n".join([reply, *left]))

    steps: dict[str, Step] = {
        **posting_steps(drawing, driver_names_read),
        **review_verdicts.verdict_steps(now, attendance, drawing, driver_names_read),
        _APPLY: Step(
            _APPLY, StepKind.SAVE, apply, still_due=names_not_discarded, describe=describe_apply,
        ),
        _CLOSE: Step(
            _CLOSE, StepKind.SAVE, close, describe=describe_close,
            undiscardable=would_have_no_prompt,
        ),
    }
    def doing(payload: dict[str, Any]) -> str:
        if payload.get("round_number") is None:
            return "Approving the round's reports"
        return (
            f"Approving round {payload['round_number']}'s reports "
            f"({payload.get('division_name', 'its division')})"
        )

    return ChangeType(
        kind=KIND,
        opening=(PlannedStep(NAMES), PlannedStep(_APPLY), PlannedStep(_CLOSE)),
        steps=steps,
        check=check,
        key=lambda payload: f"{KIND}:{payload['round_id']}",
        doing=doing,
        outcome=outcome,
    )
