"""Results' own note of a round, a division or a season called off (#175, #283).

Results posts a note to the results channel that no results are coming, and, for a round, another
to the standings channel that the standings do not change for it, each sent as a Discord
**silent** message: it sits in the channel for anyone reading it and pings nobody. Each is a job of
its own on the change queue
(`cancellation_changes`): a channel set and gone, or a send Discord refuses, raises
`StepFailedOnDiscord`, so that the queue stops until the channel stands again and Retry is
pressed; a channel never set is answered "no channel is set", which the cancellation names; and a
fault of the bot's own is raised as it is.

`notices_on` is results' subscriber to core's `cancellation_notices` hook, handing back the job
(`notify_results_steps`'s `NOTIFY_RESULTS`) that posts this note for the division told, inside the
save that calls it. For a round it hands back the standings note's job (`NOTIFY_STANDINGS`) too.
A round called off is told at once only where its start has passed (the round's kept results timer
having fired already, which is what posts the notes otherwise); a round ended as not held has no
such timer, and is told at once. The job itself reads its division from its own payload (`division_id`,
`division_name`, `season_id`, and a round's `round_number`, `track_name`), through *seasons*, and
drops itself, as it runs, where results is off.

**The note is kept so that it can be taken down.** A round's or a division's note records its
message with the job's mark (`record_note_on`, in `called_off_notes`, keyed by what was called off
and the kind of channel it was posted in, `NoteChannel`), and switching results off reads and
deletes each (`results_purge_service`). A season's note is not
recorded: the purge reads the live season alone, and a season called off is an archive.

**A round called off tells its notes at its start through a change of its own** (#757): the round's
kept `results` timer, in place of opening a submission, asks `results.round.cancelled_notice`
(`ask_cancelled_notice`), on the league lane, as the bot. It is not the submission's opening, which
runs on the round's own lane and cannot be discarded, neither of which suits a notice. Its check
drops it where the round is gone, was not called off (a round ended as not held is told at once, a
cancelled division's own cancellation carrying its notes), has its season completed or cancelled,
results is off, or a note of the round is recorded already, which is what makes a second ask a
no-op. It plans the two notes, and a closing line to the log channel names a channel never set, or
a note a league admin discarded, there being no command to reply to.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any

import aiosqlite
import discord

from leaguebot.results.models.switch import SWITCH_KEY
from leaguebot.framework.db.database import get_connection
from leaguebot.core.models.cancellation import (
    SCOPE_DIVISION,
    SCOPE_ROUND,
    CancellationNotices,
)
from leaguebot.core.models.division import DivisionStatus
from leaguebot.core.models.round import RoundStatus
from leaguebot.core.models.season import SeasonStatus
from leaguebot.framework.models.change import (
    ChangeOrigin,
    PlannedStep,
    StepKind,
    StepResult,
    Verdict,
)
from leaguebot.core.services.cancellations.cancellation_changes import not_notified
from leaguebot.core.services.cancellations.cancellation_notice_service import (
    failure_log_lines,
    post_cancellation_message,
    require_division,
    round_label,
)
from leaguebot.framework.services.queue.change_types import (
    ChangeType,
    CheckContext,
    OutcomeContext,
    Step,
    StepContext,
)
from leaguebot.core.services.seasons import season_service
from leaguebot.core.services.seasons.season_lifecycle_service import require_guild
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.framework.utils.in_a_job import posts_in_a_job
from leaguebot.framework.utils.league_bot import LeagueBot

if TYPE_CHECKING:
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.framework.services.switches.module_service import ModuleService

NOTIFY_RESULTS = "notify_results"
NOTIFY_STANDINGS = "notify_standings"

#: The change a called-off round's kept start timer asks, in place of opening its submission.
CANCELLED_NOTICE_KIND = "results.round.cancelled_notice"


class NoteChannel(str, Enum):
    """The channel a called-off note was posted in, as `called_off_notes.channel_kind` holds it:
    the one place the column's two values are written."""

    RESULTS = "results"
    STANDINGS = "standings"


