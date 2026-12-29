"""Approving an amendment's report stage and its appeals stage, carried out on the change queue
(#439, slice 2).

`/results rounds amend` writes the corrected classification at once (stage one), then asks its
manager to approve the reports and, last, the appeals. The two approvals ran inside the buttons
that asked for them, claiming the amendment's deadline in memory and undoing the amendment on any
failure. They are now changes of their own, which the queue saves and resumes:

- **`results.amendment.reports.approve`**: `apply`, one save (the superseded announcements noted,
  the amended sessions' verdict records cleared and the approved reports written back with the
  points recalculated, `round_amend_channels.reports_approved_at` set while the amendment is still
  unclaimed, the deadline kept) and `close`, writing `Amendment's reports approved | Recorded` and asking the
  amendment's lane for **`results.amend.prompt`**, which takes the stage's prompt and approval
  message down and posts the amendment's appeals prompt in the amend channel (C44c): a prompt
  Discord refuses stops that lane alone. Nothing is published: an amendment abandoned part-way has
  nothing on Discord to take back.
- **`results.amendment.appeals.approve`**: `names`, then `apply`, one save (the upheld appeals and
  the points, the round's pardons, the former drivers, the cascade of standings snapshots, the
  attendance recalculation, the release of the snapshot and the deadline, the amend row's
  `closed_at`, and the audit's entry [RES-LOG-014]), then the division's rebuild between the batch notices, the superseded
  announcements and banners taken down, the amendment channel deleted, and `close`, writing
  `Round amended`.

**Nothing is undone because a stage's job failed.** A job that fails stops the queue and is
retried ("Retry like any job"). While a stage's job is in hand, stopped included, the amendment
neither lapses nor can be cancelled, restart recovery leaves it alone, and a Retry approves it
even past its half-hour. Once a league admin discards it, the next sweep undoes an amendment past
its half-hour ("Leave it while stuck"). One change at a time already stops two stages running
together, so no stage claim is taken on this path.

**A stage's Approve waits for the stage to be shown**: it is refused while the amendment's lane
holds a staging or a confirmation in hand (`staging_in_hand`, C56a), whichever stage it is; the
appeals stage's asks it through `approval_wait_refusal`, as the round's own appeals approval does
(#783).

**A stage is not approved while a driver has more time taken back than penalties** in a session
[RES-AMD-087]: each driver and session with a negative sanction in what the stage holds is measured
against the corrected result, so that a corrected classification which dropped the penalty given in
the game is caught, and a correction kept for the appeals stage is measured once the reports it was
made against are approved. Nothing is saved and the stage stays open for the sanction to be removed.
A round's own review needs no such check: its classification cannot change under it, and a removal
that would leave the total below zero is refused as it is asked (`review_stage_change`).

**The release and everything the rebuild writes are saved together**, so a stop after the release
leaves no standings or attendance owed. Once that save is made the amendment can no longer be
abandoned.

**The rebuild is the division's, in the order a league reads it**: the notice, then each round's
heading over its report verdicts and its appeal verdicts, from the amended round on, then the
attendance sheet and the sanctions it owes, and only then every round's results and every round's
standings (each a new message), so that the tables show the seats as the sanctions leave them
(#712). The superseded announcements and banners come down, and the channel is deleted, last.
A round's superseded announcements and the banner heading them are taken down only where every
verdict replacing them was posted (a verdict deleted from a channel is in no channel at all), and a
banner that also heads an attendance sanction card is kept, which its take-down reads as it runs:
the rebuild's own sanction cards go beneath the new banner of the round they fall due at, a
round it posted no banner for raising one of its own, the old banner standing over its earlier
card. Ones left standing are named, with a link, for deletion by hand.

**The payloads** are `round_id`, `division_id`, `session_types` (the sessions amended, as their
values), `staged` (the reports of the report stage, the corrections of the appeals stage, each as
plain data), `pardons`, and for the report stage `appeals` (the upheld appeals the sessions already
carry, which its save clears with the reports: they go on to the appeals stage's prompt in the job,
as the pardons do, since no verdict record holds them in between, #946), `prompt_message_id` and `approval_message_id` (and `prompt_message_ids` and
`approval_message_ids`, every part of either posted in several messages), for
the appeals stage `appeals_prompt_message_id`; `round_number` and `division_name` too, where the
review that asks knows them, which name the round in the acknowledgement. The time every writer
stamps is the queue's clock, handed in, never `datetime.now`.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    AuditRecord,
    FollowOn,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.round import RoundFormat, RoundStatus
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.posting import standing_posts
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.queue_records import (
    unfinished,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    TakenDown,
    with_image_notices,
)
from leaguebot.core.services.drivers.driver_service import current_account_map_for_division
from leaguebot.core.services.drivers.team_service import team_names_for_instances_on
from leaguebot.core.services.seasons.season_service import round_facts_on, rounds_from_on
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.results.models.points_config import SessionType
from leaguebot.results.services.review import review_posting, review_verdicts
from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
from leaguebot.results.services.review.approval_record import sanction_lines
from leaguebot.results.services.review.penalty_service import (
    StagedPenalty,
    apply_penalties_on,
    load_staged_from_records,
    reports_only,
    seconds_carried_on,
    to_remove_first,
)
from leaguebot.results.services.review.review_state import (
    PenaltyReviewState,
    ReadServerConfig,
    StagedPardon,
    _entries_named,
    _named_drivers_on,
    latest_round_reached,
    session_label,
)
from leaguebot.results.services.review.review_message_parts import standing_parts
from leaguebot.results.services.review.review_prompts import _apply_staged_appeals_on, send_appeals_prompt
from leaguebot.results.services.round_amendment.amendment_writes import (
    _AMENDMENT_NOT_OPEN,
    _clear_round_verdict_records_on,
    _recompute_former_drivers_after_amendment_on,
    _remember_superseded_announcements_on,
    snapshot_record,
)
from leaguebot.results.services.submission.results_record import changed_lines, round_record_on
from leaguebot.results.services.points.scoring import _recompute_session_points_on
from leaguebot.results.services.publishing.results_post_service import _delete_posting, _parse_ids
from leaguebot.results.services.review.review_posting import (
    DELETE_BATCH_NOTICE,
    DELETE_CHANNEL,
    DELETE_MESSAGE,
    NAMES,
    POST_BATCH_NOTICE,
    display_names,
    plan_division_posts,
    posting_steps,
)
from leaguebot.results.services.review.review_confirm_change import (
    STAGING_IN_HAND, approval_wait_refusal, staging_in_hand,
)
from leaguebot.results.services.standings.standings_service import cascade_recompute_from_round_on
from leaguebot.results.services.review.verdict_announcement_service import (
    _banners_heading_sanctions_on,
    _banners_of_on,
)
from leaguebot.results.services.review.verdict_records import select_verdicts
from leaguebot.results.stores import round_amendment_store, submission_store, verdict_store
from leaguebot.results.stores.verdict_store import VERDICT_TABLES

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from leaguebot.core.services.settings.config_service import ConfigService

log = logging.getLogger(__name__)

__all__ = ["APPEALS_KIND", "PROMPT_KIND", "REPORTS_KIND", "amendment_stage_changes"]

REPORTS_KIND = "results.amendment.reports.approve"
APPEALS_KIND = "results.amendment.appeals.approve"
PROMPT_KIND = "results.amend.prompt"

_APPLY = "apply"
_CLOSE = "close"
POST_AMENDMENT_APPEALS_PROMPT = review_verdicts.POST_APPEALS_PROMPT
POST_AMENDMENT_REPORTS_PROMPT = "post_reports_prompt"
TAKE_DOWN_VERDICT = "take_down_verdict"
TAKE_DOWN_BANNER = "take_down_banner"

_REBUILD_NOTICE = "\U0001f3a8 Rebuilding the division's results, standings and verdicts — one moment."
_REPORTS_APPROVED = (
    "ℹ️ This amendment's reports are already approved; its appeals follow below."
)
_NOTHING_CHANGED_LAPSED = (
    "Nothing was changed, and the amendment's half-hour has passed, so it will be undone in the "
    "next few minutes. Run `/results rounds amend` again."
)
_VERDICT_COLUMNS = (
    "v.id AS id, v.race_result_id, v.qual_result_id, v.penalty_type, v.time_seconds, "
    "v.description, v.justification, r.driver_user_id AS driver_user_id, "
    "sr.session_type AS session_type"
)


def _discarded(result: dict[str, Any] | None) -> bool:
    return "discarded" in (result or {})


def _unapplied(view: Any) -> bool:
    result = (view.result if view is not None else None) or {}
    return view is None or "discarded" in result or bool(result.get("dropped"))


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _sessions_text(values: list[str]) -> str:
    return ", ".join(values)


def _past(expires_at: Any, now: datetime) -> bool:
    """Whether the amendment's deadline *expires_at* has passed by the handed clock. A deadline
    that cannot be read counts as passed: the amendment is not one to act on."""
    try:
        deadline = datetime.fromisoformat(expires_at)
    except (TypeError, ValueError):
        return True
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=now.tzinfo)
    return deadline <= now


async def _deadline_passed(db: aiosqlite.Connection, round_id: int, now: datetime) -> bool:
    """Whether the half-hour of the amendment of *round_id* has passed. Read on the connection
    handed, so a stage's save and its reply agree on the same row."""
    row = await (
        await db.execute(
            "SELECT expires_at FROM round_amend_channels WHERE round_id = ?", (round_id,)
        )
    ).fetchone()
    return row is None or row["expires_at"] is None or _past(row["expires_at"], now)


