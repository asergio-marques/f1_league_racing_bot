"""The jobs that tell a league of a round's review: its verdicts, its attendance sheet and the
sanctions that follow (#439, slice 2).

The approvals of a round's reports and appeals, and an amendment's replay, plan these jobs from
this module, as they plan their posts from `review_posting`: `plan_verdicts` gives the heading and
one verdict for each record an approval saved, `plan_attendance` the sheet and the sanctions after
it, `verdict_steps(now, attendance, drawing)` the jobs themselves for a change type's `steps`, and `not_done(ctx)` one
line for each job a league admin discarded, for the outcome and the `Incomplete` line. Where a
discarded heading, verdict, sanction card, sheet or lineup job left a message standing
(`StepView.left_standing`), its line says that it was posted and that the bot has no record of the
post, links each message and asks for deletion by hand, and says "not posted" or "not announced"
only where nothing stands. The appeals prompt's line says "not posted" whatever stands, as the
prompt is posted again.

**Every failure stops the queue** (the owner's rule), and so a job here never swallows what the
old code reported and went on from. A division with no verdicts channel set, or one given and
since deleted, fails the job that needs it ("reported, not skipped"): the manager sets the channel
and presses Retry. A retry posts as text [ARC-PST-013].

**The heading is a job of its own** (`announce_heading`), ahead of the verdicts, and a heading
Discord refuses stops the queue with no verdict posted ahead of it; once discarded, the verdicts go
out beneath none, and the outcome says so. It posts the banner `ImageDrawing.draw_banner` draws, or the
words where none is drawn, and a refusal of Discord's stops the queue naming it. Its `record` saves the
banner row, so the sanctions that follow read the heading back from its row and a stop and a restart
between a verdict and a sanction post no second one. A try that posted and failed to save the row
left the heading standing, kept as every other post keeps its message, which the next try removes
first from `ctx.kept`. **The
sanction cards' own heading is the same job** (owner, 2026-10-06, "Yes, it stops too"): where
the round's banner does not stand last in its verdicts channel, whether no penalty was applied or
another round's banner was posted since, the first `apply_sanction` that applies plans one ahead
of its card (`_sanction_heading_on`), which stops the queue as the verdicts' does and, once
discarded, leaves the cards beneath none. A points amendment, a `/attendance sync` and a
mid-season penalty change all head their cards so. Nothing here posts a heading that cannot
fail.

**A verdict is a job for each record** (`announce_verdict`), its `record` saving every message it
was announced in, and the channel, with the job's mark. A try that posted and failed to save them,
or that could not take down what it had sent of a longer verdict, left messages standing, which the
next try removes first from `ctx.kept`; a sanction's card does the same.

**The appeals prompt is a job** (`post_appeals_prompt`), planned after the verdicts: it opens the
appeals stage in the round's submission channel, and its `record` saves the prompt's id on the
channel's row, so that a restart or a Discard knows which prompt stands. A try that posted and
failed to save its id left the message standing, which the next try removes first from `ctx.kept`.

**Attendance is the hook's** (`results/services/module/attendance_hook.py`), which does nothing while
attendance is off, so no job of attendance's here asks the switch. The one job of results' own
that serves attendance alone, the heading over the sanction cards, asks it of the hook
(`enabled`) and is dropped while attendance is off, and an `apply_sanction` the hook answers with
None, which it gives only while attendance is off, plans no heading. The sheet is a job
(`attendance_sheet`) that raises where it could not post, in place of the old retry queue; a sheet
that stops the queue holds the sanctions behind it until it is retried or discarded, which delays
them and never skips them.

**Each sanction is jobs of its own** (#439, slice 8, Part C). `plan_sanctions` reads the drivers
owed one and plans, for each, `check_sanction` (an autoreserve's only: the Reserve team's capacity
guards read templates off the loop, which a save cannot), `apply_sanction`, which is a **save** on
the queue's own connection, and `announce_sanction`, and, where any was owed, `refresh_lineup` and
the sheet again for this division and for each division a sack reached. The save writes the
sanction and its audit with the cards' heading worked out on the same connection, so a fault rolls
the lot back and the sanction is still owed on Retry; it plans `sanction_roles` ahead of the card,
the change of the driver's roles as a job of its own, which stops the queue where Discord refuses
a role or cannot fetch the member, with the sanction saved and the card waiting. Once discarded,
the card still posts and the log names the roles to change by hand. `sanction_roles` is due
whatever attendance's switch says: a sanction saved is owed its roles. A check or a save that does
not apply (a division with no reserve team) stops the queue until it is retried or discarded. A
`check_sanction` and an `apply_sanction` are due only while the driver is still owed the
sanction, and the save not after its check was discarded, so a retry applies only what is owed
and a driver `/attendance sync` sanctioned meanwhile is not sanctioned twice; its announcement,
the lineup and the later sheets are due only where a sanction was applied by one of these jobs.
The sync command is named only once a check or a save is discarded: the hint the hook gives for it
is worked out when the sanctions are planned and carried in each job's payload, and a failure
keeps it on the job's result, which the discard keeps. A `plan_sanctions` a league admin
discards is named, with the sync command, as a run of the sanctions that could not begin
[ATT-SAN-049].
"""
from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import discord

from leaguebot.core.models.fault_source import FaultWords
from leaguebot.core.services.modules.image_drawing import why_not_drawn
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.framework.utils.interaction_errors import UPLOAD_FAULTS
from leaguebot.framework.utils.log_lines import (
    PictureLines,
    framed_picture_lines,
    unposted_picture_lines,
)
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    GuildUnavailable,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    drawn_kept,
    DRAWN_KEYS,
    PictureMissed,
    TextOutcome,
)
from leaguebot.core.services.drivers import lineup_posting
from leaguebot.framework.services.posting import standing_posts
from leaguebot.core.services.seasons import season_service
from leaguebot.framework.services.posting.notice_handler import delete_notice, send_notice
from leaguebot.framework.services.posting.output_router import OutputRouter
from leaguebot.framework.services.queue.change_queue import ChangeQueue
from leaguebot.framework.services.queue.change_types import OutcomeContext, Step, StepContext
from leaguebot.framework.utils.channels import channel_gone
from leaguebot.image.models import verdict_banner_drawing
from leaguebot.results.services.review import verdict_announcement_service as vas
from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
from leaguebot.results.services.review.review_state import ReadServerConfig
from leaguebot.results.services.review.review_message_parts import ids_as_text, parts_of
from leaguebot.results.services.review.review_prompts import _build_penalty_review_state, send_appeals_prompt
from leaguebot.results.services.publishing.results_post_service import amend_again_line
from leaguebot.results.services.review.review_posting import (
    _AMEND, _channel, _deletes, _league_guild,
)
from leaguebot.results.stores import submission_store, verdict_store

if TYPE_CHECKING:
    from leaguebot.image.services.render.image_drawing import ImageDrawing

log = logging.getLogger(__name__)

