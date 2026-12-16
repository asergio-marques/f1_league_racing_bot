"""A driver's check-in answer on the change queue (#439, slice 6b): a press of Accept, Tentative or
Decline asks `attendance.check_in.answer`, whose jobs save the answer and redraw the call when the
change's turn comes.

The press is judged at the moment it was made (Constitution XIII: the choice locks at the
threshold), never at the moment its turn comes: a driver who pressed in time has answered in time
though the queue reaches the press after the deadline. **The lock is judged once, in the answer's
save, and not in the change's check.** The check refuses what is not the lock (the round gone, the
call taken down, a driver who is not a member); a press the lock bars is not refused there but
saved, since the save is where a refused press is kept, with the moment it was pressed and the
lock moment it was judged against, for a manager to look up. So the member is told at once that
the answer is being saved, and told the lock's reply when the change's turn comes, which is the
price of keeping the press; the words and the log line are the ones the button always answered
with. Do not put the lock back in the check: a press it refused would never reach the save to be
kept. The alternative, to refuse the press at once and queue a second small change only to keep the
record, was rejected: it keeps the instant refusal but costs more code and a second job for every
late press. The lock is judged against the press, so a driver who pressed in time is never refused
because the queue ran late.

- `save_answer` (a save) writes the answer through `answer_rsvp_on`, which also keeps a press the
  lock refuses, or that repeats the answer held, as refused. A press that changes nothing, a write
  that took no row and a lock found at the save write their log line here, and the member's reply
  says what became of it.
- `redraw` (an edit) draws the call again from every answer, with a fresh view of the buttons (built by the `view_of` wiring hands in), and writes the
  answer's success line, naming a call it could not redraw because it is gone. A burst of answers
  to one call makes one redraw: one whose turn comes with a later answer to the same call in hand
  leaves the drawing to that one, and that one draws the call whatever became of its own answer
  (an unchanged one, a refused one), since it was left the drawing and what it saved may be
  nothing; it writes a success line only for an answer it recorded. A redraw Discord refuses stops
  the queue with the answer saved; one a league admin discards leaves the answer's success line to
  the change's close, naming the call as not redrawn.

`/attendance test rsvp`'s form asks the same kind with every entry of a maintainer's paste
(`ask_check_in_answers`): its `save_answers` job writes each entry through `upsert_rsvp_status_on`
in one save, with no lock judged (a rehearsal sets any state), and the same `redraw` draws the call
once for the lot. The form judges what it can as it is submitted (the lines it cannot read, the
drivers it cannot find) and passes those over; the save passes over an entry it could not write.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import aiohttp
import aiosqlite
import discord

from leaguebot.attendance.models.attendance import NO_ANSWER, CheckInAnswer
from leaguebot.attendance.services.check_in import rsvp_service
from leaguebot.attendance.services.check_in.attendance_config_service import (
    AttendanceService,
    RsvpOutcome,
)
from leaguebot.attendance.services.check_in.check_in_changes import CheckInViewFactory
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.models.change import (
    ChangeOrigin,
    PlannedStep,
    StepFailedOnDiscord,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.round import RoundStatus
from leaguebot.framework.services.queue.change_queue import (
    ChangeQueue,
)
from leaguebot.framework.services.queue.queue_records import (
    done_step_results_before,
    in_hand,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.framework.services.posting.notice_handler import edit_notice
from leaguebot.framework.utils.channels import as_text_channel
from leaguebot.core.services.drivers.driver_service import resolve_driver_profile_id
from leaguebot.core.services.drivers.team_service import TeamService
from leaguebot.core.services.seasons.season_service import round_facts_on
from leaguebot.framework.utils.log_lines import refusal_line, refuse, reply_reason

log = logging.getLogger(__name__)

CHECK_IN_ANSWER = "attendance.check_in.answer"

SAVE_ANSWER = "save_answer"
SAVE_ANSWERS = "save_answers"
REDRAW = "redraw"

#: What the maintainer's paste is called in the log, in the success line.
BULK_COMMAND = "/attendance test rsvp"

#: An answer as a log line and `/attendance answers` give it.
STATUS_WORDS = {
    CheckInAnswer.ACCEPTED: "accepted",
    CheckInAnswer.TENTATIVE: "tentative",
    CheckInAnswer.DECLINED: "declined",
    NO_ANSWER: "no answer",
}

#: An answer as the driver is told it.
STATUS_LABELS = {
    CheckInAnswer.ACCEPTED: "✅ Accepted",
    CheckInAnswer.TENTATIVE: "❓ Tentative",
    CheckInAnswer.DECLINED: "❌ Declined",
    NO_ANSWER: "(no response)",
}

#: What a press the locks bar is told, by lock.
LOCK_REPLIES = {
    RsvpOutcome.LOCKED_AT_DEADLINE: "❌ The RSVP deadline has passed. Your response cannot be changed.",
    RsvpOutcome.LOCKED_ACCEPTED: (
        "❌ You have already accepted and the RSVP deadline has passed. "
        "Your response cannot be changed."
    ),
    RsvpOutcome.LOCKED_AT_START: "❌ The round has started. Your response cannot be changed.",
}

_CLOSED = (
    "❌ This check-in is no longer open — the round has been cancelled, or its call has been "
    "taken down. Your answer has not been recorded."
)
_NOT_REGISTERED = "❌ You are not registered as a driver in this server."
_ROUND_GONE = "❌ This round no longer exists."
_NOT_A_MEMBER = "❌ You are not a member of this division."
_BULK_STALE = (
    "❌ The check-in call this form was opened on is no longer the division's open call. "
    "Nothing was set. Run `/attendance test rsvp` again."
)
_NOT_RECORDED = (
    "❌ Your answer could not be recorded. Please tell a league manager, and do not assume you "
    "are signed up for this round."
)


@dataclass(frozen=True)
class _Facts:
    """What the locks are judged on, as the round stands now."""

    found: str
    scheduled_at: datetime
    deadline_hours: int
    is_reserve: bool


def _aware(moment: str | datetime) -> datetime:
    parsed = datetime.fromisoformat(moment) if isinstance(moment, str) else moment
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


async def _facts(db: aiosqlite.Connection, payload: dict[str, Any]) -> _Facts | str:
    """The facts the press is judged on, or the refusal the press is answered with where the round
    or the driver's place in it is gone. Read on *db*.

    **A driver is a member of the division where they hold a confirmed seat in it and have a
    placement there:** the seat holders, filtered by placement. A seat held with no placement row
    in the division is refused as not a member, as a join of the placement to its seat refuses it;
    a reader of the seats alone would let such a driver answer the call."""
    round_id, division_id = int(payload["round_id"]), int(payload["division_id"])
    driver = int(payload["driver_profile_id"])
    # The round is core's to give; the deadline is attendance's own. A league holding no
    # configuration has no round to answer: it reads as gone, as the join of the two always did.
    round_facts = await round_facts_on(db, round_id)
    cursor = await db.execute("SELECT rsvp_deadline_hours FROM attendance_config")
    config_row = await cursor.fetchone()
    if round_facts is None or config_row is None:
        return _ROUND_GONE
    # A cancelled round's call is taken down with the cancellation (#175), so a press arriving
    # here raced it, or landed on a call the bot could not delete. The withdrawal is read as well
    # as the round's status, because the two are written apart: a call that no longer stands
    # answers nobody, whatever the round says.
    cursor = await db.execute(
        "SELECT 1 FROM rsvp_embed_messages WHERE round_id = ? AND division_id = ?",
        (round_id, division_id),
    )
    if round_facts.status == RoundStatus.CANCELLED or await cursor.fetchone() is None:
        return _CLOSED
    # Only a driver with a confirmed seat in this division may answer its call: one refusal for
    # every way of not being a driver of it (an unconfirmed placement, a seat elsewhere, none).
    placed = {p.profile_id for p in await TeamService.placed_drivers_on(db, division_id)}
    seat = next(
        (
            h for h in await TeamService.seat_holders_on(db, division_id)
            if h.profile_id == driver and h.profile_id in placed
        ),
        None,
    )
    if seat is None:
        return _NOT_A_MEMBER
    cursor = await db.execute(
        "SELECT rsvp_status FROM driver_round_attendance "
        "WHERE round_id = ? AND division_id = ? AND driver_profile_id = ?",
        (round_id, division_id, driver),
    )
    held = await cursor.fetchone()
    return _Facts(
        found=held["rsvp_status"] if held is not None else NO_ANSWER,
        scheduled_at=round_facts.scheduled_at,
        deadline_hours=config_row["rsvp_deadline_hours"] or 0,
        is_reserve=seat.is_reserve,
    )


def _is_bulk(payload: dict[str, Any]) -> bool:
    """Whether the change is a maintainer's paste of many answers, not one driver's press."""
    return "entries" in payload


def _what(payload: dict[str, Any]) -> str:
    """What the change does, in lower case, to run on in a sentence."""
    if _is_bulk(payload):
        return (
            f"setting {len(payload['entries'])} test RSVP answer(s) on the check-in call of "
            f"**{payload.get('division_name', '?')}**"
        )
    return (
        f"saving your answer to the check-in call of round {payload.get('round_number', '?')} "
        f"of **{payload.get('division_name', '?')}**"
    )


def _doing(payload: dict[str, Any]) -> str:
    """`_what` capitalised, for the queue to put after its hourglass and to head a repeat refusal."""
    what = _what(payload)
    return what[0].upper() + what[1:]


def _saved(ctx: OutcomeContext) -> dict[str, Any] | None:
    for step in ctx.steps:
        if step.name in (SAVE_ANSWER, SAVE_ANSWERS):
            return step.result
    return None


_QUOTED_MENTION = re.compile(r"`(<@!?\d+>)`")


def bare_mentions(text: str) -> str:
    """*text* with a mention quoted in code left bare. The reply to the maintainer quotes each
    entry as typed, in code; a log line goes through the log writer, which puts every mention in
    code itself, so a mention it is given already quoted would be wrapped twice."""
    return _QUOTED_MENTION.sub(r"\1", text)


def _bulk_success_line(ctx: OutcomeContext, *, not_redrawn: bool) -> str:
    saved = _saved(ctx) or {}
    applied, errors = saved.get("applied", []), saved.get("errors", [])
    details = [
        f"division: {ctx.payload['division_name']}",
        f"round: {saved.get('round_number') or '?'}",
        f"updates: {len(applied)}",
        f"changes: {bare_mentions(', '.join(applied))}",
    ]
    if errors:
        details.append("passed over: " + bare_mentions("; ".join(errors)))
    if not_redrawn:
        details.append("call not redrawn")
    return f"{ctx.named} | {ctx.what} | Success" + "".join(f"\n  {detail}" for detail in details)


def _success_line(ctx: OutcomeContext, *, not_redrawn: bool) -> str:
    if _is_bulk(ctx.payload):
        return _bulk_success_line(ctx, not_redrawn=not_redrawn)
    saved = _saved(ctx) or {}
    status = ctx.payload["status"]
    was = STATUS_WORDS.get(saved.get("found", NO_ANSWER), saved.get("found", NO_ANSWER))
    line = f"{ctx.named} | {ctx.what} | Success\n  answer: {STATUS_WORDS[status]} (was: {was})"
    return line + "\n  call not redrawn" if not_redrawn else line


def _owes_a_line(ctx: OutcomeContext) -> bool:
    """Whether the change recorded something, which its success line (written with the redraw)
    tells: an answer saved as new, or a paste with an entry applied. An answer that changed nothing
    or was refused wrote its own line at the save."""
    saved = _saved(ctx) or {}
    return saved.get("outcome") == RsvpOutcome.RECORDED.name or bool(saved.get("applied"))


def _redraw_discarded(ctx: OutcomeContext) -> bool:
    """Whether a league admin discarded the change's redraw."""
    return any(
        step.name == REDRAW and "discarded" in (step.result or {}) for step in ctx.steps
    )