async def _open_refusal(
    db_path: str, round_id: int, now: datetime, *, reports_stage: bool
) -> str | None:
    """Why the amendment of *round_id* cannot be acted on now, or None while it is open: its row
    stands with its classification stage done and its deadline not past by the handed clock. The
    report stage is refused once approved; the appeals stage until it is."""
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT pre_amendment_state, expires_at, reports_approved_at "
                "FROM round_amend_channels WHERE round_id = ? AND closed_at IS NULL",
                (round_id,),
            )
        ).fetchone()
    if row is None or row["pre_amendment_state"] is None or row["expires_at"] is None:
        return _AMENDMENT_NOT_OPEN
    if reports_stage and row["reports_approved_at"] is not None:
        return _REPORTS_APPROVED
    if not reports_stage and row["reports_approved_at"] is None:
        return _AMENDMENT_NOT_OPEN
    return _AMENDMENT_NOT_OPEN if _past(row["expires_at"], now) else None


async def _taken_back_refusal(db_path: str, payload: dict[str, Any]) -> str | None:
    """Why a stage holding *payload*'s `staged` cannot be approved for the time it takes back, or
    None where it can [RES-AMD-087]: the first driver, and session of theirs, with a negative
    sanction staged and more time taken back than penalties, the corrected result counted."""
    round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
    staged = [StagedPenalty.from_payload(p) for p in payload["staged"]]
    sanctioned = dict.fromkeys(
        (sp.driver_user_id, sp.session_type)
        for sp in staged
        if sp.penalty_seconds is not None and sp.penalty_seconds < 0
    )
    async with get_connection(db_path) as db:
        for driver, session_type in sanctioned:
            carried = await seconds_carried_on(db, round_id, session_type, driver)
            first = to_remove_first(carried, staged, driver, session_type)
            if not first:
                continue
            *_, is_sprint = await _round_names(db, round_id)
            named = (await _named_drivers_on(db, division_id, [driver]))[driver]
            return (
                f"\u274c This stage cannot be approved: {named} has more time taken back than "
                f"penalties in the **{session_label(session_type, is_sprint=is_sprint)}**. "
                f"Remove {_entries_named(staged, first)} first."
            )
    return None


async def _amend_channel_of(db: aiosqlite.Connection, round_id: int) -> int:
    row = await (
        await db.execute(
            "SELECT channel_id FROM round_amend_channels WHERE round_id = ?", (round_id,)
        )
    ).fetchone()
    if row is None:
        raise LookupError(f"round {round_id} has no amendment to approve")
    return int(row["channel_id"])


async def _round_names(
    db: aiosqlite.Connection, round_id: int
) -> tuple[int, str, int | None, bool]:
    """The round's number, its division's name, its season's number and whether it is a sprint
    round, which is how its sessions are named (#720)."""
    facts = await round_facts_on(db, round_id)
    if facts is None:
        raise LookupError(f"round {round_id} is not in the database")
    return (
        facts.round_number, facts.division_name, facts.season_number,
        facts.format is RoundFormat.SPRINT,
    )