POST_APPEALS_PROMPT = "post_appeals_prompt"
ANNOUNCE_HEADING = "announce_heading"
ANNOUNCE_VERDICT = "announce_verdict"
ATTENDANCE_SHEET = "attendance_sheet"
PLAN_SANCTIONS = "plan_sanctions"
CHECK_SANCTION = "check_sanction"
APPLY_SANCTION = "apply_sanction"
SANCTION_ROLES = "sanction_roles"
ANNOUNCE_SANCTION = "announce_sanction"
REFRESH_LINEUP = "refresh_lineup"

_SYNC = "Run `/attendance sync` to finish it."

#: The heading over a batch of verdicts notifies nobody: it names a season, a division and a round.
_NO_MENTIONS = discord.AllowedMentions.none()

#: What an `announce_heading` payload carries where it heads a round's sanction cards and no
#: verdict, so that its job and a Discard of it name what it heads.
_OVER_SANCTIONS = "sanctions"
#: The payload key, on the jobs that plan, apply and announce a sanction and on the heading over
#: its cards, that a card is headed by a banner of its own whatever banner stands, as in a round
#: amendment's rebuild (`plan_attendance`).
_OWN_HEADING = "own_heading"
#: The payload key, on the sheet's job and on the jobs of the sanctions, that the season is pending
#: completion, where a discarded job's hint names the amendment and not `/attendance sync`.
_PENDING = "pending_completion"
#: The payload key, beside `_PENDING`, holding the number of the round the hint's amend command
#: names: the round the change concerns, or, on a sheet a sack posts again in another division,
#: that division's latest scored round. A payload without it names the bare command.
_SUBJECT_NUMBER = "subject_round_number"


def verdict_steps(
    now: Callable[[], datetime],
    attendance: AttendanceAfterReview,
    drawing: ImageDrawing,
    driver_names_read: AwaitedHook | None = None,
) -> dict[str, Step]:
    """The jobs of this module, keyed by their names, for a change type's `steps`. *now* is the
    queue's clock, which stamps the heading's record, the lineup's audit and a sanction's;
    *attendance* the hook the builder handed the change type, which the jobs use and never look
    up on the bot, and *drawing* the image module's, which draws the verdicts' pictures. *driver_names_read*
    is the hook signup answers how a driver is named, which a picture names its driver through."""

    names = driver_names_read if driver_names_read is not None else AwaitedHook()

    def bound(fn: Any) -> Any:
        async def run(ctx: StepContext) -> Any:
            return await fn(ctx, attendance)

        return run


    def with_drawing(fn: Any) -> Any:
        async def run(ctx: StepContext) -> Any:
            return await fn(ctx, drawing)

        return run

    def with_drawing_and_names(fn: Any) -> Any:
        async def run(ctx: StepContext) -> Any:
            return await fn(ctx, drawing, names)

        return run

    def bound_save(fn: Any) -> Any:
        async def run(db: Any, ctx: StepContext) -> Any:
            return await fn(db, ctx, attendance, now())

        return run

    async def record_heading(db: Any, ctx: StepContext, result: StepResult) -> None:
        await verdict_store.record_banner(
            db, int(ctx.step_payload["round_id"]), result.result["channel_id"],
            int(result.result["new"]), now(),
        )

    async def record_verdict(db: Any, ctx: StepContext, result: StepResult) -> None:
        payload = ctx.step_payload
        await verdict_store.record_announcement(
            db, payload["table"], int(payload["record"]["id"]),
            [int(each) for each in result.result["new"]], result.result["channel_id"],
        )

    async def record_lineup(db: Any, ctx: StepContext, result: StepResult) -> None:
        await lineup_posting.record_lineup_on(db, ctx, result, now=now())

    async def record_card(db: Any, ctx: StepContext, result: StepResult) -> None:
        # The banner the card stands beneath is noted as heading a sanction card, in the save that
        # marks the card posted: a replay of the round's verdicts then keeps it (#345). Where this
        # change's heading over the sanctions was discarded the card stands beneath no banner of
        # the round, and none is noted.
        payload = ctx.step_payload
        round_id = int(payload.get("heading_round_id", payload["round_id"]))
        if any(
            view.name == ANNOUNCE_HEADING and _discarded(view)
            and view.payload.get("over") == _OVER_SANCTIONS
            and int(view.payload.get("round_id", 0)) == round_id
            for view in ctx.steps
        ):
            return
        banners = await vas._banners_of_on(db, round_id)
        if banners:
            await verdict_store.mark_banner_over_sanction(db, banners[-1][1])

    async def record_sheet(db: Any, ctx: StepContext, result: StepResult) -> None:
        await attendance.record_sheet_on(
            db, int(ctx.step_payload["division_id"]), result.result
        )

    return {
        ANNOUNCE_HEADING: Step(
            ANNOUNCE_HEADING, StepKind.ACT, with_drawing(_announce_heading),
            still_due=bound(_heading_still_due), describe=_describe_heading,
            record=record_heading,
        ),
        ANNOUNCE_VERDICT: Step(
            ANNOUNCE_VERDICT, StepKind.ACT, with_drawing_and_names(_announce_verdict),
            describe=_describe_verdict,
            record=record_verdict,
        ),
        ATTENDANCE_SHEET: Step(
            ATTENDANCE_SHEET, StepKind.ACT, bound(_attendance_sheet), still_due=_after_a_sanction,
            describe=_describe_sheet, record=record_sheet,
        ),
        PLAN_SANCTIONS: Step(
            PLAN_SANCTIONS, StepKind.ACT, bound(_plan_sanctions), describe=_describe_plan,
        ),
        CHECK_SANCTION: Step(
            CHECK_SANCTION, StepKind.ACT, bound(_check_sanction), still_due=bound(_still_owed),
            describe=_describe_check,
        ),
        APPLY_SANCTION: Step(
            APPLY_SANCTION, StepKind.SAVE, bound_save(_apply_sanction),
            still_due=bound(_apply_due), describe=_describe_apply,
        ),
        SANCTION_ROLES: Step(
            SANCTION_ROLES, StepKind.ACT, bound(_sanction_roles), describe=_describe_roles,
        ),
        ANNOUNCE_SANCTION: Step(
            ANNOUNCE_SANCTION, StepKind.ACT, bound(_announce_sanction), still_due=_was_applied,
            describe=_describe_announce, record=record_card,
        ),
        REFRESH_LINEUP: Step(
            REFRESH_LINEUP, StepKind.ACT, bound(_refresh_lineup), still_due=_after_a_sanction,
            describe=_describe_lineup, record=record_lineup,
        ),
    }


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def plan_verdicts(
    round_id: int, round_number: int, table: str, records: list[dict[str, Any]]
) -> list[PlannedStep]:
    """The heading over round *round_id*'s verdicts and one verdict for each of *records*, rows
    of *table* (``penalty_records`` or ``appeal_records``); nothing where there are none, since a
    heading is posted only where a verdict follows it."""
    if not records:
        return []
    return [
        PlannedStep(ANNOUNCE_HEADING, {"round_id": round_id, "round_number": round_number}),
        *(
            PlannedStep(ANNOUNCE_VERDICT, {
                "round_id": round_id, "round_number": round_number, "table": table,
                "record": record,
            })
            for record in records
        ),
    ]