def results_note(scope: str, division_name: str, round_number=None, track_name=None) -> str:
    """The results channel's note of *scope*'s cancellation, word for word."""
    if scope == SCOPE_ROUND:
        return (
            f"\U0001f4e2 **Round {round_number} Cancelled: {division_name}**\n"
            f"{round_label(round_number, track_name)} has been cancelled. "
            "No results will be posted for it."
        )
    if scope == SCOPE_DIVISION:
        return (
            f"\U0001f4e2 **Division Cancelled: {division_name}**\n"
            "No further results will be posted for this division."
        )
    return (
        "\U0001f4e2 **Season Cancelled**\n"
        "No further results will be posted this season."
    )


def standings_note(round_number: int, track_name: str | None) -> str:
    """The standings channel's note of a round's cancellation, word for word, the division's name
    left to `str.format` as ``{division}``."""
    return (
        f"\U0001f4e2 **Round {round_number} Cancelled: {{division}}**\n"
        f"{round_label(round_number, track_name)} has been cancelled. "
        "The standings do not change for it."
    )


_CHANNEL_COLUMNS = {
    NoteChannel.RESULTS: "results_channel_id",
    NoteChannel.STANDINGS: "standings_channel_id",
}


async def _channel(db_path: str, division_id: int, kind: NoteChannel) -> int | None:
    """The division's results or standings channel, None where it has none set."""
    async with get_connection(db_path) as db:
        cursor = await db.execute(
            f"SELECT {_CHANNEL_COLUMNS[kind]} AS channel FROM division_results_config "  # noqa: S608
            "WHERE division_id = ?",
            (division_id,),
        )
        row = await cursor.fetchone()
    return None if row is None else row["channel"]


@posts_in_a_job
async def post_note(
    bot: LeagueBot,
    guild,
    division,
    *,
    scope: str,
    round_number: int | None = None,
    track_name: str | None = None,
    kind: NoteChannel = NoteChannel.RESULTS,
) -> list[discord.Message] | str:
    """Post results' note of *division*'s cancellation to its results channel, or, for *kind*
    standings, a round's standings note to its standings channel, silently, as a job on the change
    queue. Returns what was posted, or "no channel is set" where the division has none;
    raises `StepFailedOnDiscord` (no cause) where the channel is set and gone, and `from`
    Discord's refusal where it refuses the send; any other exception is a fault of the bot's own
    and propagates unchanged.
    """
    channel_id = await _channel(bot.db_path, division.id, kind)
    if kind is NoteChannel.STANDINGS:
        # Only a round's cancellation plans a standings note, its payload naming the round.
        assert round_number is not None
        content = standings_note(round_number, track_name).format(division=division.name)
    else:
        content = results_note(
            scope, division.name, round_number=round_number, track_name=track_name
        )
    return await post_cancellation_message(
        guild, channel_id, content, mentions=discord.AllowedMentions.none(), silent=True,
    )


async def record_note_on(
    db: aiosqlite.Connection, ctx: StepContext, result: StepResult
) -> None:
    """Keep the note *result* says was posted, on *db* and in the job's own save, keyed by what
    was called off: the round (`round_id`) for a round, the division for a division, and the kind
    of channel the job posts in (`NOTIFY_STANDINGS` the standings channel, the rest the results
    channel). Whatever the key held before is replaced, so a note posted again is the one standing. A season's note, and
    a job that posted none, record nothing."""
    posted = result.result or {}
    payload = ctx.step_payload
    scope = payload.get("scope", ctx.payload.get("scope", SCOPE_ROUND))
    if "message_id" not in posted or scope not in (SCOPE_ROUND, SCOPE_DIVISION):
        return
    round_id = (
        int(payload["round_id"] if "round_id" in payload else ctx.payload["round_id"])
        if scope == SCOPE_ROUND else None
    )
    division_id = int(payload["division_id"])
    kind = NoteChannel.STANDINGS if ctx.step_name == NOTIFY_STANDINGS else NoteChannel.RESULTS
    if round_id is None:
        await db.execute(
            "DELETE FROM called_off_notes WHERE division_id = ? AND round_id IS NULL "
            "AND channel_kind = ?",
            (division_id, kind.value),
        )
    else:
        await db.execute(
            "DELETE FROM called_off_notes WHERE round_id = ? AND channel_kind = ?",
            (round_id, kind.value),
        )
    await db.execute(
        "INSERT INTO called_off_notes (division_id, round_id, channel_id, message_id, "
        "channel_kind) VALUES (?, ?, ?, ?, ?)",
        (division_id, round_id, str(posted["channel_id"]), str(posted["message_id"]), kind.value),
    )


