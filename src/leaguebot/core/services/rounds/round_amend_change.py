"""Amending a round on the change queue.

`/round amend` offers its confirmation. Confirm reads the round for its number and asks the queue
for this change, which is judged when it is asked and again when it comes up to run, in the words
Confirm used: a round that has gone, a window that has passed or results entered while the amendment
waited refuse it with the same reply. It imports nothing from a module and no cog: what it needs of
weather and attendance reaches it through the hooks the builder makes and signs them up to (each
module's part of the judgement, which reads and keeps its own windows, the save, the posts and
timed work, the clean-ups, the steps they define and the words for a step left undone), and it
reads the season through the
service it is handed.

**The division's calendar is posted again once the amendment is saved**, the last of its posts:
`close` plans the calendar's `post_calendar` job, and with it the deletion of the one it replaces,
for a calendar already posted alone. A re-arming posts none, changing nothing the calendar shows.
The reply names a discarded calendar post or deletion under "Not done", and a discarded `close`
as a calendar not posted where the division's was posted, the save keeping whether it was. It ends
with the "Image notices" of every picture the amendment drew with notices.

**The refusal because a cancellation is in hand is made only as the change is asked for**
(`CheckContext.change_id` is None), through `cancellation_changes.cancellation_holding_amendment`.
Run, it cannot fire: whatever was ahead of the amendment on the queue has finished, and a
cancellation queued behind it must not make the amendment refuse itself. Two requests asked in the
same instant can both pass; the queue then runs them in order and the second reads what the first
wrote, a renumbering included.

**The same steps arm a round again after a refused cancellation** (`round_rearm_change`): a
cancellation refused at its save has already removed the timed work of its rounds, and asks one
`season.round.rearm` for each round that is still to be run or awaiting its results, which judges
the round as it stands when it runs and arms it as an amended round is armed, catching up what fell
due meanwhile. For a round already raced, or one that ended cancelled for every session being
entered as not held, it arms the next-day clean-ups alone (the payload's `cleanups_only`). Either
of its two jobs can be discarded, a league admin's Discard leaving the round's timed work as it
stands and naming `/round rearm` as what puts it right; a discarded judging arms nothing.

**A league manager's `/round rearm` asks the same change** (its payload names `REARM_COMMAND`),
and its scope is not the payload's: it is what the one judge (`rearm_owed`) says of the round as it
stands when the change runs, the whole timed work, the clean-ups alone or nothing, and nothing
where its season is not being raced or pending completion. Its check judges the season as
`/round cancel`'s does (`rearm_season_refusal`) and refuses a round that is gone, in words; a
round owed nothing is not refused but told so, and nothing is changed. It is answered, and logged
in the member's name, as what it armed (`rearm_outcome`, `armed_again`). The refusal of a manager's
request leaves the queue's lane alone; a request the bot asked for, whether after a refused
cancellation or for each round of a division or the season, and one of the bot's that is no longer
owed or whose season is no longer being raced, is dropped, never refused. Every re-arming takes
the round's standing jobs down before it arms, so that a job left under a number the round no
longer bears is not doubled.

`amendment_in_hand` reads the queue for an amendment of a division, so that a cancellation is
refused while one is waiting, running or stopped. It is read from the queue, never from memory
[ARC-CHG-005].
"""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

import aiosqlite