def plan_round_verdicts(
    round_id: int, round_number: int, penalties: list[dict[str, Any]],
    appeals: list[dict[str, Any]],
) -> list[PlannedStep]:
    """One heading over round *round_id*'s verdicts, then one verdict for each of its *penalties*
    (reports) and then each of its *appeals*: the run an amendment's rebuild announces again. A
    round with neither plans nothing."""
    if not penalties and not appeals:
        return []
    return [
        *plan_verdicts(round_id, round_number, "penalty_records", penalties),
        *plan_verdicts(round_id, round_number, "appeal_records", appeals)[
            1 if penalties else 0:
        ],
    ]


def plan_attendance(
    round_id: int, division_id: int, division_name: str, *, heading_round_id: int | None = None,
    own_heading: bool = False, subject_round_id: int | None = None,
    pending_completion: bool = False, subject_round_number: int | None = None,
) -> list[PlannedStep]:
    """The division's attendance sheet as at *round_id*, then the job that plans the sanctions the
    round's attendance owes. Callers pass the latest round the totals were carried to, which is
    where a sheet is drawn and a threshold read (decided with #238).

    *heading_round_id* is the round whose verdicts the sanction cards stand beneath, which is the
    round approved and not the latest one the cascade reached: the cards are headed by that
    round's banner, read back from its row, or by a heading of their own posted for that round
    where it has none, and a later round's banner would head them wrongly.
    It defaults to *round_id*, which is right where the two are the same round.

    *subject_round_id* is the round the change concerns, the one it records or corrects, which
    attendance judges the sanctions from (`AttendanceAfterReview.sanction_candidates`): none are
    owed where it is the division's last round. It defaults to *round_id*, the latest round,
    which is right for a change that concerns whatever round is the latest (a points amendment).
    The sanctions are still recorded at *round_id*, and a discarded one's sync command names the
    subject, the round at which a sync applies what is owed.

    *pending_completion* is whether the season is pending completion, where `/attendance sync` is
    refused: a job of the plan that is discarded then names re-running the round's amendment, as a
    discarded repost does, and never the sync (`_sync_hint`); *subject_round_number*, the subject's
    number, completes the amend command it names.

    *own_heading* is the round amendment's rule for the banner, which no other caller keeps: the
    rebuild reposts the verdicts of every round it covers under banners of its own, and a card
    falling due at a round it posted none for takes a heading of its own, even where an old banner
    stands over that round, for the old one belongs to the earlier card it heads and a card
    beneath it would read as the earlier round's. Every other caller heads its cards by the
    round's banner where it stands last in the division's verdicts channel, and plans a heading
    where it does not (`_sanction_heading_on`)."""
    sanctions: dict[str, Any] = {
        "round_id": round_id, "division_id": division_id, "division": division_name,
        "heading_round_id": round_id if heading_round_id is None else heading_round_id,
        "subject_round_id": round_id if subject_round_id is None else subject_round_id,
    }
    sheet: dict[str, Any] = {
        "round_id": round_id, "division_id": division_id, "division": division_name,
        "sanctioned": [], "after_sanctions": False,
    }
    if own_heading:
        sanctions[_OWN_HEADING] = True
    if pending_completion:
        sanctions[_PENDING] = sheet[_PENDING] = True
        if subject_round_number is not None:
            sanctions[_SUBJECT_NUMBER] = sheet[_SUBJECT_NUMBER] = subject_round_number
    return [
        PlannedStep(ATTENDANCE_SHEET, sheet),
        PlannedStep(PLAN_SANCTIONS, sanctions),
    ]


# ---------------------------------------------------------------------------
# What the outcome says of a job discarded
# ---------------------------------------------------------------------------


def _discarded(view: Any) -> bool:
    return "discarded" in (view.result or {})


def _amend_hint(payload: dict[str, Any]) -> str:
    """The line naming amending the round again, with the division and the round the change
    concerns where the job's *payload* holds them."""
    command = _AMEND
    if "division" in payload and _SUBJECT_NUMBER in payload:
        command += f" division_name:{payload['division']} round_number:{payload[_SUBJECT_NUMBER]}"
    return amend_again_line(command)


def _hint(view: Any) -> str:
    """How the manager finishes a discarded job: the line its failure kept, else, for a job whose
    save failed, the amendment while the season is pending completion and the sync otherwise."""
    kept = (view.result or {}).get("hint")
    if kept:
        return str(kept)
    return _amend_hint(view.payload) if view.payload.get(_PENDING) else _SYNC


def _sanction_name(candidate: dict[str, Any]) -> str:
    return "autosack" if candidate["sanction"] == "AUTOSACK" else "autoreserve"


def _role_mentions(role_ids: list[int]) -> str:
    """The roles as mentions a log line shows without pinging them: ``<@&a>, <@&b> and <@&c>``."""
    mentions = [f"<@&{role_id}>" for role_id in role_ids]
    if len(mentions) <= 1:
        return "".join(mentions)
    return f"{', '.join(mentions[:-1])} and {mentions[-1]}"


def _roles_not_changed(candidate: dict[str, Any], roles: dict[str, Any]) -> str:
    """What a league admin is told where a saved sanction's role change was discarded: the roles
    to take or give by hand, named as role mentions."""
    revoke, grant = list(roles.get("revoke", [])), list(roles.get("grant", []))
    driver = f"<@{candidate['driver_user_id']}>"
    if candidate["sanction"] == "AUTOSACK":
        return (
            f"⚠️ The autosack of {driver} was applied but their roles were not taken back. "
            f"Take {_role_mentions(revoke)} from them by hand."
        )
    by_hand = []
    if revoke:
        by_hand.append(f"take {_role_mentions(revoke)} from them")
    if grant:
        by_hand.append(f"give them {_role_mentions(grant)}")
    return (
        f"⚠️ The autoreserve of {driver} was applied but their roles were not changed. "
        f"{' and '.join(by_hand).capitalize()} by hand."
    )


def _unrecorded(posted: str, links: tuple[str, ...], then: str) -> str:
    """The line for a discarded job that left messages standing: *posted* says what was posted,
    each of *links* is named for deletion by hand, and *then* ends the line with what follows."""
    stands, it = ("It still stands", "it") if len(links) == 1 else ("They still stand", "them")
    return (
        f"⚠️ {posted}, but the bot has no record of the post. {stands} ({', '.join(links)}): "
        f"delete {it} by hand{then}"
    )