def note_jobs(scope: str, target: dict[str, Any], *, standings: bool) -> tuple[PlannedStep, ...]:
    """The jobs that post results' notes of the division *target* names: the results note and,
    where *standings*, the standings note, each carrying *scope* beside *target*'s fields and the
    words core names it by when it finds no channel (`notice_target`, `notice_command`)."""
    jobs = [PlannedStep(NOTIFY_RESULTS, {
        **target, "scope": scope, "notice_target": "results channel",
        "notice_command": "/results channel results",
    })]
    if standings:
        jobs.append(PlannedStep(NOTIFY_STANDINGS, {
            **target, "scope": scope, "notice_target": "standings channel",
            "notice_command": "/results channel standings",
        }))
    return tuple(jobs)


async def notices_on(
    db: aiosqlite.Connection, scope: str, target: dict[str, Any], *, now: datetime
) -> CancellationNotices:
    """Results' part of `cancellation_notices`: the notes planned for the division *target* names
    (`division_id`, `division_name`, `season_id`, and a round's `round_id`, `round_number`,
    `track_name`), so that core registers the jobs without naming results. Each job's own payload
    carries *scope* beside *target*'s fields, and `notice_target` ("results channel", "standings
    channel"), the words core's `not_notified` names it by without naming the module, read back by
    `notify_results_steps`. Planned after the rounds-called-off modules' `with_division` steps.

    A division's or a season's cancellation is told in the results channel alone. A round's is told
    in the standings channel too: a round ended as not held at once; a round called off only where
    its start has passed by *now* (read on *db*, the save's connection), the kept timer of its start
    posting the notes at that moment otherwise (`round_start`)."""
    standings = False
    if scope == SCOPE_ROUND:
        facts = await season_service.round_facts_on(db, int(target["round_id"]))
        if facts is not None and not facts.not_held and facts.scheduled_at > now:
            return CancellationNotices()
        standings = True
    return CancellationNotices(after_with_division=note_jobs(scope, target, standings=standings))


def notify_results_steps(*, modules: "ModuleService", seasons: SeasonService) -> dict[str, Step]:
    """The steps `cancellation_notices` plans for results (`NOTIFY_RESULTS`, and `NOTIFY_STANDINGS`
    for a round): each posts its note for the division named in the job's own payload, due only
    while results is on. The builder hands
    in *modules* (the switch) and *seasons* (the division read) and signs this up to core's
    `cancellation_steps`.
    """

    def note_step(kind: NoteChannel) -> Callable[[StepContext], Awaitable[StepResult]]:
        async def notify(ctx: StepContext) -> StepResult:
            payload = ctx.step_payload
            guild = await require_guild(ctx.bot)
            division = await require_division(
                seasons, payload["season_id"], payload["division_id"]
            )
            posted = await post_note(
                ctx.bot, guild, division,
                scope=payload.get("scope", ctx.payload.get("scope", SCOPE_ROUND)),
                round_number=payload.get("round_number", ctx.payload.get("round_number")),
                track_name=payload.get("track_name", ctx.payload.get("track_name")),
                kind=kind,
            )
            if isinstance(posted, str):
                return StepResult(result={"unset": True})
            note = posted[-1]  # the note is one short line
            return StepResult(result={
                "sent": True, "message_id": note.id, "channel_id": note.channel.id,
            })

        return notify

    async def results_on(_ctx: StepContext) -> bool:
        return await modules.is_enabled(SWITCH_KEY)

    async def describe(ctx: StepContext) -> str:
        return f"posting the results note for **{ctx.step_payload['division_name']}**"

    async def describe_standings(ctx: StepContext) -> str:
        return f"posting the standings note for **{ctx.step_payload['division_name']}**"

    return {
        NOTIFY_RESULTS: Step(
            NOTIFY_RESULTS, StepKind.ACT, note_step(NoteChannel.RESULTS), still_due=results_on,
            describe=describe, record=record_note_on,
        ),
        NOTIFY_STANDINGS: Step(
            NOTIFY_STANDINGS, StepKind.ACT, note_step(NoteChannel.STANDINGS),
            still_due=results_on, describe=describe_standings, record=record_note_on,
        ),
    }