async def _applied_lines(
    db: aiosqlite.Connection, division_id: int, staged: list[StagedPenalty], *, noun: str,
    is_sprint: bool,
) -> list[str]:
    """A stage's approval log lines listing what it applied (`approval_record.sanction_lines`),
    its drivers named as *db* holds them."""
    named = await _named_drivers_on(db, division_id, [sp.driver_user_id for sp in staged])
    return sanction_lines(staged, named, noun=noun, is_sprint=is_sprint)


async def _changed_results(
    db: aiosqlite.Connection, division_id: int, before: list[dict[str, Any]],
    after: list[dict[str, Any]], *, is_sprint: bool,
) -> list[str]:
    """The closing log line's account of the results an amendment changed
    (`results_record.changed_lines`), the drivers and teams named as *db* holds them."""
    rows = [row for session in (*before, *after) for row in session["drivers"]]
    current_of = await current_account_map_for_division(db, division_id)
    named = await _named_drivers_on(
        db, division_id,
        [current_of.get(row["driver_user_id"], row["driver_user_id"]) for row in rows],
    )
    team_names = await team_names_for_instances_on(db, [row["team_instance_id"] for row in rows])
    return changed_lines(before, after, current_of, named, team_names, is_sprint=is_sprint)


def _session_names(values: list[str], *, is_sprint: bool) -> list[str]:
    """The amended sessions as the round names them, for its approval lines (#720)."""
    return [session_label(SessionType(value), is_sprint=is_sprint) for value in values]


def _doing(stage: str) -> Callable[[dict[str, Any]], str]:
    def doing(payload: dict[str, Any]) -> str:
        if payload.get("round_number") is None:
            return f"Approving an amendment's {stage}"
        return (
            f"Approving the {stage} of round {payload['round_number']}'s amendment "
            f"({payload.get('division_name', 'its division')})"
        )

    return doing