def not_done(ctx: OutcomeContext) -> list[str]:
    """One line for each job of this module a league admin discarded, in the order the jobs stood:
    what was not done, and what the manager does about it where there is something to do."""
    lines: list[str] = []
    for view in ctx.steps:
        if not _discarded(view):
            continue
        payload = view.payload
        standing = view.left_standing
        if view.name == ANNOUNCE_HEADING:
            over_sanctions = payload.get("over") == _OVER_SANCTIONS
            heading = (
                f"The heading over round {payload.get('round_number', '?')}'s "
                f"{'attendance sanctions' if over_sanctions else 'verdicts'}"
            )
            beneath = "their cards" if over_sanctions else "the verdicts"
            lines.append(
                _unrecorded(f"{heading} was posted", standing, ".") if standing
                else f"⚠️ {heading} was not posted: {beneath} stand beneath none."
            )
        elif view.name == ANNOUNCE_VERDICT:
            record = payload["record"]
            kind = "appeal" if payload["table"] == "appeal_records" else "penalty"
            verdict = f"The {kind} verdict for <@{record['driver_user_id']}>"
            lines.append(
                _unrecorded(
                    f"{verdict} was posted, in whole or in part", standing,
                    ", then post it in the verdicts channel yourself.",
                ) if standing
                else f"⚠️ {verdict} was not announced. Post it in the verdicts channel yourself."
            )
        elif view.name == POST_APPEALS_PROMPT:
            lines.append(
                "⚠️ The appeals review prompt was not posted. It is being posted again."
            )
        elif view.name == ATTENDANCE_SHEET:
            sheet = f"The attendance sheet of {payload.get('division', 'the division')}"
            lines.append(
                _unrecorded(
                    f"{sheet} was posted, in whole or in part", standing, f". {_hint(view)}"
                ) if standing
                else f"⚠️ {sheet} was not posted. {_hint(view)}"
            )
        elif view.name == PLAN_SANCTIONS:
            lines.append(
                f"⚠️ The attendance sanctions of {payload.get('division', 'the division')} were "
                f"not worked out, so none was applied. {_hint(view)}"
            )
        elif view.name in (CHECK_SANCTION, APPLY_SANCTION):
            candidate = payload["candidate"]
            lines.append(
                f"⚠️ The {_sanction_name(candidate)} of <@{candidate['driver_user_id']}> was not "
                f"applied. {_hint(view)}"
            )
        elif view.name == SANCTION_ROLES:
            candidate = payload["candidate"]
            lines.append(_roles_not_changed(candidate, payload["roles"]))
        elif view.name == ANNOUNCE_SANCTION:
            candidate = payload["candidate"]
            applied = (
                f"The {_sanction_name(candidate)} of <@{candidate['driver_user_id']}> was applied"
            )
            lines.append(
                _unrecorded(
                    f"{applied}. Its card was posted, in whole or in part", standing,
                    ", then post it in the verdicts channel yourself.",
                ) if standing
                else f"⚠️ {applied} but not announced. Post its card in the verdicts channel "
                "yourself."
            )
        elif view.name == REFRESH_LINEUP:
            lineup = f"The lineup of {payload.get('division', 'the division')}"
            later = "It is posted with the next change to that division's drivers."
            lines.append(
                _unrecorded(f"{lineup} was posted, in whole or in part", standing, f". {later}")
                if standing
                else f"⚠️ {lineup} was not posted. {later}"
            )
    return lines


# ---------------------------------------------------------------------------
# What a job reads when it runs
# ---------------------------------------------------------------------------


async def _failed(
    hook: AttendanceAfterReview, division_id: int, round_id: int, error: Exception,
    payload: dict[str, Any],
) -> Exception:
    """*error* as the failure a job stops the queue with, carrying on its kept result the line
    telling the manager how to finish the job should it be discarded. A fault in the bot's own
    reach of the league's server stands as it is."""
    if isinstance(error, GuildUnavailable):
        return error
    return _failure(error, await _sync_hint(hook, division_id, round_id, payload))


async def _sync_hint(
    hook: AttendanceAfterReview, division_id: int, round_id: int, payload: dict[str, Any]
) -> str:
    """The hook's line telling the manager how to finish a sanction, or the plain one where
    the database cannot be read for the division's and the round's names: the hint is a courtesy
    to the failure it rides on. Any other fault is a defect and is raised.

    While the season is pending completion (the job's *payload* says so), where `/attendance sync`
    is refused, the line names amending the round again, as a discarded repost's does, with the
    division and the round the change concerns where the payload holds them."""
    if payload.get(_PENDING):
        return _amend_hint(payload)
    try:
        return await hook.sync_hint(division_id, round_id)
    except sqlite3.Error:
        log.exception("could not form the attendance sync hint for division %s", division_id)
        return _SYNC


def _failure(error: Exception, hint: str) -> Exception:
    """*error* as the failure a job stops the queue with, carrying *hint* on its kept result.

    A failure already worded that was raised from a fault keeps that fault as its cause, so that
    the stop notice names its kind and never the fault's own words."""
    if isinstance(error, GuildUnavailable):
        return error
    kept = {**(getattr(error, "result", None) or {}), "hint": hint}
    failure = StepFailedOnDiscord(str(error) or type(error).__name__, result=kept)
    # An unexpected fault stays the cause, which the stop notice names by its type. A failure
    # already worded is not wrapped, so the notice carries its reason, what to repair, unless it
    # has a cause of its own.
    cause = error.__cause__ if isinstance(error, StepFailedOnDiscord) else error
    if cause is not None:
        failure.__cause__ = cause
    return failure


async def _channel_of(ctx: StepContext, round_id: int) -> tuple[Any, dict[str, Any]]:
    """The round's verdicts channel and its context, or the failure naming what to repair."""
    context = await vas._get_announcement_context(ctx.db_path, round_id)
    if not context:
        raise StepFailedOnDiscord(f"round {round_id} could not be read")
    raw = context.get("penalty_channel_id")
    if raw is None:
        raise StepFailedOnDiscord(f"{context['division_name']} has no verdicts channel set")
    channel = ctx.bot.get_channel(int(raw))
    if channel is None:
        raise StepFailedOnDiscord(
            f"{context['division_name']}'s verdicts channel (id {int(raw)}) is not in the server"
        )
    return channel, context


# ---------------------------------------------------------------------------
# The appeals prompt
# ---------------------------------------------------------------------------


def appeals_prompt_step(
    queue: ChangeQueue, server_config: ReadServerConfig, router: OutputRouter,
    attendance: AttendanceAfterReview,
) -> Step:
    """The `post_appeals_prompt` job on its own, for a change type whose whole business is the
    prompt (`results.appeals.open`) as well as for those that open the appeals stage after their
    verdicts. It is planned with a payload naming the ``round_id`` and ``division_id``. *queue* is the
    queue the prompt's buttons ask their changes of and *server_config* reads the configuration
    their tier check reads, *router* the output router the presses are logged through and
    *attendance* attendance's share of the review, which the prompt's state carries."""

    async def post(ctx: StepContext) -> StepResult:
        return await _post_appeals_prompt(ctx, queue, server_config, router, attendance)

    async def record(db: Any, ctx: StepContext, result: StepResult) -> None:
        if result.result.get("channel_deleted"):
            return
        await submission_store.record_appeals_prompt(
            db, int(ctx.step_payload["round_id"]), int(result.result["message_id"]),
            ids_as_text(parts_of(result.result)),
        )

    return Step(
        POST_APPEALS_PROMPT, StepKind.ACT, post,
        describe=_describe_appeals_prompt, record=record,
    )


async def _submission_channel_id(db_path: str, round_id: int) -> int | None:
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT channel_id FROM round_submission_channels WHERE round_id = ?",
                (round_id,),
            )
        ).fetchone()
    return None if row is None or row["channel_id"] is None else int(row["channel_id"])