async def ask_cancelled_notice(
    queue: "ChangeQueue", db_path: str, round_id: int
) -> int | None:
    """Ask the queue, as the bot, to post the notes of the round *round_id*, called off, in the
    results and standings channels, and return the change's id, None where the queue dropped it as
    not due or the round is gone (nothing is asked then). What is due is judged by the change's
    check, when it is asked and again when it comes up to run.

    The round, its division and its season are read here, on a connection of its own, to name the
    change and to hand its jobs what they post."""
    async with get_connection(db_path) as db:
        facts = await season_service.round_facts_on(db, round_id)
    if facts is None:
        return None
    return await queue.ask(
        CANCELLED_NOTICE_KIND,
        {
            "round_id": round_id, "division_id": facts.division_id,
            "division_name": facts.division_name, "season_id": facts.season_id,
            "round_number": facts.round_number, "track_name": facts.track_name,
        },
        what=f"posting round {facts.round_number}'s cancellation notes",
        origin=ChangeOrigin.BOT,
    )


def round_cancelled_notice_change(
    *, modules: "ModuleService", seasons: SeasonService
) -> ChangeType:
    """`results.round.cancelled_notice`: the bot's change that posts the notes of a round called
    off, in the results channel and in the standings channel, when its kept start timer fires. On
    the league lane, one at a time for a round (`key`), and not repeatable.

    Its check finds it due only while the round is called off (cancelled and not ended as not
    held), its division is not cancelled, its season is neither completed nor cancelled, results is
    on, and no note of the round is recorded. The jobs are `notify_results_steps`'s, so they post
    as a division's or a season's cancellation does, and a league admin may discard either one."""

    async def check(ctx: CheckContext) -> Verdict:
        round_id = int(ctx.payload["round_id"])
        async with get_connection(ctx.db_path) as db:
            facts = await season_service.round_facts_on(db, round_id)
            noted = await (await db.execute(
                "SELECT 1 FROM called_off_notes WHERE round_id = ?", (round_id,)
            )).fetchone()
        if facts is None:
            return Verdict.not_due("the round is gone")
        if facts.status is not RoundStatus.CANCELLED or facts.not_held:
            return Verdict.not_due("the round was not called off")
        if facts.division_status is DivisionStatus.CANCELLED:
            return Verdict.not_due("the round's division was cancelled")
        if facts.season_status in (SeasonStatus.COMPLETED, SeasonStatus.CANCELLED):
            return Verdict.not_due("the round's season has ended")
        if noted is not None:
            return Verdict.not_due("the round's cancellation note is already posted")
        if not await modules.is_enabled(SWITCH_KEY):
            return Verdict.not_due("results is off")
        return Verdict.go()

    def plan(payload: dict[str, Any]) -> tuple[PlannedStep, ...]:
        return note_jobs(SCOPE_ROUND, payload, standings=True)

    def not_posted_lines(ctx: OutcomeContext) -> tuple[str, ...]:
        """The log channel's line for a note that found no channel set or that a league admin
        discarded; none where both were posted."""
        failures = not_notified(ctx)
        if not failures:
            return ()
        return (
            "RESULTS | cancellation notes | NOT POSTED\n"
            f"  division: {ctx.payload.get('division_name', '?')}\n"
            f"  round: {ctx.payload.get('round_number', '?')}"
            + failure_log_lines(failures),
        )

    return ChangeType(
        kind=CANCELLED_NOTICE_KIND,
        opening=(),
        plan=plan,
        steps=notify_results_steps(modules=modules, seasons=seasons),
        check=check,
        key=lambda payload: f"{CANCELLED_NOTICE_KIND}:{payload['round_id']}",
        doing=lambda payload: f"posting round {payload['round_number']}'s cancellation notes",
        outcome=lambda _ctx: "",
        finished_lines=not_posted_lines,
    )