def amendment_stage_changes(
    *,
    attendance: AttendanceAfterReview,
    drawing: ImageDrawing,
    now: Callable[[], datetime],
    queue: ChangeQueue,
    config: ConfigService,
    server_config: ReadServerConfig,
    router: OutputRouter,
    driver_names_read: AwaitedHook | None = None,
) -> tuple[ChangeType, ChangeType, ChangeType]:
    """The change types of an amendment's stages, the report stage's, the appeals stage's and the
    amendment's lane's prompt (`results.amend.prompt`); see the module. *attendance* is the hook
    the builder hands every change type of the review, *drawing* the image module's, which draws the verdicts' pictures, *now* the queue's clock and *queue* the queue
    the review's buttons ask their changes of and *config* the league's configuration, read on the
    save's own connection (the server the rebuild's message links name) and *server_config* the
    reader of the configuration their tier check reads and *router* the output router their presses
    are logged through."""

    async def _in_hand(ctx: CheckContext, kind: str, round_id: int) -> bool:
        others = await unfinished(ctx.db_path, [kind], excluding=ctx.change_id)
        return any(p.get("round_id") == round_id for p in others)

    async def _closed_unapplied(db: aiosqlite.Connection, ctx: StepContext) -> dict[str, Any]:
        """What `close` keeps where the stage's `apply` was discarded: whether the amendment's
        half-hour has passed by now, which decides whether the manager may press Approve again or
        the next sweep undoes the amendment."""
        return {
            "closed": True,
            "lapsed": await _deadline_passed(db, int(ctx.payload["round_id"]), now()),
        }

    def _lapsed(ctx: OutcomeContext) -> bool:
        closed = next((view for view in ctx.steps if view.name == _CLOSE), None)
        return bool(((closed.result if closed is not None else None) or {}).get("lapsed"))

    # ── The report stage ──────────────────────────────────────────────────

    async def check_reports(ctx: CheckContext) -> Verdict:
        round_id = int(ctx.payload["round_id"])
        refusal = await _open_refusal(ctx.db_path, round_id, now(), reports_stage=True)
        if refusal is None and await _in_hand(ctx, REPORTS_KIND, round_id):
            refusal = _AMENDMENT_NOT_OPEN
        if refusal is None and await staging_in_hand(ctx.db_path, round_id, amendment=True):
            refusal = STAGING_IN_HAND
        if refusal is None:
            refusal = await _taken_back_refusal(ctx.db_path, ctx.payload)
        return Verdict.go() if refusal is None else Verdict.refuse(refusal)

    async def apply_reports(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
        session_types = [SessionType(value) for value in payload["session_types"]]
        staged = [StagedPenalty.from_payload(p) for p in payload["staged"]]
        when = now()
        channel_id = await _amend_channel_of(db, round_id)
        round_number, division_name, _season, is_sprint = await _round_names(db, round_id)

        # Only an amendment still unclaimed (`expires_at IS NOT NULL`) can be approved: a stage
        # approved after the sweep or Cancel took the amendment writes nothing, and the deadline
        # is kept, never extended.
        if not await round_amendment_store.approve_reports(db, round_id, when, ctx.actor_id):
            raise RuntimeError(f"the amendment of round {round_id} is no longer open")
        await _remember_superseded_announcements_on(db, round_id, session_types)
        await _clear_round_verdict_records_on(db, round_id, session_types)
        if staged:
            await apply_penalties_on(db, round_id, division_id, staged, ctx.actor_id or 0, now=when)
            # Raises where a session cannot be scored: the save is rolled back whole.
            await _recompute_session_points_on(db, round_id)
        applied = await _applied_lines(
            db, division_id, staged, noun="penalties", is_sprint=is_sprint
        )

        # The half-hour covers both steps and is never extended: a reports approval landing after
        # it (stuck on the queue, then retried) is recorded, and nothing carries on from it. The
        # amendment is undone at the next sweep, and the manager runs the command again.
        late = await _deadline_passed(db, round_id, when)
        return StepResult(
            result={
                "round_number": round_number, "division_name": division_name,
                "reports": len(staged), "applied": applied,
                "sessions": _session_names(payload["session_types"], is_sprint=is_sprint),
                "late": late,
                "channel_id": channel_id,
            },
        )

    async def close_reports(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        applied = next((view for view in ctx.steps if view.name == _APPLY), None)
        if _unapplied(applied):
            return StepResult(result=await _closed_unapplied(db, ctx))
        assert applied is not None
        result = applied.result or {}
        line = "\n".join([
            f"{ctx.named} | Amendment's reports approved | Recorded",
            f"  round: {result['round_number']} ({result['division_name']}), "
            f"sessions: {_sessions_text(result['sessions'])}",
            *result["applied"],
            "  Nothing is published until the appeal stage is approved.",
        ])
        if result.get("late"):
            line += "\n  The half-hour had passed: the amendment is undone at the next sweep."
        if result.get("late"):
            return StepResult(result={"closed": True}, lines=(line,))
        # The amendment's lane is asked, in the last save, to take the stage's two screens down
        # and put the appeals stage's prompt up: the amend channel is the conversation's, so its
        # lane posts there (C44c), and a prompt Discord refuses stops that lane alone.
        payload = ctx.payload
        asked = FollowOn(
            PROMPT_KIND,
            {
                "round_id": int(payload["round_id"]),
                "division_id": int(payload["division_id"]),
                "channel_id": int(result["channel_id"]),
                "session_types": list(payload["session_types"]),
                "appeals": list(payload["appeals"]),
                "pardons": list(payload["pardons"]),
                # A message posted in several comes down whole, the part with the buttons last.
                "takedowns": [
                    {"message_id": part, "what": what}
                    for ids, last, what in (
                        ("prompt_message_ids", "prompt_message_id", "report review prompt"),
                        ("approval_message_ids", "approval_message_id", "approval message"),
                    )
                    for part in standing_parts(payload.get(ids) or [], payload.get(last))
                ],
                "round_number": result["round_number"],
                "division_name": result["division_name"],
            },
            what="the amendment's appeals stage prompt, with the report stage taken down",
        )
        return StepResult(result={"closed": True}, lines=(line,), follow_ons=(asked,))

    def outcome_reports(ctx: OutcomeContext) -> str:
        applied = next((view for view in ctx.steps if view.name == _APPLY), None)
        if _unapplied(applied):
            if _lapsed(ctx):
                return _NOTHING_CHANGED_LAPSED
            return (
                "Nothing was changed. Press Approve again on the amendment's report stage, "
                "before it lapses."
            )
        assert applied is not None
        result = applied.result or {}
        reports = int(result.get("reports", 0))
        what = f"{_plural(reports, 'report', 'reports')} kept" if reports else "no reports"
        named = f"Round {result.get('round_number', '?')}'s amendment reports are approved " \
            f"({result.get('division_name', '?')}): {what}."
        if result.get("late"):
            return (
                f"⚠️ {named}\nThe amendment's half-hour has passed, so it will be undone in the "
                "next few minutes. Run `/results rounds amend` again."
            )
        return f"✅ {named} Its appeals stage is posted below."

    # ── The appeals stage ─────────────────────────────────────────────────

    async def check_appeals(ctx: CheckContext) -> Verdict:
        round_id = int(ctx.payload["round_id"])
        refusal = await _open_refusal(ctx.db_path, round_id, now(), reports_stage=False)
        if refusal is None and await _in_hand(ctx, APPEALS_KIND, round_id):
            refusal = _AMENDMENT_NOT_OPEN
        if refusal is None:
            # An amendment's approval question is in memory alone: none to be replaced.
            refusal = await approval_wait_refusal(ctx.db_path, round_id, None, amendment=True)
        if refusal is None:
            refusal = await _taken_back_refusal(ctx.db_path, ctx.payload)
        return Verdict.go() if refusal is None else Verdict.refuse(refusal)

    async def names_not_discarded(ctx: StepContext) -> bool:
        return not any(view.name == NAMES and _discarded(view.result) for view in ctx.steps)

    async def apply_appeals(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
        staged = [StagedPenalty.from_payload(p) for p in payload["staged"]]
        pardons = [StagedPardon.from_payload(p) for p in payload["pardons"]]
        when = now()
        channel_id = await _amend_channel_of(db, round_id)
        round_number, division_name, season_number, is_sprint = await _round_names(db, round_id)
        # What stood before the amendment, read before the snapshot is dropped below and the
        # pardons rewritten: once this save is made nothing else holds it.
        amendment = await (
            await db.execute(
                "SELECT pre_amendment_state, started_by, reports_approved_by, "
                "reports_approved_at FROM round_amend_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
        if amendment is None or amendment["pre_amendment_state"] is None:
            raise LookupError(f"round {round_id} has no amendment to approve")
        # What the amendment replaced, for the audit's entry below, read before this save drops
        # the snapshot and rewrites the pardons [RES-LOG-014]: nothing else holds either after it.
        sessions_before = snapshot_record(json.loads(amendment["pre_amendment_state"]))
        pardons_before = await attendance.recorded_pardons_on(db, round_id)

        # The upheld appeals and the points they move (raising where a session cannot be scored:
        # the save is rolled back whole), then the round's pardons, the former drivers (the one
        # path that can take a flag down, read from the snapshot the release below destroys), the
        # cascade of standings and the attendance rebuilt from the corrected results.
        await _apply_staged_appeals_on(db, round_id, division_id, staged, ctx.actor_id or 0, now=when)
        await attendance.rewrite_pardons_on(db, round_id, pardons, when)
        await _recompute_former_drivers_after_amendment_on(db, round_id)
        await cascade_recompute_from_round_on(db, division_id, round_id, display_names(ctx))
        await attendance.recalculate_on(db, round_id, division_id)
        # The commitment: from this save nothing reverts the round, and what the rebuild below
        # shows is already in the database.
        await round_amendment_store.drop_snapshot(db, round_id)
        await submission_store.close(db, round_id)
        await round_amendment_store.close_in_channel(db, round_id, channel_id, when)
        applied = await _applied_lines(
            db, division_id, staged, noun="corrections", is_sprint=is_sprint
        )

        # The audit's entry, in this save [RES-LOG-012, RES-LOG-014]: each amended session whole,
        # with the penalties and corrections it carries, and the round's pardons.
        sessions_after = await round_record_on(
            db, round_id, [SessionType(value) for value in payload["session_types"]]
        )
        changed = await _changed_results(
            db, division_id, sessions_before, sessions_after, is_sprint=is_sprint
        )
        round_of = {"round_id": round_id, "round_number": round_number}
        audit = AuditRecord(
            "RESULT_AMENDED",
            {**round_of, "sessions": sessions_before, "pardons": pardons_before},
            {
                **round_of,
                "sessions": sessions_after,
                "pardons": await attendance.recorded_pardons_on(db, round_id),
                "opened_by": amendment["started_by"],
                "reports_approved_by": amendment["reports_approved_by"],
                "reports_approved_at": amendment["reports_approved_at"],
                "appeals_approved_by": ctx.actor_id,
            },
            division_id,
        )

        then = await _plan_rebuild(db, config, round_id, division_id, division_name, channel_id)
        return StepResult(
            result={
                "round_number": round_number, "division_name": division_name,
                "season_number": season_number, "applied": applied, "changed": changed,
                "sessions": _session_names(payload["session_types"], is_sprint=is_sprint),
                "corrections": len(staged),
            },
            audits=(audit,),
            then=tuple(then),
        )

    async def close_appeals(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        applied = next((view for view in ctx.steps if view.name == _APPLY), None)
        if _unapplied(applied):
            return StepResult(result=await _closed_unapplied(db, ctx))
        assert applied is not None
        result = applied.result or {}
        left = _left(ctx)
        hint = [line for line in left if line.startswith("Repair the cause")]
        summary = "\n".join([
            f"{ctx.named} | Round amended | {'Incomplete' if left else 'Success'}",
            f"  season: {result.get('season_number')}, division: {result['division_name']}",
            f"  round: {result['round_number']}, sessions: {_sessions_text(result['sessions'])}",
            *result["applied"],
            *result["changed"],
        ])
        if left:
            summary += "".join(f"\n  {line}" for line in left if line not in hint)
            summary += "".join(f"\n  {line}" for line in hint)
        return StepResult(result={"closed": True}, lines=(summary,))

    def outcome_appeals(ctx: OutcomeContext) -> str:
        applied = next((view for view in ctx.steps if view.name == _APPLY), None)
        if _unapplied(applied):
            if _lapsed(ctx):
                return _NOTHING_CHANGED_LAPSED
            return "Nothing was changed. Press Approve again on the amendment's appeals stage."
        left = _left(ctx)
        if left:
            text = "\n".join(
                ["⚠️ The amendment is applied, but some of it could not be posted:", *left]
            )
        else:
            text = "✅ Amendment applied, and the division's channels rebuilt in round order."
        return with_image_notices(ctx, text)

    def appeals_taken_down(ctx: OutcomeContext) -> TakenDown | None:
        """The approval deletes the amendment channel it was pressed in, and the reply with it:
        the line the interaction channel is told in its place names the round, the division and
        who approved, then what could not be posted and the pictures' notices."""
        channel_id = review_posting.channel_taken_down(ctx)
        applied = next((view for view in ctx.steps if view.name == _APPLY), None)
        if channel_id is None or _unapplied(applied):
            return None
        assert applied is not None
        result = applied.result or {}
        stage = (
            f"Round {result['round_number']} ({result['division_name']}) is amended: its appeals "
            f"stage was approved by <@{ctx.actor_id}>"
        )
        left = _left(ctx)
        if left:
            text = "\n".join([f"⚠️ {stage}, but some of it could not be posted:", *left])
        else:
            text = f"✅ {stage}, and the division's channels are rebuilt in round order."
        return TakenDown(channel_id, with_image_notices(ctx, text))

    # ── The rebuild's own jobs ────────────────────────────────────────────

    async def describe_appeals_prompt(ctx: StepContext) -> str:
        return f"posting the amendment's appeals prompt in <#{ctx.step_payload['channel_id']}>"

    async def post_appeals_prompt(ctx: StepContext) -> StepResult:
        """Open the amendment's last stage in its channel: the reports as the round's records hold
        them, the corrections and the pardons as the report stage carried them. The report stage
        cleared the appeal records, so the corrections are never read from there (#946)."""
        payload = ctx.step_payload
        guild = await review_posting._league_guild(ctx.bot)
        channel = review_posting._channel(guild, int(payload["channel_id"]), "amendment")
        # The prompt a try posted and failed to save the job's mark of, or what a post refused
        # part-way could not take down.
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        session_types = [SessionType(value) for value in ctx.payload["session_types"]]
        reports, _cleared, _stored = await load_staged_from_records(
            ctx.db_path, int(payload["round_id"]), attendance=attendance,
            session_types=session_types,
        )
        async with get_connection(ctx.db_path) as db:
            round_number, division_name, _season, is_sprint = await _round_names(
                db, int(payload["round_id"])
            )
        state = PenaltyReviewState(
            round_id=int(payload["round_id"]),
            division_id=int(payload["division_id"]),
            submission_channel_id=channel.id,
            session_types_present=session_types,
            db_path=ctx.db_path,
            bot=ctx.bot,
            queue=queue,
            server_config=server_config,
            router=router,
            attendance=attendance,
            staged=reports,
            staged_appeals=[StagedPenalty.from_payload(p) for p in ctx.payload["appeals"]],
            staged_pardons=[StagedPardon.from_payload(p) for p in ctx.payload["pardons"]],
            round_number=round_number,
            division_name=division_name,
            is_amendment=True,
            is_sprint=is_sprint,
        )
        parts = await send_appeals_prompt(ctx.bot, channel, state)
        return StepResult(result={
            "message_id": parts[-1], "message_ids": parts, "new": parts, "channel_id": channel.id,
        })

    async def describe_reports_prompt(ctx: StepContext) -> str:
        return f"posting the amendment's report stage in <#{ctx.step_payload['channel_id']}>"

    async def post_reports_prompt(ctx: StepContext) -> StepResult:
        """Open the amendment's second stage in its channel, once stage one is recorded: the
        decisions the amended sessions already carry, for the manager to change."""
        from leaguebot.results.services.round_amendment.amendment_writes import run_amendment_review_stages

        payload = ctx.step_payload
        guild = await review_posting._league_guild(ctx.bot)
        channel = review_posting._channel(guild, int(payload["channel_id"]), "amendment")
        # The prompt a try posted and failed to save the job's mark of, or what a post refused
        # part-way could not take down.
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        async with get_connection(ctx.db_path) as db:
            _number, _division, _season, is_sprint = await _round_names(db, int(payload["round_id"]))
        state = await run_amendment_review_stages(
            ctx.db_path, int(payload["round_id"]), int(payload["division_id"]), channel, ctx.bot,
            queue, server_config, router,
            round_number=int(payload["round_number"]), division_name=str(payload["division_name"]),
            session_types=[SessionType(value) for value in payload["session_types"]],
            attendance=attendance, is_sprint=is_sprint,
        )
        return StepResult(
            result={
                "message_id": state.prompt_message_id, "message_ids": state.prompt_message_ids,
                "new": state.prompt_message_ids, "channel_id": channel.id,
            }
        )

    async def replacements_posted(ctx: StepContext) -> bool:
        """A round's old announcements and banner come down only once every verdict replacing
        them stands: a verdict deleted from a channel is in no channel at all."""
        round_id = ctx.step_payload["round_id"]
        return all(
            view.done and not _discarded(view.result)
            for view in ctx.steps
            if view.name == review_verdicts.ANNOUNCE_VERDICT and view.payload["round_id"] == round_id
        )

    async def describe_take_down(ctx: StepContext) -> str:
        payload = ctx.step_payload
        what = "verdict banner" if ctx.step_name == TAKE_DOWN_BANNER else "verdict announcement"
        return f"deleting a superseded {what} in <#{payload['channel_id']}>"

    async def take_down_verdict(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        guild = await review_posting._league_guild(ctx.bot)
        channel = as_text_channel(guild.get_channel(int(payload["channel_id"])))
        if channel is None:
            return StepResult(result={"gone": True})
        anchor = int(payload["anchor"])
        # A retry deletes only the chunks the last try left, which a Discard then names.
        kept = ctx.kept or {}
        chunks = (
            [int(i) for i in kept["left"]] if "left" in kept
            else payload.get("chunks") or [anchor]
        )
        failures: list[Any] = []
        left = await _delete_posting(
            channel, chunks[0] if "left" in kept else anchor, chunks, label="verdict",
            kind="notice", now=ctx.now, failures=failures,
        )
        if left:
            raise StepFailedOnDiscord(
                "the superseded verdict announcement could not be deleted",
                result={
                    "left": left,
                    "links": [channel.get_partial_message(i).jump_url for i in left],
                },
            ) from (failures[0] if failures else None)
        return StepResult(result={"deleted": True})

    async def take_down_banner(ctx: StepContext) -> StepResult:
        payload = ctx.step_payload
        guild = await review_posting._league_guild(ctx.bot)
        channel = as_text_channel(guild.get_channel(int(payload["channel_id"])))
        if channel is None:
            return StepResult(result={"gone": True})
        message_id = int(payload["message_id"])
        # The sanction jobs run before the take-downs, so whether this banner heads a card is
        # read now, not when the rebuild was planned. A card of the rebuild goes beneath the
        # rebuild's own heading; but where that heading was discarded, the card is recorded
        # under the round's last banner, which may be this old one, and a banner that heads a
        # sanction card is kept.
        async with get_connection(ctx.db_path) as db:
            if await _banners_heading_sanctions_on(db, [message_id]):
                return StepResult(result={"kept": True})
        failures: list[Any] = []
        left = await _delete_posting(
            channel, message_id, [message_id], label="verdict banner",
            kind="notice", now=ctx.now, failures=failures,
        )
        if left:
            raise StepFailedOnDiscord(
                "the superseded verdict banner could not be deleted",
                result={"link": payload.get("link")},
            ) from (failures[0] if failures else None)
        return StepResult(result={"deleted": True})

    async def forget_banner(
        db: aiosqlite.Connection, ctx: StepContext, result: StepResult
    ) -> None:
        if (result.result or {}).get("kept"):
            return
        await verdict_store.forget_banners(db, [int(ctx.step_payload["message_id"])])

    steps: dict[str, Step] = {
        **posting_steps(drawing, driver_names_read),
        **review_verdicts.verdict_steps(now, attendance, drawing, driver_names_read),
        TAKE_DOWN_VERDICT: Step(
            TAKE_DOWN_VERDICT, StepKind.DELETE, take_down_verdict, still_due=replacements_posted,
            describe=describe_take_down,
        ),
        TAKE_DOWN_BANNER: Step(
            TAKE_DOWN_BANNER, StepKind.DELETE, take_down_banner, still_due=replacements_posted,
            describe=describe_take_down, record=forget_banner,
        ),
    }

    async def describe_reports(_ctx: StepContext) -> str:
        return "approving the amendment's reports"

    async def describe_appeals(_ctx: StepContext) -> str:
        return "approving the amendment's appeals"

    async def describe_close(_ctx: StepContext) -> str:
        return "recording the amendment's approval"

    # The report stage publishes and moves nothing: its one save, and the request for the lane's
    # prompt that takes its own screens down and opens the next stage.
    reports_steps = {
        _APPLY: Step(_APPLY, StepKind.SAVE, apply_reports, describe=describe_reports),
        _CLOSE: Step(_CLOSE, StepKind.SAVE, close_reports, describe=describe_close),
    }
    appeals_steps = {
        **steps,
        _APPLY: Step(
            _APPLY, StepKind.SAVE, apply_appeals, still_due=names_not_discarded,
            describe=describe_appeals,
        ),
        _CLOSE: Step(_CLOSE, StepKind.SAVE, close_appeals, describe=describe_close),
    }
    reports = ChangeType(
        kind=REPORTS_KIND,
        opening=(PlannedStep(_APPLY), PlannedStep(_CLOSE)),
        steps=reports_steps,
        check=check_reports,
        key=lambda payload: f"{REPORTS_KIND}:{payload['round_id']}",
        doing=_doing("reports"),
        outcome=outcome_reports,
    )
    appeals = ChangeType(
        kind=APPEALS_KIND,
        opening=(PlannedStep(NAMES), PlannedStep(_APPLY), PlannedStep(_CLOSE)),
        steps=appeals_steps,
        check=check_appeals,
        key=lambda payload: f"{APPEALS_KIND}:{payload['round_id']}",
        doing=_doing("appeals"),
        outcome=outcome_appeals,
        reply_taken_down=appeals_taken_down,
    )
    return reports, appeals, _prompt_change(
        post_appeals_prompt, describe_appeals_prompt, post_reports_prompt, describe_reports_prompt
    )


# ---------------------------------------------------------------------------
# The amendment's lane: the appeals stage's prompt
# ---------------------------------------------------------------------------


def _prompt_change(
    post: Callable[[StepContext], Awaitable[StepResult]],
    describe_post: Callable[[StepContext], Awaitable[str]],
    post_reports: Callable[[StepContext], Awaitable[StepResult]],
    describe_reports: Callable[[StepContext], Awaitable[str]],
) -> ChangeType:
    """The change that puts the amendment's report stage, or its appeals stage, up, on the
    amendment's lane (C44c).

    Asked by `results.amend.stage_one` with ``stage`` "reports", it posts the report stage's
    prompt in the amendment channel (*post_reports*) and nothing more; the payload is the
    amendment's ``round_id``, ``division_id``, ``channel_id``, ``session_types``,
    ``round_number`` and ``division_name``. Asked by the report stage's approval, as follows.

    Asked by `results.amendment.reports.approve` in its last save: it takes the report stage's
    prompt and approval message down (``takedowns``, each ``message_id`` and ``what``), then posts
    the appeals stage's prompt in the amendment channel. A refusal stops the amendment's lane
    alone; the report stage's approval is done by then. The payload is the report stage's
    (``round_id``, ``division_id``, ``session_types``, ``appeals``, ``pardons``,
    ``round_number``, ``division_name``) with ``channel_id`` (the lane) and ``takedowns``. The conversation stands
    while the round's amendment row names the channel and is not closed.
    """

    async def check(ctx: CheckContext) -> Verdict:
        async with get_connection(ctx.db_path) as db:
            if not await _amendment_stands(db, ctx.payload):
                return Verdict.not_due("The amendment is over.")
        return Verdict.go()

    async def conversation_open(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
        return await _amendment_stands(db, payload)

    async def close(_db: aiosqlite.Connection, _ctx: StepContext) -> StepResult:
        return StepResult(result={"closed": True})

    async def describe_close(_ctx: StepContext) -> str:
        return "recording that the amendment's appeals stage is up"

    def _not_posted(ctx: OutcomeContext) -> bool:
        prompt = next(
            (v for v in ctx.steps
             if v.name in (POST_AMENDMENT_APPEALS_PROMPT, POST_AMENDMENT_REPORTS_PROMPT)),
            None,
        )
        return prompt is not None and _discarded(prompt.result)

    _CANNOT_GO_ON = (
        "⚠️ The appeals stage's prompt could not be posted in the amendment channel, so the "
        "amendment cannot go on: cancel it, or let it lapse, then run `/results rounds amend` "
        "again."
    )
    _REPORTS_CANNOT_GO_ON = _CANNOT_GO_ON.replace("appeals stage's", "report stage's")

    def _cannot_go_on(payload: dict[str, Any]) -> str:
        return _REPORTS_CANNOT_GO_ON if payload.get("stage") == "reports" else _CANNOT_GO_ON

    def outcome(ctx: OutcomeContext) -> str:
        if _not_posted(ctx):
            return _cannot_go_on(ctx.payload)
        if ctx.payload.get("stage") == "reports":
            return f"✅ The amendment's report stage is up (round {ctx.payload['round_id']})."
        return f"✅ The amendment's appeals stage is up (round {ctx.payload['round_id']})."

    def finished_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """A discarded prompt is named in the log, where the manager who approved the reports
        will read it: the reply that approved them has long been sent."""
        if not _not_posted(ctx):
            return ()
        # Headed by the stage behind the prompt: nothing has been approved where the report
        # stage's own prompt is the one discarded.
        stage = (
            "Amended results entered" if ctx.payload.get("stage") == "reports"
            else "Amendment's reports approved"
        )
        return (
            f"{ctx.named} | {stage} | Incomplete\n"
            f"  round: {ctx.payload.get('round_number') or ctx.payload['round_id']} "
            f"({ctx.payload.get('division_name', '?')})\n"
            f"  {_cannot_go_on(ctx.payload)}",
        )

    def tell_origin(ctx: OutcomeContext) -> str | None:
        """The manager's reply to the approval, while it can be updated, hears of a discarded
        prompt too."""
        return _cannot_go_on(ctx.payload) if _not_posted(ctx) else None

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        channel_id = int(payload["channel_id"])
        if payload.get("stage") == "reports":
            return (
                PlannedStep(POST_AMENDMENT_REPORTS_PROMPT, dict(payload)),
                PlannedStep(_CLOSE),
            )
        takedowns = payload.get("takedowns", [])
        return (
            *review_posting._deletes(
                channel_id, [int(down["message_id"]) for down in takedowns],
                " and ".join(dict.fromkeys(str(down["what"]) for down in takedowns)),
                kind="owned",
            ),
            PlannedStep(POST_AMENDMENT_APPEALS_PROMPT, {
                "round_id": int(payload["round_id"]), "division_id": int(payload["division_id"]),
                "channel_id": channel_id,
            }),
            PlannedStep(_CLOSE),
        )

    def doing(payload: dict[str, Any]) -> str:
        if payload.get("stage") == "reports":
            return f"Putting up the report stage of round {payload['round_number']}'s amendment"
        if payload.get("round_number") is None:
            return "Putting up an amendment's appeals stage"
        return (
            f"Putting up the appeals stage of round {payload['round_number']}'s amendment "
            f"({payload.get('division_name', 'its division')})"
        )

    return ChangeType(
        kind=PROMPT_KIND,
        opening=(),
        steps={
            DELETE_MESSAGE: posting_steps()[DELETE_MESSAGE],
            POST_AMENDMENT_APPEALS_PROMPT: Step(
                POST_AMENDMENT_APPEALS_PROMPT, StepKind.ACT, post, describe=describe_post,
            ),
            POST_AMENDMENT_REPORTS_PROMPT: Step(
                POST_AMENDMENT_REPORTS_PROMPT, StepKind.ACT, post_reports,
                describe=describe_reports,
            ),
            _CLOSE: Step(_CLOSE, StepKind.SAVE, close, describe=describe_close),
        },
        check=check,
        key=lambda payload: f"{PROMPT_KIND}:{payload['round_id']}",
        doing=doing,
        outcome=outcome,
        lane=lambda payload: f"channel:{int(payload['channel_id'])}",
        conversation_open=conversation_open,
        writes=(),
        plan=plan,
        finished_lines=finished_lines,
        tell_origin=tell_origin,
        turn_channel=lambda payload: int(payload["channel_id"]),
    )


async def _amendment_stands(db: aiosqlite.Connection, payload: dict[str, Any]) -> bool:
    """Whether the round's amendment still holds the channel the lane is named for: its row stands
    in that channel and is not closed."""
    row = await (
        await db.execute(
            "SELECT 1 FROM round_amend_channels WHERE round_id = ? AND channel_id = ? "
            "AND closed_at IS NULL",
            (int(payload["round_id"]), int(payload["channel_id"])),
        )
    ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# What the rebuild plans, and what a Discard of it leaves
# ---------------------------------------------------------------------------


def _left(ctx: OutcomeContext) -> list[str]:
    """What was not done, one line each, in the order the jobs stood: the posting and verdict
    jobs a league admin discarded, the announcements left standing, and the channel."""
    lines = [*review_posting.not_done(ctx), *review_verdicts.not_done(ctx)]
    # `not_done` ends the posting lines with the commands that finish them; the standing
    # announcements go before it, so that the commands close the list.
    standing: list[str] = []
    for view in ctx.steps:
        if view.name not in (TAKE_DOWN_VERDICT, TAKE_DOWN_BANNER):
            continue
        result = view.result or {}
        link = ", ".join(result.get("links") or []) or result.get("link") or view.payload.get("link")
        what = "banner" if view.name == TAKE_DOWN_BANNER else "announcement"
        if _discarded(result):
            standing.append(
                f"⚠️ A superseded verdict {what} could not be deleted ({link}): delete it by hand."
            )
        elif result.get("dropped"):
            standing.append(
                f"⚠️ A superseded verdict {what} was left standing, its replacements not having "
                f"all gone out ({link}): delete it by hand once the verdicts are posted."
            )
    repair = [line for line in lines if line.startswith("Repair the cause")]
    body = [line for line in lines if line not in repair]
    return [*body, *standing, *repair]


async def _plan_rebuild(
    db: aiosqlite.Connection, config: ConfigService, round_id: int, division_id: int,
    division_name: str, channel_id: int,
) -> list[PlannedStep]:
    """The jobs that rebuild the division's channels once the amendment is saved, in the order a
    league reads them (see the module), read on the save's own connection."""
    guild_id = await config.get_league_server_id_on(db)

    def link(channel: Any, message_id: int) -> str | None:
        if guild_id is None or not channel:
            return None
        return f"https://discord.com/channels/{guild_id}/{channel}/{message_id}"

    rounds = [
        each for each in await rounds_from_on(db, division_id, round_id)
        if each.status != RoundStatus.CANCELLED.value
    ]

    planned: list[PlannedStep] = [
        PlannedStep(POST_BATCH_NOTICE, {"channel_id": channel_id, "text": _REBUILD_NOTICE}),
    ]
    takes_down: list[PlannedStep] = []
    for rnd in rounds:
        this_round = rnd.id
        appeals = sorted(
            await select_verdicts(db, "appeal_records", _VERDICT_COLUMNS, round_id=this_round),
            key=lambda r: r["id"],
        )
        penalties = reports_only(
            sorted(
                await select_verdicts(db, "penalty_records", _VERDICT_COLUMNS, round_id=this_round),
                key=lambda r: r["id"],
            ),
            appeals,
        )
        planned.extend(
            review_verdicts.plan_round_verdicts(
                this_round, rnd.round_number, penalties, appeals
            )
        )

        # The announcements these replace: those the rows still hold, and for the amended round
        # those its report stage noted before it cleared their records.
        old: list[dict[str, Any]] = []
        for table in VERDICT_TABLES:
            old.extend(await select_verdicts(
                db, table,
                "v.announcement_message_id AS anchor, v.announcement_message_ids AS chunks, "
                "v.announcement_channel_id AS channel_id, r.driver_user_id AS driver_user_id",
                round_id=this_round, where=" AND v.announcement_message_id IS NOT NULL",
            ))
        if this_round == round_id:
            noted = await (
                await db.execute(
                    "SELECT superseded_announcements FROM round_amend_channels WHERE round_id = ?",
                    (round_id,),
                )
            ).fetchone()
            if noted is not None and noted["superseded_announcements"]:
                old.extend(json.loads(noted["superseded_announcements"]))
        for entry in old:
            if not entry.get("channel_id"):
                continue
            takes_down.append(PlannedStep(TAKE_DOWN_VERDICT, {
                "round_id": this_round, "channel_id": int(entry["channel_id"]),
                "anchor": int(entry["anchor"]), "chunks": _parse_ids(entry.get("chunks")),
                "driver_user_id": entry.get("driver_user_id"),
                "link": link(entry["channel_id"], int(entry["anchor"])),
            }))

        # The banner heading them goes with them, unless it also heads a sanction card.
        banners = await _banners_of_on(db, this_round)
        kept = await _banners_heading_sanctions_on(db, [message_id for _c, message_id in banners])
        for banner_channel, message_id in banners:
            if message_id in kept:
                continue
            takes_down.append(PlannedStep(TAKE_DOWN_BANNER, {
                "round_id": this_round, "channel_id": int(banner_channel),
                "message_id": int(message_id), "link": link(banner_channel, int(message_id)),
            }))

    planned.extend(review_verdicts.plan_attendance(
        await latest_round_reached(db, round_id, division_id), division_id, division_name,
        own_heading=True, subject_round_id=round_id,
        pending_completion=await review_posting.pending_completion_on(db),
        subject_round_number=next(
            (each.round_number for each in rounds if each.id == round_id), None
        ),
    ))
    planned.extend(await plan_division_posts(db, division_id))
    planned.append(PlannedStep(DELETE_BATCH_NOTICE, {"channel_id": channel_id}))
    planned.extend(takes_down)
    planned.append(PlannedStep(DELETE_CHANNEL, {
        "channel_id": channel_id, "round_id": round_id, "what": "amendment channel",
        "reason": "Amendment applied",
    }))
    return planned