async def _describe_appeals_prompt(ctx: StepContext) -> str:
    channel_id = await _submission_channel_id(ctx.db_path, int(ctx.step_payload["round_id"]))
    where = "" if channel_id is None else f" in <#{channel_id}>"
    return f"posting the appeals review prompt{where}"


async def _post_appeals_prompt(
    ctx: StepContext, queue: ChangeQueue, server_config: ReadServerConfig, router: OutputRouter,
    attendance: AttendanceAfterReview,
) -> StepResult:
    """Open the appeals stage in the channel the report stage ran in. Raises where it cannot.

    Where that channel is gone from the server it posts nothing and completes with
    ``channel_deleted``, for the change to ask for its replacement [RES-REV-024]."""
    payload = ctx.step_payload
    round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
    channel_id = await _submission_channel_id(ctx.db_path, round_id)
    if channel_id is None:
        raise LookupError(f"round {round_id} has no submission channel to post the prompt in")
    guild = await _league_guild(ctx.bot)
    if channel_gone(guild, channel_id):
        return StepResult(result={"channel_deleted": True, "channel_id": channel_id})
    channel = _channel(guild, channel_id, "submission")
    # The prompt a try posted and failed to save the ids of, or what a post refused part-way
    # could not take down.
    await standing_posts.remove_kept(ctx.bot, ctx.kept)
    state = await _build_penalty_review_state(
        ctx.bot, queue, server_config, router, attendance, round_id, division_id, channel.id
    )
    parts = await send_appeals_prompt(ctx.bot, channel, state)
    return StepResult(result={
        "message_id": parts[-1], "message_ids": parts, "new": parts, "channel_id": channel.id,
    })


# ---------------------------------------------------------------------------
# The heading and the verdicts
# ---------------------------------------------------------------------------


async def _describe_heading(ctx: StepContext) -> str:
    context = await vas._get_announcement_context(ctx.db_path, int(ctx.step_payload["round_id"]))
    raw = context.get("penalty_channel_id") if context else None
    where = "" if raw is None else f" in <#{raw}>"
    over = (
        "attendance sanctions" if ctx.step_payload.get("over") == _OVER_SANCTIONS else "verdicts"
    )
    return (
        f"posting the heading over round {ctx.step_payload.get('round_number', '?')}'s "
        f"{over}{where}"
    )


async def _heading_still_due(ctx: StepContext, hook: AttendanceAfterReview) -> bool:
    """A heading over the verdicts is always due. One over a round's sanction cards is due only
    while attendance is on and no heading stands over the round: the cards are attendance's, and
    the hook posts none once it is off, so a heading tried after attendance was turned off (on a
    Retry, the switch not being a change the queue carries) would stand over no card; and the
    cards go beneath the round's banner where it stands last in its verdicts channel, so a
    heading planned while another round's banner stood below it is dropped where that banner has
    since gone and the round's stands last again. A round amendment's heading is due whatever
    banner stands (`plan_attendance`, *own_heading*). The switch is asked of the hook, never
    read here."""
    if ctx.step_payload.get("over") != _OVER_SANCTIONS:
        return True
    if not await hook.enabled():
        return False
    if ctx.step_payload.get(_OWN_HEADING):
        return True
    return not await vas._round_banner_stands_last(
        ctx.db_path, int(ctx.step_payload["round_id"])
    )


async def _announce_heading(ctx: StepContext, drawing: ImageDrawing) -> StepResult:
    round_id = int(ctx.step_payload["round_id"])
    channel, context = await _channel_of(ctx, round_id)
    # The heading a try posted and failed to record. It comes down as the notice it is, and a
    # removal Discord refuses stops the queue again, keeping what the picture said when it was
    # drawn for the try that posts to hand back.
    try:
        await standing_posts.remove_kept(ctx.bot, ctx.kept, delete=delete_notice)
    except StepFailedOnDiscord as stop:
        raise drawn_kept(ctx.kept).carried_by(stop) from stop.__cause__
    heading = verdict_banner_drawing.resolve_drawing(
        season_number=context.get("season_number"),
        division_name=context["division_name"],
        division_tier=context.get("division_tier"),
        round_number=context["round_number"],
        race_name=context.get("race_name"),
        country_name=context.get("country_name"),
        mystery=bool(context.get("mystery")),
    )
    # The picture is drawn on the first try alone, a retry heading the batch in words
    # [ARC-PST-013, RES-VER-010]; what it said is kept with every stop that follows, so that the try
    # which posts hands it back with its own.
    drawn = framed_picture_lines(ctx.named, ctx.what, (), kept=ctx.kept, label="verdict banner")
    attachment = None
    if ctx.tries == 0:
        attachment, banner = await drawing.draw_banner(heading)
        said = vas.banner_lines(banner)
        # A line marked with its fault (`FaultWords`) is why there is no picture.
        drawn = framed_picture_lines(
            ctx.named, ctx.what, said, kept=ctx.kept, label="verdict banner"
        ).missing_from(
            [
                PictureMissed(
                    "verdict banner",
                    why_not_drawn(line.reason, line.source, template="verdict banner"),
                    TextOutcome.NEXT, index,
                )
                for index, line in enumerate(banner) if isinstance(line, FaultWords)
            ],
            said,
        )
    try:
        if attachment is None:
            text: str | None = verdict_banner_drawing.heading_text(heading)
            parts: dict[str, Any] = {}
        else:
            text, parts = None, {"file": attachment}  # a drawn banner's message carries no text
        try:
            message = (await send_notice(channel, text, mentions=_NO_MENTIONS, **parts))[-1]
        except UPLOAD_FAULTS as refused:
            drawn = (
                drawn.text_failed(refused) if attachment is None
                else drawn.missing(PictureMissed("verdict banner", None, TextOutcome.NEXT))
            )
            raise drawn.carried_by(StepFailedOnDiscord(
                "the heading over the verdicts could not be posted: "
                f"{str(refused) or type(refused).__name__}"
            )) from refused
    finally:
        drawing.discard_attachment(attachment)
    if attachment is None:
        drawn = drawn.text_now(TextOutcome.SENT)
    return StepResult(
        result={"new": message.id, "channel_id": channel.id, **drawn.result()},
        lines=drawn.lines, linked=drawn.linked, drawn=drawn.drawn(),
    )


async def _describe_verdict(ctx: StepContext) -> str:
    payload = ctx.step_payload
    context = await vas._get_announcement_context(ctx.db_path, int(payload["round_id"]))
    raw = context.get("penalty_channel_id") if context else None
    where = "" if raw is None else f" in <#{raw}>"
    kind = "appeal" if payload["table"] == "appeal_records" else "penalty"
    return f"announcing the {kind} verdict for <@{payload['record']['driver_user_id']}>{where}"


def _verdict_lines(
    ctx: StepContext, fallback: Any, missed: tuple[PictureMissed, ...] = ()
) -> PictureLines:
    """What a verdict or sanction job writes: the lines its earlier tries kept, then what its
    picture said as *fallback* words it for the job's own member and change (`None` where there is
    nothing to say), the notice block framed with them, and *missed*, the picture never posted,
    its line among those *fallback* words."""
    said = () if fallback is None else fallback(ctx.named, ctx.what)
    return framed_picture_lines(
        ctx.named, ctx.what, said, kept=ctx.kept, label="verdict",
    ).missing_from(missed, said)