async def _left_the_drawing(ctx: StepContext) -> bool:
    """Whether the nearest earlier answer to this change's call left the drawing to a later one.

    A redraw with a later answer to the same call in hand draws nothing and says so in its result
    (`later`); the later answer is then owed the drawing. It is read from the earlier change's
    redraw as it was saved, since the queue is durable and the earlier change is done by now.
    """
    round_id, division_id = int(ctx.payload["round_id"]), int(ctx.payload["division_id"])
    for _earlier, result in await done_step_results_before(
        ctx.db_path, CHECK_IN_ANSWER, REDRAW, ctx.change_id,
        matching={"round_id": round_id, "division_id": division_id},
    ):
        return bool(result.get("later"))
    return False


def check_in_answer_steps(
    service: AttendanceService, view_of: CheckInViewFactory
) -> dict[str, Step]:
    """The jobs of a check-in answer, *service* being attendance's and *view_of* the way to build
    the buttons of the call it redraws."""

    async def save_answer(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        status = payload["status"]
        facts = await _facts(db, payload)
        if isinstance(facts, str):
            return StepResult(
                result={"outcome": "REFUSED", "reply": facts},
                lines=(refusal_line(ctx.named, ctx.what, reply_reason(facts)),),
            )
        answer = await service.answer_rsvp_on(
            db, int(payload["round_id"]), int(payload["division_id"]),
            int(payload["driver_profile_id"]), status,
            now=_aware(payload["pressed_at"]), scheduled_at=facts.scheduled_at,
            deadline_hours=facts.deadline_hours, is_reserve=facts.is_reserve,
        )
        result: dict[str, Any] = {"outcome": answer.outcome.name, "found": answer.found}
        if answer.outcome in LOCK_REPLIES:
            reply = LOCK_REPLIES[answer.outcome]
            return StepResult(
                result={**result, "reply": reply},
                lines=(refusal_line(ctx.named, ctx.what, reply_reason(reply)),),
            )
        if answer.outcome is RsvpOutcome.UNCHANGED:
            return StepResult(
                result=result,
                lines=(
                    f"{ctx.named} | {ctx.what} | Nothing changed\n"
                    f"  answer: {STATUS_WORDS[status]}",
                ),
            )
        if answer.outcome is RsvpOutcome.NOT_RECORDED:
            log.error(
                "check-in answer: recorded no answer for driver %s on round %s / division %s",
                payload["driver_profile_id"], payload["round_id"], payload["division_id"],
            )
            return StepResult(
                result=result,
                lines=(
                    f"{ctx.named} | {ctx.what} | Failed\n"
                    f"  answer: {STATUS_WORDS[status]}\n  not recorded",
                ),
            )
        return StepResult(result=result)

    async def save_answers(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        payload = ctx.payload
        now = _aware(payload["pressed_at"])
        applied: list[str] = []
        errors: list[str] = list(payload["passed_over"])
        for entry in payload["entries"]:
            saved = await service.upsert_rsvp_status_on(
                db, int(payload["round_id"]), int(payload["division_id"]),
                int(entry["driver_profile_id"]), entry["status"], now=now,
            )
            if saved:
                applied.append(f"`{entry['shown']}` → {entry['status'].lower()}")
            else:
                errors.append(
                    f"Line {entry['line']}: the answer for `{entry['shown']}` could not be saved"
                )
        round_facts = await round_facts_on(db, int(payload["round_id"]))
        result: dict[str, Any] = {
            "applied": applied, "errors": errors,
            "round_number": round_facts.round_number if round_facts is not None else None,
        }
        if applied:
            return StepResult(result=result)
        # Nothing was written: the paste is refused as a paste with nothing applied is, and the
        # call is not drawn again.
        return StepResult(
            result=result,
            lines=(refusal_line(ctx.named, payload["form"], bare_mentions("\n".join(errors))),),
        )

    async def describe_save(ctx: StepContext) -> str:
        return _what(ctx.payload)

    async def redraw_due(ctx: StepContext) -> bool:
        saved = _saved(ctx)
        if saved is None:
            return False
        if _owes_a_line(ctx):
            return True
        # An earlier answer to this call left the drawing to this one, whatever this one saved:
        # drawn here, the call shows every answer of the burst.
        return await _left_the_drawing(ctx)

    async def redraw(ctx: StepContext) -> StepResult:
        round_id, division_id = int(ctx.payload["round_id"]), int(ctx.payload["division_id"])
        # Only a change that recorded something writes a success line; one drawing the call for
        # an earlier answer it was left (an unchanged answer, a refused one) wrote its own at the
        # save.
        owes = _owes_a_line(ctx)

        def line(*, not_redrawn: bool) -> tuple[str, ...]:
            return (_success_line(ctx, not_redrawn=not_redrawn),) if owes else ()

        async with get_connection(ctx.db_path) as db:
            cursor = await db.execute(
                "SELECT message_id, channel_id FROM rsvp_embed_messages "
                "WHERE round_id = ? AND division_id = ?",
                (round_id, division_id),
            )
            standing = await cursor.fetchone()
        gone = StepResult(result={"gone": True}, lines=line(not_redrawn=True))
        if standing is None:
            return gone
        # A later answer to this call in hand draws it again from every answer, this one's
        # included, so a burst of presses makes one redraw.
        for payload, _job in await in_hand(ctx.db_path, [CHECK_IN_ANSWER], excluding=ctx.change_id):
            if payload["round_id"] == round_id and payload["division_id"] == division_id:
                return StepResult(result={"later": True}, lines=line(not_redrawn=False))
        channel = as_text_channel(ctx.bot.get_channel(int(standing["channel_id"])))
        if channel is None:
            return gone
        try:
            message = await channel.fetch_message(int(standing["message_id"]))
            embed = await rsvp_service._rebuild_embed_for_round(
                round_id, division_id, ctx.db_path, service
            )
            await edit_notice(
                message, mentions=discord.AllowedMentions.none(),
                embed=embed, view=view_of(round_id),
            )
        except discord.NotFound:
            if owes:
                raise
            return gone
        except (discord.HTTPException, aiohttp.ClientError, OSError) as exc:
            raise StepFailedOnDiscord(
                f"the check-in call could not be redrawn: {str(exc) or type(exc).__name__}"
            ) from exc
        return StepResult(result={"redrawn": True}, lines=line(not_redrawn=False))

    async def describe_redraw(ctx: StepContext) -> str:
        if _is_bulk(ctx.payload):
            return f"redrawing the check-in call of **{ctx.payload.get('division_name', '?')}**"
        return (
            f"redrawing the check-in call of round {ctx.payload.get('round_number', '?')} of "
            f"**{ctx.payload.get('division_name', '?')}**"
        )

    return {
        SAVE_ANSWER: Step(SAVE_ANSWER, StepKind.SAVE, save_answer, describe=describe_save),
        SAVE_ANSWERS: Step(SAVE_ANSWERS, StepKind.SAVE, save_answers, describe=describe_save),
        REDRAW: Step(
            REDRAW, StepKind.EDIT, redraw, still_due=redraw_due, describe=describe_redraw,
            gone_line=lambda ctx: _success_line(ctx, not_redrawn=True),
        ),
    }


def _bulk_outcome(ctx: OutcomeContext, saved: dict[str, Any]) -> str:
    """What the maintainer is told of a paste: the entries applied, those passed over, and the
    call drawn again on the queue."""
    applied, errors = saved.get("applied", []), saved.get("errors", [])
    lines: list[str] = []
    if applied:
        lines.append(
            f"✅ Applied {len(applied)} update(s) in **{ctx.payload['division_name']}**:\n"
            + "\n".join(f"  {entry}" for entry in applied)
        )
        redrawn = any(
            step.name == REDRAW and step.result and step.result.get("gone") is None
            and "discarded" not in step.result
            for step in ctx.steps
        )
        if redrawn:
            lines.append("🔄 The check-in call is redrawn on the change queue.")
        elif _redraw_discarded(ctx):
            lines.append("ℹ️ The check-in call could not be redrawn: its redraw was discarded.")
        else:
            lines.append("ℹ️ The check-in call could not be redrawn: it is no longer there.")
    if errors:
        lines.append("⚠️ Errors:\n" + "\n".join(f"  • {e}" for e in errors))
    return "\n".join(lines)


def check_in_answer_change(
    service: AttendanceService, view_of: CheckInViewFactory
) -> ChangeType:
    """`attendance.check_in.answer`: a member's change that saves one driver's answer to a round's
    check-in call and redraws the call. Repeatable: a driver may answer again."""

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        if _is_bulk(payload):
            # The form judged test mode and the module as it was submitted; the call is judged
            # again here, since the paste was written against that call.
            async with get_connection(ctx.db_path) as db:
                cursor = await db.execute(
                    "SELECT message_id FROM rsvp_embed_messages "
                    "WHERE round_id = ? AND division_id = ?",
                    (int(payload["round_id"]), int(payload["division_id"])),
                )
                standing = await cursor.fetchone()
            if standing is None or int(standing["message_id"]) != int(payload["embed_message_id"]):
                return Verdict.refuse(_BULK_STALE)
            return Verdict.go()
        async with get_connection(ctx.db_path) as db:
            facts = await _facts(db, payload)
        if isinstance(facts, str):
            return Verdict.refuse(facts)
        # The lock is not judged here: it is the save's (`save_answer`), which keeps a press it
        # refuses.
        return Verdict.go()

    def finished_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        # A redraw a league admin discarded wrote no success line, and the answer it tells is
        # saved: the line is written as the change closes, naming the call as not redrawn.
        if _redraw_discarded(ctx) and _owes_a_line(ctx):
            return (_success_line(ctx, not_redrawn=True),)
        return ()

    def outcome(ctx: OutcomeContext) -> str:
        saved = _saved(ctx)
        if saved is None:
            if _is_bulk(ctx.payload):
                return "⛔ Nothing was set: the paste was no longer owed when it came to run."
            return "⛔ Your answer was not recorded: it was no longer owed when it came to run."
        if _is_bulk(ctx.payload):
            return _bulk_outcome(ctx, saved)
        if "reply" in saved:
            return str(saved["reply"])
        label = STATUS_LABELS.get(ctx.payload["status"], ctx.payload["status"])
        if saved["outcome"] == RsvpOutcome.UNCHANGED.name:
            return f"ℹ️ You are already marked as **{label}**."
        if saved["outcome"] == RsvpOutcome.NOT_RECORDED.name:
            return _NOT_RECORDED
        return f"✅ Your RSVP has been updated to **{label}**."

    return ChangeType(
        kind=CHECK_IN_ANSWER,
        opening=(PlannedStep(SAVE_ANSWER), PlannedStep(REDRAW)),
        steps=check_in_answer_steps(service, view_of),
        check=check,
        key=lambda payload: (
            f"{CHECK_IN_ANSWER}:{payload['round_id']}:"
            f"{'paste' if _is_bulk(payload) else payload['driver_profile_id']}"
        ),
        plan=lambda payload: (
            (PlannedStep(SAVE_ANSWERS), PlannedStep(REDRAW)) if _is_bulk(payload)
            else (PlannedStep(SAVE_ANSWER), PlannedStep(REDRAW))
        ),
        doing=_doing,
        outcome=outcome,
        repeatable=True,
        finished_lines=finished_lines,
    )


async def ask_check_in_answer(
    queue: ChangeQueue,
    db_path: str,
    interaction: discord.Interaction,
    *,
    round_id: int,
    status: str,
    button: str,
) -> None:
    """Ask the queue to save the answer *status* the press of *button* gives to *round_id*'s call.

    The driver and the round are read here, to name the press in the log as every refusal of it is
    named: "the “Accept” button of the check-in call for round 3 of Division 1". A driver with no
    profile and a round that is gone are refused at once; every other refusal is the change's
    check's, as the press asks and again as it comes to run, and the lock is not the check's: a
    press the lock bars is saved, to be refused and kept as refused by the answer's save. The press
    carries the moment it was made, which is the moment its answer is judged at.
    """
    async with get_connection(db_path) as db:
        profile_id = await resolve_driver_profile_id(interaction.user.id, db)
        facts = await round_facts_on(db, round_id)
    if profile_id is None:
        await refuse(interaction, _NOT_REGISTERED, what=f"{button} of a check-in call")
        return
    if facts is None:
        await refuse(interaction, _ROUND_GONE, what=f"{button} of a check-in call")
        return
    payload: dict[str, Any] = {
        "round_id": round_id, "division_id": facts.division_id,
        "driver_profile_id": profile_id, "status": status,
        "pressed_at": _aware(interaction.created_at).isoformat(),
        "round_number": facts.round_number, "division_name": facts.division_name,
    }
    what = (
        f"{button} of the check-in call for round {facts.round_number} "
        f"of {facts.division_name}"
    )
    await queue.ask(
        CHECK_IN_ANSWER, payload, interaction=interaction, what=what, origin=ChangeOrigin.MEMBER
    )


async def ask_check_in_answers(
    queue: ChangeQueue,
    interaction: discord.Interaction,
    *,
    form: str,
    division_name: str,
    division_id: int,
    round_id: int,
    embed_message_id: int,
    entries: list[dict[str, Any]],
    passed_over: list[str],
    pressed_at: datetime,
) -> None:
    """Ask the queue to set every one of *entries* on *round_id*'s call and redraw it once.

    Each entry is `{"line", "shown", "driver_profile_id", "status"}`: the line of the paste it was
    on, the id as typed, and the driver and answer it gives. *passed_over* are the lines the form
    could not use, worded as the reply lists them. *form* names the form for a refusal's line;
    the change is "/attendance test rsvp" in every other. *pressed_at* is the one moment every
    answer is saved at, as the form read it.
    """
    payload: dict[str, Any] = {
        "round_id": round_id, "division_id": division_id, "division_name": division_name,
        "embed_message_id": embed_message_id, "entries": entries, "passed_over": passed_over,
        "pressed_at": _aware(pressed_at).isoformat(), "form": form,
    }
    await queue.ask(
        CHECK_IN_ANSWER, payload, interaction=interaction, what=BULK_COMMAND,
        refusal_what=form, origin=ChangeOrigin.MEMBER,
    )