from leaguebot.framework.db.database import get_connection, sole_row
from leaguebot.framework.models.change import (
    ChangeOrigin,
    PlannedStep,
    FollowOn,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.models.round import (
    ROUND_CANCELLABLE,
    RearmOwed,
    Round,
    RoundFormat,
    RoundLead,
    RoundStatus,
    rearm_owed,
    read_scheduled_at,
    stored_scheduled_at,
)
from leaguebot.core.stores import round_store
from leaguebot.core.services.rounds.amendment_rules_service import (
    AmendmentVerdict,
    as_saved,
    judged_with_the_modules,
    status_refusal,
)
from leaguebot.core.models.season import SeasonStage
from leaguebot.core.utils.season_gate import stage_label
from leaguebot.core.services.rounds.round_rearm_requests import (
    DISCARD_WARNING,
    REARM_COMMAND,
    REARM_NOTHING,
    REARM_STAGES,
    not_armed_again,
    rearm_season_refusal,
)
from leaguebot.core.services.rounds.round_context import division_context
from leaguebot.core.services.rounds.round_moments import read_round_leads, results_left_to_advance
from leaguebot.core.services.rounds.round_steps import (
    JUDGE,
    judge_kept,
    named_now,
    round_number_now as number_now,
)
from leaguebot.core.services.cancellations import cancellation_notice_service as notices
from leaguebot.core.services.cancellations.cancellation_changes import ROUND_REARM, cancellation_holding_amendment
from leaguebot.core.services.rounds.calendar_post_service import (
    CALENDAR_NOT_POSTED,
    POST_CALENDAR,
    calendar_left_undone,
    calendar_steps,
)
from leaguebot.framework.services.queue.audit_service import record_change_on
from leaguebot.framework.services.queue.queue_records import (
    in_hand,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
    StepView,
    drawn_notices_in,
)
from leaguebot.core.services.seasons.season_lifecycle_service import steps_of_the_modules
from leaguebot.core.services.seasons.season_service import renumber_rounds_on
from leaguebot.core.utils.formatting import format_round_list
from leaguebot.framework.utils.hooks import AwaitedHook, Hook
from leaguebot.framework.utils.log_lines import (
    NOT_SET,
    drawn_notices_section,
    refusal_line,
    replaced,
    reply_reason,
)
from leaguebot.utils.messages import discord_ts

if TYPE_CHECKING:
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.rounds.round_jobs import RoundJobs
    from leaguebot.core.services.seasons.season_service import SeasonService

__all__ = [
    "ROUND_AMEND",
    "amendment_in_hand",
    "payload_changes",
    "round_amend_change",
    "round_rearm_change",
]

ROUND_AMEND = "season.round.amend"

#: The core job names, as the stop notice, the tests and `StepView` know them. The jobs each module
#: defines are named by that module, which words them too (`amendment_step_failure`).
UNARM = "unarm"
APPLY = "apply"
ARM = "arm"
CLOSE = "close"

AMENDED = "✅ Round amended successfully."
NOTHING_AMENDED = (
    "Nothing was amended: round {number} in **{division}** stands as it was. Run "
    "`/round amend` again."
)
SAVE_DISCARDED = (
    "Nothing was amended: round {number} in **{division}** stands as it was, its timed work "
    "armed again. Run `/round amend` again."
)

#: How a field of a round is named in words, in the success line and in the confirmation, where
#: it differs from its column.
FIELD_NAMES = {"track_name": "track", "scheduled_at": "time"}


def field_name(field: str) -> str:
    """*field* of a round as a league reads it: its name in `FIELD_NAMES`, else its column's."""
    return FIELD_NAMES.get(field, field)


def _in_words(field: str, value: object) -> str:
    """*value* of *field* as the success line gives it, in words: a moment as a Discord timestamp,
    a format by its label (`RoundFormat.label`: "Sprint", never ``SPRINT``), a value held by
    none as "not set", any other value as it stands. A moment is a datetime or its stored text."""
    if value is None:
        return NOT_SET
    if field == "scheduled_at":
        moment = value if isinstance(value, datetime) else read_scheduled_at(str(value))
        return discord_ts(moment)
    if field == "format":
        return (value if isinstance(value, RoundFormat) else RoundFormat(str(value))).label
    return str(value)


def changed_field_line(field: str, old: object, new: object) -> str:
    """The line a round's amendment gives *field*, named in words (`field_name`), with its new
    value in words and, beside it, the value it replaced."""
    return (
        f"\n  {field_name(field)}: "
        f"{replaced(_in_words(field, new), _in_words(field, old))}"
    )


_EMPTY = StepView(name="", payload={}, result=None, done=False)

ROUND_GONE = "⛔ That round no longer exists. **Nothing has been changed.**"
_NOTHING_CHANGED = "**Nothing has been changed.** Run `/round amend` again to start over."


def no_longer_amendable(reasons: Iterable[str]) -> str:
    """The refusal of an amendment the rules no longer allow, in the words Confirm uses."""
    return (
        "⛔ This round can no longer be amended:\n"
        + "\n".join(f"- {reason}" for reason in reasons)
        + f"\n\n{_NOTHING_CHANGED}"
    )


def payload_changes(amendments: Iterable[tuple[str, object]]) -> list[list[str]]:
    """The amendments a member confirmed, as the change's payload holds them: ``[field, value]``,
    the moment as its stored text and the format as its value."""
    changes: list[list[str]] = []
    for field, value in amendments:
        if isinstance(value, datetime):
            text = stored_scheduled_at(value)
        elif isinstance(value, RoundFormat):
            text = value.value
        else:
            text = str(value)
        changes.append([field, text])
    return changes


def amended_values(changes: Iterable[Sequence[str]]) -> dict[str, Any]:
    """The payload's changes as the rules judge them: the moment a datetime, the format a
    `RoundFormat`."""
    values: dict[str, Any] = {}
    for field, text in changes:
        if field == "scheduled_at":
            values[field] = datetime.fromisoformat(text)
        elif field == "format":
            values[field] = RoundFormat(text)
        else:
            values[field] = text
    return values


async def amendment_in_hand(db_path: str, division_id: int) -> int | None:
    """The first job of an amendment of a round of *division_id* that is queued, running or
    stopped on a failure, 0 where only its close is left, or None where none is in hand."""
    for payload, job in await in_hand(db_path, (ROUND_AMEND,)):
        if payload.get("division_id") == division_id:
            return job or 0
    return None


def _round_read(row: aiosqlite.Row) -> Round:
    """The round as the save's SELECT read it."""
    return Round(
        id=int(row["id"]),
        division_id=int(row["division_id"]),
        round_number=int(row["round_number"]),
        format=RoundFormat(row["format"]),
        track_name=row["track_name"],
        scheduled_at=read_scheduled_at(row["scheduled_at"]),
        status=row["status"],
    )


def round_amend_change(
    *,
    modules: "ModuleService",
    seasons: "SeasonService",
    round_jobs: "RoundJobs",
    drawing: "ImageDrawing",
    amendment_steps: Hook,
    amendment_step_failure: Hook,
    amendment_judged: AwaitedHook,
    round_amended: AwaitedHook,
    round_armed: AwaitedHook,
    round_clean_ups_due: AwaitedHook,
    round_leads_read: AwaitedHook,
    division_rounds_changed: AwaitedHook,
    now: Callable[[], datetime],
) -> ChangeType:
    """The change that amends a round; see the module.

    The payload is ``{"round_id", "round_number", "division_id", "division_name", "changes"}``,
    *changes* being ``[[field, value]]`` (`payload_changes`). It names no season: a payload that
    does is read as holding every division of that season (`review_changes.division_job_in_hand`).
    The builder hands in the *modules* (each post's `still_due`), the *seasons* service, the
    *round_jobs*, *amendment_judged* (the hook each module's part of the judgement is asked
    through, each reading its own windows), *round_amended* (the moment inside the save), *round_armed* and
    *round_clean_ups_due* (the moments the round is armed again, at which the modules plan their
    posts and their clean-ups), *round_leads_read* (the timers the modules want for a round, of
    which a clean-ups-only re-arm arms the clean-ups), *division_rounds_changed* (called inside the
    save once a new moment has renumbered the division, its follow-ons returned by it) and the
    queue's clock *now*. *drawing* is
    the image module's answer to core's drawing protocol, which the calendar posted again is drawn
    through (`calendar_steps`).
    """
    return _round_change(
        rearm=False, modules=modules, seasons=seasons, round_jobs=round_jobs,
        calendar=calendar_steps(seasons, drawing),
        amendment_steps=amendment_steps, amendment_step_failure=amendment_step_failure,
        amendment_judged=amendment_judged, round_amended=round_amended,
        round_armed=round_armed, round_clean_ups_due=round_clean_ups_due,
        round_leads_read=round_leads_read, division_rounds_changed=division_rounds_changed,
        now=now,
    )


def round_rearm_change(
    *,
    modules: "ModuleService",
    seasons: "SeasonService",
    round_jobs: "RoundJobs",
    amendment_steps: Hook,
    amendment_step_failure: Hook,
    amendment_judged: AwaitedHook,
    round_amended: AwaitedHook,
    round_armed: AwaitedHook,
    round_clean_ups_due: AwaitedHook,
    round_leads_read: AwaitedHook,
    now: Callable[[], datetime],
) -> ChangeType:
    """The change that arms a round's timed work again; see the module.

    The payload is ``{"round_id", "round_number", "division_id", "division_name", "command"}``.
    The bot asks it after a refused cancellation, *command* naming the cancellation, with
    ``"cleanups_only": True`` for a round already raced or ended cancelled as not held, whose
    next-day clean-ups alone are armed. A league manager asks it with `/round rearm`, and the
    request for many rounds (`season.rounds.rearm`) asks one for each round owing work, the bot's
    again; for those the scope is judged from the round when it runs, and the season gates apply.
    It opens with the amendment's own judging and arming, which can be discarded here and take the
    round's standing jobs down before they arm.
    """
    return _round_change(
        rearm=True, modules=modules, seasons=seasons, round_jobs=round_jobs, calendar={},
        amendment_steps=amendment_steps, amendment_step_failure=amendment_step_failure,
        amendment_judged=amendment_judged, round_amended=round_amended,
        round_armed=round_armed, round_clean_ups_due=round_clean_ups_due,
        # A re-arming saves no round, so the hook it is handed has nobody to call.
        round_leads_read=round_leads_read, division_rounds_changed=AwaitedHook(), now=now,
    )


def _round_change(
    *,
    rearm: bool,
    modules: "ModuleService",
    seasons: "SeasonService",
    round_jobs: "RoundJobs",
    calendar: Mapping[str, Step],
    amendment_steps: Hook,
    amendment_step_failure: Hook,
    amendment_judged: AwaitedHook,
    round_amended: AwaitedHook,
    round_armed: AwaitedHook,
    round_clean_ups_due: AwaitedHook,
    round_leads_read: AwaitedHook,
    division_rounds_changed: AwaitedHook,
    now: Callable[[], datetime],
) -> ChangeType:
    """The steps of `round_amend_change`, and with *rearm* the change that arms a round again.

    Only the check, the due-ness of the judging and the arming, whether they can be discarded, the
    scope a re-arming arms (judged when it runs, for a league manager's), what it takes down before
    it arms, what a manager is told and the log is told, and the change's kind, key and words
    differ between the two; every other step is the amendment's. *calendar* is the calendar's jobs
    (`calendar_steps`), which the amendment's close plans; none for a re-arming.
    """

    async def rearm_check(ctx: CheckContext) -> Verdict:
        """A re-arming is due while the round can still be cancelled, or, for its clean-ups alone,
        while it is raced or ended cancelled as not held; a round gone or past that is dropped.

        A league manager's `/round rearm` is judged against its season first, as `/round cancel`
        is (`rearm_season_refusal`), and is refused for a round that is gone; one owed nothing is
        not refused but goes ahead and does nothing, and says so. The bot's own is never refused,
        which would stop its lane: one whose season is no longer being raced or pending
        completion is dropped with a line, as it is where its round is owed nothing."""
        payload = ctx.payload
        if ctx.origin is ChangeOrigin.MEMBER:
            refusal = await rearm_season_refusal(ctx, seasons)
            if refusal is not None:
                return Verdict.refuse(refusal)
            if await seasons.get_round(int(payload["round_id"])) is None:
                return Verdict.refuse(ROUND_GONE)
            return Verdict.go()
        if payload.get("command") == REARM_COMMAND:
            held = await season_stage_of(ctx)
            if held is not None and held[0] not in REARM_STAGES:
                return Verdict.not_due(
                    "the season is no longer being raced",
                    line=(
                        f"⏱️ The timed work of round {payload['round_number']} in "
                        f"**{payload['division_name']}** was not armed again: season "
                        f"{held[1]} is {stage_label(held[0]).lower()}"
                    ),
                )
        if await rearm_due(ctx):
            return Verdict.go()
        return Verdict.not_due("the round can no longer be armed again")

    async def season_stage_of(ctx: CheckContext) -> tuple[SeasonStage, int] | None:
        """The stage and number of the season the payload's round belongs to, None where the
        round is gone."""
        async with get_connection(ctx.db_path) as db:
            cursor = await db.execute(
                "SELECT s.stage, s.season_number FROM rounds r "
                "JOIN divisions d ON d.id = r.division_id JOIN seasons s ON s.id = d.season_id "
                "WHERE r.id = ?",
                (int(ctx.payload["round_id"]),),
            )
            row = await cursor.fetchone()
        return None if row is None else (SeasonStage(row["stage"]), int(row["season_number"]))

    async def rearm_scope(ctx: StepContext | CheckContext) -> RearmOwed:
        """What the re-arming owes its round, judged as the round and its season stand now.

        Asked for by `/round rearm`, it is what the one judge (`rearm_owed`) says of the round,
        while its season is being raced or pending completion, and nothing otherwise. Asked for
        by the bot after a refused cancellation, it keeps that request's own scope: the payload's
        `cleanups_only` asks for the clean-ups alone, and its absence for the whole timed work,
        and a round the judge reads otherwise is owed nothing."""
        async with get_connection(ctx.db_path) as db:
            cursor = await db.execute(
                "SELECT r.status, r.not_held, s.stage FROM rounds r "
                "JOIN divisions d ON d.id = r.division_id JOIN seasons s ON s.id = d.season_id "
                "WHERE r.id = ?",
                (int(ctx.payload["round_id"]),),
            )
            row = await cursor.fetchone()
        if row is None:
            return RearmOwed.NONE
        owed = rearm_owed(row["status"], bool(row["not_held"]))
        if ctx.payload.get("command") == REARM_COMMAND:
            return owed if SeasonStage(row["stage"]) in REARM_STAGES else RearmOwed.NONE
        asked = RearmOwed.CLEAN_UPS if ctx.payload.get("cleanups_only") else RearmOwed.FULL
        return owed if owed is asked else RearmOwed.NONE

    async def rearm_due(ctx: StepContext | CheckContext) -> bool:
        return await rearm_scope(ctx) is not RearmOwed.NONE

    async def rearm_arm_due(ctx: StepContext) -> bool:
        """The arming is due where the judging went through: a discarded judging arms nothing."""
        return judged(ctx) is not None and await rearm_due(ctx)

    async def check(ctx: CheckContext) -> Verdict:
        payload = ctx.payload
        rnd = await seasons.get_round(int(payload["round_id"]))
        if rnd is None:
            return Verdict.refuse(ROUND_GONE)
        verdict = await judged_with_the_modules(
            amendment_judged, rnd, amended_values(payload["changes"]), now=now(), db=None,
            held=await seasons.get_division_rounds(rnd.division_id),
        )
        if not verdict.allowed:
            return Verdict.refuse(
                no_longer_amendable(verdict.refusals),
                reason="it can no longer be amended:\n" + "\n".join(verdict.refusals),
            )
        if ctx.change_id is None:
            held = await cancellation_holding_amendment(ctx.db_path, rnd)
            if held is not None:
                return Verdict.refuse(held)
        return Verdict.go()

    # ── Reading the change as its jobs have left it ─────────────────────────────

    def view(ctx: OutcomeContext, name: str) -> StepView:
        return next((each for each in reversed(ctx.steps) if each.name == name), _EMPTY)

    def discarded(each: StepView) -> bool:
        return "discarded" in (each.result or {})

    def judged(ctx: OutcomeContext) -> dict[str, Any] | None:
        """What `judge` kept, or None where it was discarded or has not run."""
        result = view(ctx, JUDGE).result
        return result if result and result.get("judged") else None

    def unarmed(ctx: OutcomeContext) -> bool:
        result = view(ctx, UNARM).result
        return bool(result and result.get("unarmed"))

    def saved(ctx: OutcomeContext) -> bool:
        result = view(ctx, APPLY).result
        return bool(result and result.get("saved"))

    def calendar_posted(ctx: OutcomeContext) -> bool:
        """Whether the amendment was saved for a division whose calendar was posted, as the save
        read it: the close then has that calendar posted again."""
        result = view(ctx, APPLY).result
        return bool(result and result.get("calendar_posted"))

    async def round_number_now(ctx: OutcomeContext) -> Any:
        """The number the round bears now, the press's where it cannot be read."""
        return await number_now(seasons, ctx)

    def named(text: str) -> Callable[[StepContext], Awaitable[str]]:
        return named_now(seasons, text)

    # ── The jobs ────────────────────────────────────────────────────────────────

    async def judge(ctx: StepContext) -> StepResult:
        """Keep what each module keeps of its part of the judgement, which the later jobs judge by,
        the round being still there.

        It writes nothing and refuses nothing, and reads no module's windows itself: each module's
        part is asked outside any save and keeps its own windows in what it keeps (`AmendmentPart`),
        which is stored as it is given, opaquely, and handed back to the module by the jobs that
        follow. The amendment is judged when it is asked and again in the save, against what the
        save reads at the queue's clock (`judged_again`), so that its refusal is spoken once, at
        the save's own moment, however long a stop between them lasts. What the amendment withdraws
        and what becomes of the check-in call are decided by the save and the phases to draw at once
        by the arming."""
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        if rnd is None:
            raise LookupError(f"round {ctx.payload['round_id']} is no longer there")
        # A re-arming carries no change: each module is asked of the round as it stands.
        verdict = await judged_with_the_modules(
            amendment_judged, rnd, amended_values(ctx.payload.get("changes", ())),
            now=now(), db=None,
        )
        return StepResult(result={"judged": True, "kept": verdict.kept})

    async def judge_went_through(ctx: StepContext) -> bool:
        return judged(ctx) is not None

    async def unarm(ctx: StepContext) -> StepResult:
        round_jobs.cancel_round(int(ctx.payload["round_id"]))
        return StepResult(result={"unarmed": True})

    async def apply_due(ctx: StepContext) -> bool:
        """The save is due only where the judgement and the removal of the timed work went
        through, not where either was discarded."""
        return judged(ctx) is not None and unarmed(ctx)

    async def judged_again(
        db: aiosqlite.Connection,
        row: aiosqlite.Row,
        changes: Iterable[Sequence[str]],
    ) -> AmendmentVerdict:
        """*changes* judged once more, against the round as the save reads it, each module's part
        asked on the save's connection *db* (which sees what the save has written and not yet
        committed), each reading its own windows there, and at the queue's clock.

        `judge` reached its verdict when it ran, and a job after it can stop and be tried again
        hours later: the save would otherwise write an amendment whose window has since passed,
        or plan what follows it from windows that have since gone by."""
        rnd = _round_read(row)
        return await judged_with_the_modules(
            amendment_judged, rnd, amended_values(changes), now=now(), db=db,
            held=await seasons.get_division_rounds_on(db, rnd.division_id),
        )

    async def apply(db: aiosqlite.Connection, ctx: StepContext) -> StepResult:
        """The one save: the audit, the round's fields, what the amendment withdraws, the
        division's renumbering and the success line, reading nothing but the connection.

        It judges the amendment again before it writes (`judged_again`), and refuses, writing
        nothing, where the round's status or that judgement says it may no longer be made. What
        follows the save is planned from that judgement, made when the save runs, and kept with
        it for the arming to read: what each module's part of the save kept (`round_amended`: the
        forecasts it withdraws and those of them that were posted, whether the check-in was
        reopened and whether a call stood). It keeps ``changed`` too: each field asked whose value
        differs, as ``[field, old, new]`` in the values stored, for a module to word; a track
        cleared because the round was made a mystery round was not asked and is not among them.
        Planned from `judge`'s instead,
        a save tried again after a window passed would withdraw a forecast that now stands, or
        leave a call to a schedule whose moment has gone."""
        if ctx.actor_id is None or ctx.actor_name is None:
            raise RuntimeError("amending a round is the act of a member, and none is recorded")
        round_id = int(ctx.payload["round_id"])
        cursor = await db.execute(
            "SELECT id, status, round_number, division_id, track_name, format, scheduled_at "
            "FROM rounds WHERE id = ?",
            (round_id,),
        )
        row = await cursor.fetchone()
        refusal = None
        verdict: AmendmentVerdict | None = None
        if row is None:
            refusal = ROUND_GONE
        elif row["status"] not in ROUND_CANCELLABLE:
            refusal = no_longer_amendable([status_refusal(row["status"])])
        else:
            verdict = await judged_again(db, row, ctx.payload["changes"])
            if not verdict.allowed:
                refusal = no_longer_amendable(verdict.refusals)
        if row is None or verdict is None or refusal is not None:
            # A backstop: the check passed, and something wrote the database after it.
            return StepResult(
                result={"refused": refusal},
                lines=(refusal_line(ctx.named, "`/round amend`", reply_reason(refusal or "")),),
            )

        division_id = int(row["division_id"])
        stamp = now()
        changed = ""
        differences: list[list[Any]] = []
        # What is saved is what was judged (`as_saved`): a round made a mystery round names no
        # track, so the track it held goes to none, recorded and written with the rest. The
        # payload keeps what was asked, which `payload_changes` could only write as text.
        asked = amended_values(ctx.payload["changes"])
        written: list[tuple[str, Any]] = list(ctx.payload["changes"])
        written += [
            (field, value)
            for field, value in as_saved(_round_read(row), asked).items()
            if field not in asked
        ]
        for field, new in written:
            old = row[field]
            await record_change_on(
                db, actor_id=ctx.actor_id, actor_name=ctx.actor_name,
                change_type=f"round.{field}", old_value=old, new_value=new, now=stamp,
                division_id=division_id,
            )
            await round_store.set_field(db, round_id, field, new)
            if old != new:
                changed += changed_field_line(field, old, new)
                if field in asked:
                    differences.append([field, old, new])
        # What each module's part of the judgement kept for the save: the phases weather withdraws
        # and whether attendance reopens the check-in.
        kept: dict[str, Any] = {}
        for part in await round_amended.call(db, round_id, **verdict.kept):
            kept.update(part or {})
        released: list[FollowOn] = []
        if any(field == "scheduled_at" for field, _ in ctx.payload["changes"]):
            await renumber_rounds_on(db, division_id)
            # What each module owes for the division's new running order, after this change's
            # own posts.
            released = [
                follow_on
                for part in await division_rounds_changed.call(db, division_id)
                for follow_on in part
            ]
        division = await sole_row(await db.execute(
            "SELECT calendar_message_ids FROM divisions WHERE id = ?", (division_id,)
        ))
        return StepResult(
            result={
                **verdict.kept,
                **kept,
                "saved": True,
                "changed": differences,
                "calendar_posted": bool(division["calendar_message_ids"]),
                "round_number": row["round_number"],
            },
            lines=(
                f"{ctx.named} | /round amend | Success\n"
                f"  round {row['round_number']} in **{ctx.payload['division_name']}**{changed}",
            ),
            follow_ons=tuple(released),
        )

    async def arm_due(ctx: StepContext) -> bool:
        """The arming is due where the timed work was removed and the round may still be
        cancelled, whatever became of the save: a round cancelled, or whose results were entered,
        while the amendment waited or stood stopped is armed with nothing."""
        if not unarmed(ctx):
            return False
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        return rnd is not None and rnd.status in ROUND_CANCELLABLE

    async def arm(ctx: StepContext) -> StepResult:
        """Arm the round's timed work as the round stands now, at the windows `judge` read, and
        catch up what fell due while it stood removed, as a restart does.

        The amendment can stand stopped for hours, at the save or before it, and a discard or a
        refusal arms the round again at its old moment: a timer armed for a moment already past
        would only fire late. So, judged at the queue's clock: a round still to be run
        whose moment has passed has the lead marked to run at once, results' submission, run at
        once through the round jobs, and what each module owes is its own answer to the round
        armed again (`plan_posts`): the forecast phases due are drawn at once, and the call, where
        none stands and its check-in is not over, is posted where it has fallen due.

        Under test mode the results submission is not run at once: `/test-mode advance` runs a test
        season's rounds in their turn. Where results is on and weather off the lead marked as left
        to the advance is dropped (`results_left_to_advance`) and no `results` job is armed at all,
        as the season's approval arms none; otherwise the round's job is taken down again where its
        moment has passed, which a job armed with no lateness limit would run at once. Its call is
        still posted (`post_call`).

        A re-arming takes the round's standing jobs down by its id before it arms anything, so that
        a job left under a number the round no longer bears is not doubled by the arming."""
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        if rnd is None:
            raise LookupError(f"round {ctx.payload['round_id']} is no longer there")
        async with get_connection(ctx.db_path) as db:
            cursor = await db.execute(
                "SELECT d.tier, s.season_number, "
                "EXISTS (SELECT 1 FROM server_configs c WHERE c.test_mode_active = 1) AS test_mode "
                "FROM rounds r JOIN divisions d ON d.id = r.division_id "
                "JOIN seasons s ON s.id = d.season_id WHERE r.id = ?",
                (rnd.id,),
            )
            found = await cursor.fetchone()
        if found is None:
            raise LookupError(f"division {rnd.division_id} is no longer there")
        season_number, tier = int(found["season_number"]), int(found["tier"])
        if rearm:
            # A job left under a number the round bore when it was armed would fire beside the one
            # armed now, and a step would happen twice: every job of the round, whatever its
            # kind, comes down by the round's id, and only then is its timed work armed.
            round_jobs.cancel_round(rnd.id)
        if rearm and await rearm_scope(ctx) is RearmOwed.CLEAN_UPS:
            # A round raced, or ended cancelled as not held: only the clean-ups of a day after it
            # are owed, armed through the round jobs and, where the day has come, run as the
            # restart's catch-up runs them. The modules answer the leads they want and core
            # arms the clean-ups among them: a module that is off answers none, and core reads
            # no module's switch.
            planned = await plan_clean_ups(ctx, rnd, kept={})
            leads = await read_round_leads(round_leads_read)
            clean_ups = tuple(lead for lead in leads if lead.clean_up)
            round_jobs.arm_leads(rnd, clean_ups, season_number, tier, now())
            # Clean-ups with no moment ahead and none planned for now leave nothing for the
            # re-arming to have done, as when no module switched on has one.
            ahead = any(rnd.scheduled_at + lead.offset > now() for lead in clean_ups)
            return StepResult(
                result={
                    "armed": True, "round_number": rnd.round_number, "scope": "clean_ups",
                    "nothing": not ahead and not planned,
                },
                then=planned,
            )
        planned, jobs = await plan_posts(ctx, rnd)
        leads = tuple(lead for each in jobs for lead in each)
        if results_left_to_advance(
            test_mode=bool(found["test_mode"]),
            results_on=await modules.is_enabled("results"),
            weather_on=await modules.is_enabled("weather"),
        ):
            # Under test mode with results on and weather off the round is left to
            # `/test-mode advance`, as the season's approval leaves its rounds.
            leads = tuple(lead for lead in leads if not lead.left_to_advance)
        round_jobs.arm_leads(rnd, leads, season_number, tier, now())
        if rnd.status == RoundStatus.NOT_RUN.value:
            at = rnd.scheduled_at
            for lead in leads:
                if not lead.run_at_once or at + lead.offset > now():
                    continue
                if not found["test_mode"]:
                    # After the arming above, whose job for this moment it replaces.
                    round_jobs.run_lead_now(rnd, lead, season_number, tier)
                else:
                    # Test mode: the arming above made a job for a moment already past, which the
                    # scheduler runs at once, so it comes down again and the advance opens the round.
                    round_jobs.cancel_round(rnd.id, only=frozenset({lead.kind}))
        return StepResult(
            result={
                "armed": True, "round_number": rnd.round_number, "scope": "full", "nothing": False,
            },
            then=planned,
        )

    async def plan_clean_ups(
        ctx: StepContext, rnd: Round, *, kept: Mapping[str, Any]
    ) -> tuple[PlannedStep, ...]:
        """The clean-ups a day after the round, which the modules plan where that day has come:
        the forecast (whichever of Phases 1 to 3 still stands, a mystery round's notice or an
        invalidation notice), then the standing check-in call. Read when the arming runs, as the
        arming reads the round."""
        async with get_connection(ctx.db_path) as db:
            handed = await round_clean_ups_due.call(db, rnd.id, rnd=rnd, kept=kept, now=now)
        return tuple(step for steps in handed for step in steps or ())

    async def plan_posts(
        ctx: StepContext, rnd: Round
    ) -> tuple[
        tuple[PlannedStep, ...], tuple[tuple[RoundLead, ...], ...]
    ]:
        """The posts the amendment owes and the timed work to arm, as each module answers the
        round armed again (`RoundArming`): its steps, which the queue runs in today's order (the
        check-in call taken down and posted again, its deadline run, each withdrawn forecast that
        was posted deleted, the notice that the forecasts no longer stand, each phase due drawn
        at once) and then the clean-ups due a day after the round (`plan_clean_ups`), and its
        jobs, which `arm` hands the round jobs. Planned once the round is armed, which is where the
        amendment stood before them, but read before the timed work is scheduled; what the save
        withdraws, from what each module's part of it kept (`apply`), and only where it was saved.

        What each module plans and arms, and how it reads its own tables, is its own."""
        # What `judge` kept, which holds each module's windows as it read them, and, where the
        # save was made, what the save kept over it: handed back to the modules as it was given.
        kept = {**judge_kept(ctx.steps), **((view(ctx, APPLY).result or {}) if saved(ctx) else {})}
        async with get_connection(ctx.db_path) as db:
            handed = await round_armed.call(db, rnd.id, rnd=rnd, kept=kept, now=now)
        answers = [each for each in handed if each is not None]
        planned = [step for each in answers for step in each.steps]
        jobs = tuple(each.jobs for each in answers if each.jobs is not None)
        return (*planned, *await plan_clean_ups(ctx, rnd, kept=kept)), jobs

    async def never_runs(ctx: StepContext) -> str:
        return (
            f"round {await round_number_now(ctx)} in **{ctx.payload['division_name']}** "
            "would never run"
        )

    def rearm_discarded(ctx: OutcomeContext) -> bool:
        """Whether a league admin discarded the re-arming's judging or its arming, which leaves
        the round's timed work as it stood."""
        return discarded(view(ctx, JUDGE)) or discarded(view(ctx, ARM))

    def asked_by_manager(ctx: OutcomeContext) -> bool:
        """Whether the re-arming is a league manager's `/round rearm`, or one of the follow-ons a
        request for a division or the season asks for it, as against the bot's after a refused
        cancellation."""
        return ctx.payload.get("command") == REARM_COMMAND and ctx.actor_id is not None

    def rearm_called(ctx: OutcomeContext) -> str:
        number = (view(ctx, ARM).result or {}).get("round_number", ctx.payload["round_number"])
        return f"round {number} in **{ctx.payload['division_name']}**"

    def rearm_outcome(ctx: OutcomeContext) -> str:
        """What a league manager's `/round rearm` is told once its re-arming is done, none where
        the bot asked for it: what was armed, that nothing was left to arm, or that a league
        admin discarded the arming."""
        if not asked_by_manager(ctx):
            return ""
        if rearm_discarded(ctx):
            return "⚠️ **Not done**\n- " + not_armed_again(
                ctx.payload["round_number"], str(ctx.payload["division_name"])
            )
        result = view(ctx, ARM).result
        called = rearm_called(ctx)
        if not result or not result.get("armed") or result.get("nothing"):
            return REARM_NOTHING.format(called="R" + called[1:])
        what = (
            "The next-day clean-ups of {} are" if result["scope"] == "clean_ups"
            else "The timed work of {} is"
        )
        return f"✅ {what.format(called)} armed again." + not_done(ctx)

    def armed_again(ctx: OutcomeContext) -> tuple[str, ...]:
        """The one line a re-arming writes to the log channel once it has run, with what a league
        admin discarded of its catch-up beneath it; none where the bot's was dropped.

        The bot's, after a refused cancellation, says so. A manager's `/round rearm` is logged as
        every command is, naming the member, and one asked for each round of a division or the
        season is logged the same, a line for each round as it is armed."""
        if rearm_discarded(ctx):
            return (
                "⚠️ A re-arming was discarded: "
                + not_armed_again(ctx.payload["round_number"], str(ctx.payload["division_name"])),
            )
        result = view(ctx, ARM).result
        if asked_by_manager(ctx):
            head = f"{ctx.named} | {ctx.payload.get('asked_as', REARM_COMMAND)} | "
            where = f"\n  {rearm_called(ctx)}"
            if not result or not result.get("armed") or result.get("nothing"):
                return (
                    head + "Nothing changed" + where
                    + "\n  reason: no timed work left to arm",
                )
            armed = "next-day clean-ups" if result["scope"] == "clean_ups" else "timed work"
            return (head + "Success" + where + f"\n  armed: {armed}" + not_done(ctx),)
        if not result or not result.get("armed"):
            return ()
        called = f"round {result['round_number']} in **{ctx.payload['division_name']}**"
        command = str(ctx.payload.get("command", "/round cancel"))
        what = (
            "next-day clean-ups of {} are" if ctx.payload.get("cleanups_only")
            else "timed work of {} is"
        ).format(called)
        return (
            f"⏱️ The {what} armed again, `{command}` having been refused"
            + not_done(ctx),
        )

    async def close_due(ctx: StepContext) -> bool:
        """The close is due where the amendment was saved, and where a job before the save was
        discarded, to read the number the round bears then for the reply."""
        return saved(ctx) or any(
            discarded(view(ctx, name)) for name in (JUDGE, UNARM, APPLY)
        )

    async def close_named(ctx: StepContext) -> str:
        """The close's name, which says it has the calendar posted where it does: a league admin
        reads it before pressing Discard."""
        calendar = " and posting its calendar again" if calendar_posted(ctx) else ""
        return await named("listing the rounds of **{division}** for the reply" + calendar)(ctx)

    async def close(ctx: StepContext) -> StepResult:
        """Read the division's rounds for the reply, and the number the round bears now: an
        amendment ahead of this one can have renumbered the division since Confirm. Where the
        amendment was saved, plan the division's calendar posted again (`post_calendar`, a
        calendar already posted alone).

        The calendar is planned here and not by the arming, which is dropped where the round's
        results are entered between the save and it, while the calendar must still follow the
        save. It so runs after the arming and every module's post, and a calendar Discord refuses
        cannot stop the round's timed work being armed. It is not a posting the command asked for,
        so a picture that cannot be drawn falls back to the text. The season is named on the job's own
        payload, the change's naming none (see `round_amend_change`)."""
        rnd = await seasons.get_round(int(ctx.payload["round_id"]))
        rounds = [] if rnd is None else await seasons.get_division_rounds(rnd.division_id)
        planned: tuple[PlannedStep, ...] = ()
        if rnd is not None and saved(ctx):
            division = await division_context(ctx.db_path, rnd.division_id)
            if division is None:
                raise LookupError(f"division {rnd.division_id} is no longer there")
            planned = (PlannedStep(POST_CALENDAR, {
                "division_id": rnd.division_id,
                "division_name": ctx.payload["division_name"],
                "season_id": division.season_id,
                "season_number": division.season_number,
                "only_if_posted": True,
            }),)
        return StepResult(
            result={
                "round_list": format_round_list(rounds) if rounds and saved(ctx) else "",
                "round_number": ctx.payload["round_number"] if rnd is None else rnd.round_number,
            },
            then=planned,
        )

    def image_notices(ctx: OutcomeContext) -> str:
        """The "Image notices" section a reply ends in for every picture the amendment drew with
        notices, a check-in call, a forecast or the calendar, in the order of the jobs, with the
        blank line that parts it from the reply; "" where none was. The notices are a line of the
        drawing job's own in the log channel, so the reply carries them without logging them
        again."""
        section = drawn_notices_section(drawn_notices_in(ctx.steps))
        return "\n\n" + section if section else ""

    def outcome(ctx: OutcomeContext) -> str:
        number = (view(ctx, CLOSE).result or {}).get("round_number", ctx.payload["round_number"])
        words = {"number": number, "division": ctx.payload["division_name"]}
        if discarded(view(ctx, JUDGE)) or discarded(view(ctx, UNARM)):
            return NOTHING_AMENDED.format(**words)
        # The arming runs whatever became of the save, and what it catches up can be discarded
        # too: it is named beneath the refusal or the discarded save as beneath a success.
        # So can what it draws, whose notices end each of these replies.
        refused = (view(ctx, APPLY).result or {}).get("refused")
        if refused:
            return str(refused) + not_done(ctx) + image_notices(ctx)
        if discarded(view(ctx, APPLY)):
            return SAVE_DISCARDED.format(**words) + not_done(ctx) + image_notices(ctx)
        listed = (view(ctx, CLOSE).result or {}).get("round_list")
        return (
            AMENDED + (f"\n\n{listed}" if listed else "") + not_done(ctx) + image_notices(ctx)
        )

    def not_done(ctx: OutcomeContext) -> str:
        """What the amendment could not do, one entry for each post a league admin discarded, in
        the order of the jobs, each with what puts it right. A discarded `close` planned no
        calendar, so it is named as the calendar not posted, where the division's was posted."""
        division = str(ctx.payload["division_name"])
        failures: list[notices.NoticeFailure] = []
        for each in ctx.steps:
            if not discarded(each):
                continue
            if each.name == CLOSE:
                if calendar_posted(ctx):
                    failures.append(
                        notices.NoticeFailure(division, "calendar", CALENDAR_NOT_POSTED)
                    )
                continue
            # The calendar's two jobs are core's own, worded as the cancellations word them.
            calendar = calendar_left_undone(each)
            if calendar is not None:
                failures.append(notices.NoticeFailure(division, "calendar", calendar))
                continue
            # Each module words the jobs it defines: the first to know the job answers, `()`
            # where the job leaves nothing of its own to name.
            undone = next(
                (
                    answer for answer in amendment_step_failure.call(each, ctx.steps)
                    if answer is not None
                ),
                (),
            )
            if undone:
                failures.append(notices.NoticeFailure(division, *undone))
        if not failures:
            return ""
        return "\n⚠️ **Not done**\n" + "\n".join(f"- {each.describe()}" for each in failures)

    steps: dict[str, Step] = {
        JUDGE: Step(
            JUDGE, StepKind.ACT, judge,
            describe=named("judging the amendment of round {number} in **{division}**"),
        ),
        UNARM: Step(
            UNARM, StepKind.ACT, unarm, still_due=judge_went_through,
            describe=named("removing the timed work of round {number} in **{division}**"),
        ),
        APPLY: Step(
            APPLY, StepKind.SAVE, apply, still_due=apply_due,
            describe=named("amending round {number} in **{division}**"),
        ),
        ARM: Step(
            ARM, StepKind.ACT, arm, still_due=arm_due, undiscardable=never_runs,
            describe=named("arming the timed work of round {number} in **{division}** again"),
        ),
        # What each module defines of the amendment, by name: it plans them as the round is armed.
        **steps_of_the_modules(amendment_steps),
        **calendar,
        CLOSE: Step(
            CLOSE, StepKind.ACT, close, still_due=close_due,
            describe=close_named,
        ),
    }
    if rearm:
        for gone in (UNARM, APPLY, CLOSE):
            del steps[gone]
        steps[JUDGE] = dataclasses.replace(
            steps[JUDGE], still_due=rearm_due, discard_warning=DISCARD_WARNING,
            describe=named("judging whether the timed work of round {number} in **{division}** can be armed again"),
        )
        steps[ARM] = dataclasses.replace(
            steps[ARM], still_due=rearm_arm_due, undiscardable=None,
            discard_warning=DISCARD_WARNING,
            describe=named("arming round {number} in **{division}** again"),
        )
        return ChangeType(
            kind=ROUND_REARM,
            opening=(PlannedStep(JUDGE), PlannedStep(ARM)),
            steps=steps,
            check=rearm_check,
            key=lambda payload: f"{ROUND_REARM}:{payload['round_id']}",
            doing=lambda payload: (
                f"Arming round {payload['round_number']} in **{payload['division_name']}** again"
            ),
            outcome=rearm_outcome,
            finished_lines=armed_again,
        )
    return ChangeType(
        kind=ROUND_AMEND,
        opening=tuple(PlannedStep(name) for name in (JUDGE, UNARM, APPLY, ARM, CLOSE)),
        steps=steps,
        check=check,
        key=lambda payload: (
            f"{ROUND_AMEND}:{payload['round_id']}:{json.dumps(payload['changes'])}"
        ),
        doing=lambda payload: (
            f"Amending round {payload['round_number']} in **{payload['division_name']}**"
        ),
        outcome=outcome,
    )