def _carrying_verdict_lines(ctx: StepContext, stop: StepFailedOnDiscord) -> StepFailedOnDiscord:
    """*stop*, a refused verdict or sanction card, with what its picture said kept on it beside
    the lines of the tries before: a picture is drawn on the first try alone, so what it said, and
    why it went out as text where it was not drawn, must go with the stop for the try that posts
    to hand back, never lost with a post Discord refused."""
    pictured = _verdict_lines(
        ctx, getattr(stop, vas.FALLBACK_ATTRIBUTE, None),
        getattr(stop, vas.MISSED_ATTRIBUTE, ()),
    )
    if getattr(stop, vas.TEXT_FAILED_ATTRIBUTE, False):
        cause = stop.__cause__
        assert cause is not None, "a refused send is raised from its fault"
        pictured = pictured.text_failed(cause)
    return pictured.carried_by(stop)


async def _announce_verdict(
    ctx: StepContext, drawing: ImageDrawing, driver_names_read: AwaitedHook
) -> StepResult:
    payload = ctx.step_payload
    round_id = int(payload["round_id"])
    channel, _context = await _channel_of(ctx, round_id)
    # What the picture said when it was drawn, on the first try, is kept with every stop that
    # follows, so that the try which posts hands it back with its own.
    try:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        announced = await vas.announce_verdict(
            ctx.bot, driver_names_read, ctx.db_path, round_id, payload["table"],
            payload["record"], drawing=drawing, as_text=ctx.tries > 0,
        )
    except StepFailedOnDiscord as stop:
        raise _carrying_verdict_lines(ctx, stop) from stop.__cause__
    drawn = _verdict_lines(ctx, announced.fallback, announced.missed).text_now(TextOutcome.SENT)
    return StepResult(
        result={
            "new": announced.message_ids, "channel_id": announced.channel_id,
            **drawn.result(),
        },
        lines=drawn.lines, linked=drawn.linked, drawn=drawn.drawn(),
    )


# ---------------------------------------------------------------------------
# The attendance sheet and the sanctions
# ---------------------------------------------------------------------------


def _applied(ctx: StepContext) -> list[dict[str, Any]]:
    """The sanctions this change's jobs applied: each `apply_sanction` job that ran to the end,
    neither dropped nor discarded."""
    return [
        view.payload["candidate"]
        for view in ctx.steps
        if view.name == APPLY_SANCTION and view.done
        and not (view.result or {}).get("dropped") and not _discarded(view)
    ]


async def _after_a_sanction(ctx: StepContext) -> bool:
    """The lineup and the sheets drawn after the sanctions are due only where a sanction was
    applied; the sheet the approval posts first is not one of them."""
    if ctx.step_name == ATTENDANCE_SHEET and not ctx.step_payload.get("after_sanctions"):
        return True
    applied = {int(candidate["driver_profile_id"]) for candidate in _applied(ctx)}
    if ctx.step_name != ATTENDANCE_SHEET and "sanctioned" not in ctx.step_payload:
        return bool(applied)
    # A sheet, and the lineup of another division, are redrawn for the drivers they mark: a sacked
    # driver's other division is redrawn only where that driver's own sack applied, as
    # the sync's change has it.
    return bool(applied & {int(p) for p in ctx.step_payload.get("sanctioned", [])})


async def _describe_sheet(ctx: StepContext) -> str:
    return f"posting the attendance sheet of {ctx.step_payload.get('division', 'the division')}"


async def _attendance_sheet(ctx: StepContext, hook: AttendanceAfterReview) -> StepResult:
    payload = ctx.step_payload
    # What the sheet's picture said when it was drawn, on the first try, is kept with every stop
    # that follows, so that the try which posts hands it back with its own: each notice block is
    # opened with the member and the change here, before the stop keeps it (`framed_picture_lines`).
    try:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
    except StepFailedOnDiscord as stop:
        raise _sheet_pictures(ctx).carried_by(stop) from stop.__cause__
    try:
        result = await hook.post_sheet(
            int(payload["round_id"]), int(payload["division_id"]),
            as_text=ctx.tries > 0,
        )
    except Exception as error:
        if isinstance(error, StepFailedOnDiscord):
            new = drawn_kept(error.result)
            pictured = _sheet_pictures(ctx, new.lines)
            # Where a send failed, what an earlier try kept of a picture never posted is told
            # that its text did.
            if isinstance(error.__cause__, UPLOAD_FAULTS):
                pictured = pictured.text_failed(error.__cause__)
            error = pictured.missing_from(new.missed, new.lines).carried_by(error)
        raise await _failed(
            hook, int(payload["division_id"]), int(payload["round_id"]), error, payload
        )
    # A sheet drawn without part of its graphic hands back each fault as a line of its job, for
    # the log channel, as the sheets attendance posts itself do.
    result = result or {}
    faults = tuple(result.get("faults") or ())
    if result.get("new") is None:
        # Nothing was posted (a round since cancelled): the log is owed only what nothing has
        # told of an earlier try's picture.
        drawn = unposted_picture_lines(ctx.named, ctx.what, ctx.kept)
    else:
        # A picture never posted has had its text sent.
        drawn = _sheet_pictures(ctx, faults).missing_from(
            drawn_kept(result).missed, faults
        ).text_now(TextOutcome.SENT)
    posted = {
        **{
            key: value for key, value in result.items()
            if key != "faults" and key not in DRAWN_KEYS
        },
        **drawn.result(),
    }
    if result.get("new") is None:
        return StepResult(
            result=posted, lines=drawn.lines, linked=drawn.linked, drawn=drawn.drawn()
        )
    # A sheet too long for one message stands in several, and one job takes down every message
    # of the one replaced.
    gone = (
        [int(each) for each in result.get("old") or () if int(each) not in result["new"]]
        if result.get("takes_slot") else []
    )
    then = (
        _deletes(
            standing_posts.posted_in(result.get("old_channel_id"), int(result["channel_id"])),
            gone, "attendance sheet",
        )
        if gone else ()
    )
    return StepResult(
        result=posted, then=then, lines=drawn.lines, linked=drawn.linked, drawn=drawn.drawn()
    )


def _sheet_pictures(ctx: StepContext, lines: tuple[str, ...] = ()) -> PictureLines:
    """The lines an attendance sheet job hands back: those an earlier try kept on its stop, then
    *lines*, the sheet's own, each picture's notices opened with the member and the change."""
    return framed_picture_lines(ctx.named, ctx.what, lines, kept=ctx.kept, label="attendance sheet")


async def _round_number(db_path: str, round_id: int) -> int | None:
    """*round_id*'s number in its division, or None where the round is no longer there."""
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
    return None if facts is None else facts.round_number


async def _division_name(db_path: str, division_id: int) -> str:
    async with get_connection(db_path) as db:
        division = await season_service.division_on(db, division_id)
    return "the division" if division is None else division.name


async def _describe_plan(ctx: StepContext) -> str:
    return (
        f"working out which drivers of {ctx.step_payload.get('division', 'the division')} are "
        "owed an attendance sanction"
    )


def _subject_round(payload: dict[str, Any]) -> int:
    """The round the change concerns, which sanctions are judged from, and a sync command that
    finishes them names: the payload's ``subject_round_id``, else its ``round_id``."""
    return int(payload.get("subject_round_id", payload["round_id"]))


async def _plan_sanctions(ctx: StepContext, hook: AttendanceAfterReview) -> StepResult:
    payload = ctx.step_payload
    round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
    subject_round_id = _subject_round(payload)
    division = payload.get("division", "the division")
    try:
        owed = await hook.sanction_candidates(subject_round_id, division_id)
    except Exception as error:
        raise await _failed(hook, division_id, subject_round_id, error, payload)
    planned: list[PlannedStep] = []
    # The hint is worked out here, once, for the save that applies a sanction cannot read it.
    hint = await _sync_hint(hook, division_id, subject_round_id, payload) if owed else _SYNC
    for candidate in owed:
        job = {"round_id": round_id, "division_id": division_id, "division": division,
               "subject_round_id": subject_round_id, "candidate": candidate, "hint": hint,
               "heading_round_id": int(payload.get("heading_round_id", round_id))}
        if payload.get(_OWN_HEADING):
            job[_OWN_HEADING] = True
        if payload.get(_PENDING):
            job[_PENDING] = True
            if _SUBJECT_NUMBER in payload:
                job[_SUBJECT_NUMBER] = payload[_SUBJECT_NUMBER]
        if candidate["sanction"] == "AUTORESERVE":
            planned.append(PlannedStep(CHECK_SANCTION, job))
        planned.append(PlannedStep(APPLY_SANCTION, job))
        planned.append(PlannedStep(ANNOUNCE_SANCTION, job))
    if owed:
        sheets: dict[int, set[int]] = {division_id: {int(c["driver_profile_id"]) for c in owed}}
        for candidate in owed:
            for other in candidate.get("other_divisions", []):
                sheets.setdefault(int(other), set()).add(int(candidate["driver_profile_id"]))
        # Placement posts no lineup, so the review posts the lineup of each division a sanction
        # reached, once: the division itself and every other one an autosack touched.
        for lineup_division in [division_id, *sorted(d for d in sheets if d != division_id)]:
            planned.append(PlannedStep(REFRESH_LINEUP, {
                "division_id": lineup_division,
                "division": division if lineup_division == division_id
                else await _division_name(ctx.db_path, lineup_division),
                "sanctioned": sorted(sheets[lineup_division]),
            }))
        for sheet_division in [division_id, *sorted(d for d in sheets if d != division_id)]:
            # Another division's sheet is drawn as at that division's own latest round, not the
            # round the sack was decided at, whose number means nothing there; a division with
            # no scored round has posted no sheet yet, so there is none to correct.
            sheet_round = round_id if sheet_division == division_id else (
                await hook.latest_scored_round(sheet_division)
            )
            if sheet_round is None:
                continue
            later_sheet: dict[str, Any] = {
                "round_id": sheet_round,
                "division_id": sheet_division,
                "division": division if sheet_division == division_id
                else await _division_name(ctx.db_path, sheet_division),
                "sanctioned": sorted(sheets[sheet_division]), "after_sanctions": True,
            }
            if payload.get(_PENDING):
                # A discarded sheet names an amendment, the sync being refused while the season
                # is pending completion: this division's, of the round the change concerns, as
                # the sanctions do; another division's, of its own latest scored round, whose
                # amendment posts its sheet again (amending this round again would not, the
                # sacked driver owing nothing more).
                later_sheet[_PENDING] = True
                number = (
                    payload.get(_SUBJECT_NUMBER) if sheet_division == division_id
                    else await _round_number(ctx.db_path, sheet_round)
                )
                if number is not None:
                    later_sheet[_SUBJECT_NUMBER] = number
            planned.append(PlannedStep(ATTENDANCE_SHEET, later_sheet))
    return StepResult(result={"owed": len(owed)}, then=tuple(planned))


def _same_driver(view: Any, payload: dict[str, Any]) -> bool:
    return (
        view.payload.get("candidate", {}).get("driver_profile_id")
        == payload["candidate"]["driver_profile_id"]
    )


async def _still_owed(ctx: StepContext, hook: AttendanceAfterReview) -> bool:
    """The driver is still over the threshold and not yet sanctioned, so a try applies only what
    is owed and a driver `/attendance sync` sanctioned meanwhile is not sanctioned twice."""
    payload = ctx.step_payload
    owed = await hook.sanction_candidates(_subject_round(payload), int(payload["division_id"]))
    return any(c["driver_profile_id"] == payload["candidate"]["driver_profile_id"] for c in owed)


async def _apply_due(ctx: StepContext, hook: AttendanceAfterReview) -> bool:
    """A sanction is saved only while it is still owed, and not after its check was discarded: an
    autoreserve its check would not let through stays unapplied."""
    if any(
        view.name == CHECK_SANCTION and _same_driver(view, ctx.step_payload) and _discarded(view)
        for view in ctx.steps
    ):
        return False
    return await _still_owed(ctx, hook)


async def _describe_check(ctx: StepContext) -> str:
    candidate = ctx.step_payload["candidate"]
    return (
        f"checking the {_sanction_name(candidate)} of <@{candidate['driver_user_id']}> in "
        f"{ctx.step_payload.get('division', 'the division')} can be applied"
    )


async def _check_sanction(ctx: StepContext, hook: AttendanceAfterReview) -> StepResult:
    """Refuse an autoreserve the Reserve team cannot take, before it is saved: the capacity
    guards read templates off the loop, which a save cannot."""
    payload = ctx.step_payload
    try:
        await hook.check_sanction(
            int(payload["round_id"]), int(payload["division_id"]), payload["candidate"]
        )
    except Exception as error:
        raise await _failed(
            hook, int(payload["division_id"]), _subject_round(payload), error, payload
        )
    return StepResult()


async def _was_applied(ctx: StepContext) -> bool:
    """The announcement is due only where this change's own job applied the sanction, or where the
    change was asked for sanctions already applied (`/attendance sync`'s: its payload says so)."""
    if ctx.step_payload.get("applied"):
        return True
    return any(
        view.name == APPLY_SANCTION and _same_driver(view, ctx.step_payload) and view.done
        and not (view.result or {}).get("dropped") and not _discarded(view)
        for view in ctx.steps
    )


async def _describe_apply(ctx: StepContext) -> str:
    candidate = ctx.step_payload["candidate"]
    return (
        f"applying the {_sanction_name(candidate)} of <@{candidate['driver_user_id']}> in "
        f"{ctx.step_payload.get('division', 'the division')}"
    )


async def _sanction_heading_on(db: Any, ctx: StepContext) -> tuple[PlannedStep, ...]:
    """The heading the sanction cards are owed, planned after the first sanction that applies and
    so ahead of its card; nothing where the cards already have one. Read on *db*, the save the
    sanction is applied on.

    One heading per approval: where a heading of this change over the round's verdicts has run,
    the cards go beneath it, and where it was discarded they stand beneath none, as the verdicts
    do. A round whose latest recorded banner stands last in its division's verdicts channel (no
    banner of another round recorded below it) heads its cards with that banner, read back from
    its row, except in a round amendment's rebuild, where a banner standing is an old one and a
    card heads itself by a new banner where the rebuild posted none (`plan_attendance`,
    *own_heading*). Only where neither is so is a heading planned, a job like the one over the
    verdicts, which stops the queue where it cannot be posted.
    """
    round_id = int(ctx.step_payload.get("heading_round_id", ctx.step_payload["round_id"]))
    if any(
        view.name == ANNOUNCE_HEADING and view.done
        and int(view.payload.get("round_id", 0)) == round_id
        for view in ctx.steps
    ):
        return ()
    own = bool(ctx.step_payload.get(_OWN_HEADING))
    if not own and await vas._round_banner_stands_last_on(db, round_id):
        return ()
    facts = await season_service.round_facts_on(db, round_id)
    heading: dict[str, Any] = {"round_id": round_id, "over": _OVER_SANCTIONS}
    if own:
        heading[_OWN_HEADING] = True
    if facts is not None:
        heading["round_number"] = facts.round_number
    return (PlannedStep(ANNOUNCE_HEADING, heading),)


async def _apply_sanction(
    db: Any, ctx: StepContext, hook: AttendanceAfterReview, now: datetime
) -> StepResult:
    """Save one driver's sanction on the queue's save and plan what follows it: the change of
    their roles, and where it is the first to apply with no heading standing, the heading over
    the cards.

    The sanction, its audit and the cards' heading are all read and written on *db*, so a fault
    in any of them rolls the save back whole and the sanction is still owed on Retry. The roles
    are a job of their own (`sanction_roles`), planned ahead of the card, so a role Discord
    refuses stops the queue with the sanction saved and the card waiting. Its audit entry is
    stamped with *now*, the queue's clock."""
    payload = ctx.step_payload
    round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
    try:
        heading = await _sanction_heading_on(db, ctx)
        applied = await hook.apply_sanction_on(
            db, round_id, division_id, payload["candidate"], now=now
        )
    except Exception as error:
        raise _failure(error, payload.get("hint") or _SYNC)
    # None is the hook's word that attendance is off and nothing was applied: no roles change and
    # no card follows, so there is nothing to head.
    if applied is None:
        return StepResult()
    then: list[PlannedStep] = []
    roles = applied.get("roles")
    if roles:
        then.append(PlannedStep(SANCTION_ROLES, {
            "round_id": round_id, "division_id": division_id,
            "division": payload.get("division", "the division"),
            "candidate": payload["candidate"], "roles": roles,
        }))
    then.extend(heading)
    return StepResult(lines=(applied["line"],), then=tuple(then))


async def _describe_roles(ctx: StepContext) -> str:
    candidate = ctx.step_payload["candidate"]
    driver = f"<@{candidate['driver_user_id']}>"
    if candidate["sanction"] == "AUTOSACK":
        return f"taking back {driver}'s roles for their autosack"
    return (
        f"changing {driver}'s roles for their autoreserve in "
        f"**{ctx.step_payload.get('division', 'the division')}**"
    )


async def _sanction_roles(ctx: StepContext, hook: AttendanceAfterReview) -> StepResult:
    """Change the roles a saved sanction named, as the hook decides them now. A refusal, a member
    who cannot be fetched for any reason but absence or a role gone from the server raises, and
    the queue stops until it is retried or discarded; a member who left is passed over. Due
    whatever attendance's switch says: a sanction saved is owed its roles."""
    payload = ctx.step_payload
    roles = payload["roles"]
    result = await hook.change_sanction_roles(
        int(roles["user_id"]), int(payload["candidate"]["driver_profile_id"]),
        revoke=list(roles["revoke"]), grant=list(roles["grant"]),
    )
    return StepResult(result=result)


async def _describe_announce(ctx: StepContext) -> str:
    candidate = ctx.step_payload["candidate"]
    return (
        f"announcing the {_sanction_name(candidate)} of <@{candidate['driver_user_id']}> in the "
        "verdicts channel"
    )


async def _announce_sanction(ctx: StepContext, hook: AttendanceAfterReview) -> StepResult:
    payload = ctx.step_payload
    # Headed by the approved round's banner, not the round the thresholds were read at.
    try:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        announced = await hook.announce_sanction(
            int(payload.get("heading_round_id", payload["round_id"])), int(payload["division_id"]),
            payload["candidate"], as_text=ctx.tries > 0,
        )
    except StepFailedOnDiscord as stop:
        raise _carrying_verdict_lines(ctx, stop) from stop.__cause__
    drawn = (
        unposted_picture_lines(ctx.named, ctx.what, ctx.kept) if announced is None
        else _verdict_lines(ctx, announced.fallback, announced.missed).text_now(TextOutcome.SENT)
    )
    posted = (
        {} if announced is None
        else {"new": announced.message_ids, "channel_id": announced.channel_id}
    )
    return StepResult(
        result={**posted, **drawn.result()}, lines=drawn.lines, linked=drawn.linked,
        drawn=drawn.drawn(),
    )


async def _describe_lineup(ctx: StepContext) -> str:
    return f"posting the lineup of {ctx.step_payload.get('division', 'the division')} afresh"


async def _refresh_lineup(ctx: StepContext, hook: AttendanceAfterReview) -> StepResult:
    """Post the division's lineup, once, as text on a try again [ARC-PST-013].

    Placement posts none of its own, so this is the one post a sanction owes. The job returns the
    message posted and the one it replaces, saves the new id with its mark and plans the
    review's own `delete_message` for the old one (`review_posting.not_done` names a discard).
    """
    kept = drawn_kept(ctx.kept)
    try:
        await standing_posts.remove_kept(ctx.bot, ctx.kept)
        result = await hook.refresh_lineup(
            int(ctx.step_payload["division_id"]), as_text=ctx.tries > 0
        )
    except StepFailedOnDiscord as stop:
        raise lineup_posting.carry_lineup_lines(ctx, stop, kept) from stop.__cause__
    if not result or result.get("new") is None:
        return lineup_posting.lineup_step_result(ctx, kept, result or {}, then=())
    old = result.get("old")
    then = (
        _deletes(
            standing_posts.posted_in(result.get("old_channel_id"), int(result["channel_id"])),
            [int(old)], "lineup",
        )
        if old is not None and int(old) != int(result["new"]) else ()
    )
    return lineup_posting.lineup_step_result(ctx, kept, result, then=then)


__all__ = [
    "ANNOUNCE_HEADING", "ANNOUNCE_SANCTION", "ANNOUNCE_VERDICT", "APPLY_SANCTION",
    "ATTENDANCE_SHEET", "CHECK_SANCTION", "PLAN_SANCTIONS", "POST_APPEALS_PROMPT",
    "REFRESH_LINEUP", "SANCTION_ROLES", "appeals_prompt_step",
    "not_done", "plan_attendance",
    "plan_round_verdicts", "plan_verdicts", "verdict_steps",
]
