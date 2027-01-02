"""`/season status`: where every round of the season being raced stands.

Core lays the status out and the modules mark it. Core reads the season, its divisions and their
rounds; each module that is on hands back, through the `round_progress_read` hook, its own
progress of each round as a record (`RoundProgress`): its heading, its own word for where the
round stands and its steps, each done, pending, passed over or in hand on the change queue, keyed
by the kind of job it is armed under. Core names no kind of timer and writes every step's mark.

A division's next round is its first round by date that is still to be raced: not called off,
its race ahead of *now* and its results not begun, a mystery round included, so that under test
mode it moves on as `/test-mode advance` races the rounds. Every round of the division is then
listed by race time, a round the league called off as one line and every other round, raced or
not, with a line from each module that handed it anything.

A pending step reads due at the time the scheduler holds its job for, and where it holds none, at
the round's moment plus the step's lead (read through `round_leads_read`): with "no timer" where
no job is held and the module does not hold it in hand on the change queue, which would never
fire on its own. A step left to `/test-mode advance` (a lead marked so, where
`results_left_to_advance` holds) reads so instead and raises nothing, as does one whose lead is
marked as having no timer, which falls due without one and reads due at its moment. Where any step has no timer
the status ends with the remedy. The status reads and writes nothing: it is a view.

The test-mode flag is core's own and read here, so that the command makes one call; the switches
that decide a step is left to the advance are read through the module service where one is given,
and without it no step is judged so.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from typing import TYPE_CHECKING

from leaguebot.core.models.round import RoundLead
from leaguebot.core.models.round_progress import (
    RoundProgress,
    SessionState,
    StepProgress,
    StepState,
)
from leaguebot.core.services.rounds.active_rounds import ActiveRound, read_active_rounds
from leaguebot.core.services.rounds.round_jobs import RoundJobs
from leaguebot.core.services.rounds.round_moments import (
    read_round_leads,
    results_left_to_advance,
)
from leaguebot.core.services.seasons.season_service import SeasonService
from leaguebot.core.services.settings.config_service import ConfigService
from leaguebot.core.utils.season_gate import stage_label
from leaguebot.framework.utils.hooks import AwaitedHook
from leaguebot.utils.messages import discord_ts

if TYPE_CHECKING:
    from leaguebot.framework.services.switches.module_service import ModuleService

NO_SEASON = "ℹ️ No season is being raced on this server."

_NEXT = "➡️"
_CALLED_OFF = "\U0001f6ab"
_DONE = "✅"
_DUE = "⏳"
_PASSED_OVER = "⏭️"
_NO_TIMER = "⚠️"
_BY_ADVANCE = "\U0001f9ea"
_NOT_HELD = "➖"

#: What a division with nothing left to race reads, and how a cancelled division is marked.
_NONE_REMAINING = "None remaining"
_CANCELLED_DIVISION = " ~~[CANCELLED]~~"

#: The closing line where a step has no timer: under test mode the advance runs it, otherwise a
#: manager re-arms the round or a league admin every round.
_REMEDY_LIVE = (
    f"{_NO_TIMER} A step marked *no timer* will not happen by itself. Run `/round rearm` for "
    "that round, or ask a league admin for `/season rearm` to arm every round again."
)
_REMEDY_TEST_MODE = (
    f"{_NO_TIMER} A step marked *no timer* will not happen by itself. "
    "Run `/test-mode advance` to run it."
)

_SESSION_MARKS = {
    SessionState.IN: _DONE,
    SessionState.PENDING: _DUE,
    SessionState.NOT_HELD: _NOT_HELD,
}


def _a_date(day: date) -> str:
    """A date as the status heads the season with it: "1 March 2026"."""
    return f"{day.day} {day:%B} {day.year}"


async def build_season_status(
    db_path: str,
    round_jobs: RoundJobs,
    *,
    now: datetime,
    round_progress_read: AwaitedHook,
    round_leads_read: AwaitedHook,
    module_service: ModuleService | None = None,
) -> str:
    """The text of `/season status`, as *now* stands: its blocks apart by blank lines (the
    season, each division, each round with its module lines indented beneath it, the remedy), so
    that a long status is split between blocks and never through one. Reads *round_jobs* for the
    jobs the scheduler holds and each module's progress through *round_progress_read*."""
    seasons = SeasonService(db_path)
    season = await seasons.get_confirmed_season()
    if season is None:
        return NO_SEASON

    server = await ConfigService(db_path).get_server_config()
    test_mode = server is not None and server.test_mode_active
    leads = {lead.kind: lead for lead in reversed(await read_round_leads(round_leads_read))}
    left_to_advance: frozenset[str] = frozenset()
    if module_service is not None and results_left_to_advance(
        test_mode=test_mode,
        results_on=await module_service.is_enabled("results"),
        weather_on=await module_service.is_enabled("weather"),
    ):
        left_to_advance = frozenset(kind for kind, lead in leads.items() if lead.left_to_advance)

    every_round = await read_active_rounds(
        db_path, "1 = 1", "d.id ASC, r.scheduled_at ASC, r.round_number ASC",
        cancelled_divisions=True,
    )
    rounds = [r for r in every_round if not _called_off(r)]
    runs = round_jobs.get_queued_runs_for_rounds({r.round_id for r in rounds})
    answers: list[dict[int, RoundProgress]] = await round_progress_read.call(
        db_path, rounds, now=now, queued=set(runs)
    )

    blocks = [
        f"**Season {season.season_number} — "
        f"{stage_label(season.stage)}**\nStarted {_a_date(season.start_date)}"
    ]
    no_timer = False
    for division in sorted(await seasons.get_divisions(season.id), key=lambda d: d.id):
        mine = [r for r in every_round if r.division_id == division.id]
        cancelled = division.status == "CANCELLED"
        upcoming = next(
            (r for r in mine if r.status == "NOT_RUN" and r.scheduled_at > now), None
        ) if not cancelled else None
        blocks.append(
            f"**{division.name}**{_CANCELLED_DIVISION if cancelled else ''} — {_NEXT} Next round: "
            + (f"Round {upcoming.round_number} · {_track(upcoming)} · "
               f"{discord_ts(upcoming.scheduled_at)}" if upcoming else _NONE_REMAINING)
        )
        for rnd in mine:
            lines = [f"**Round {rnd.round_number}** · {_track(rnd)} · "
                     + (f"{_CALLED_OFF} called off" if _called_off(rnd)
                        else discord_ts(rnd.scheduled_at))]
            if not _called_off(rnd):
                for answer in answers:
                    progress = answer.get(rnd.round_id)
                    if progress is None:
                        continue
                    line, lost = _module_line(
                        progress, rnd, runs, leads, left_to_advance, cancelled
                    )
                    no_timer = no_timer or lost
                    lines.append("  " + line)
            blocks.append("\n".join(lines))
    if no_timer:
        blocks.append(_REMEDY_TEST_MODE if test_mode else _REMEDY_LIVE)
    return "\n\n".join(blocks)


def _called_off(rnd: ActiveRound) -> bool:
    """Whether the league called *rnd* off: cancelled, and not ended as not held."""
    return rnd.status == "CANCELLED" and not rnd.not_held


def _track(rnd: ActiveRound) -> str:
    """A round's track as the status writes it: a round with none is a mystery round."""
    return rnd.track_name or "Mystery"


def _module_line(
    progress: RoundProgress,
    rnd: ActiveRound,
    runs: dict[tuple[int, str], datetime],
    leads: dict[str, RoundLead],
    left_to_advance: frozenset[str],
    cancelled: bool,
) -> tuple[str, bool]:
    """One module's line of a round, and whether any of its steps has no timer. In a cancelled
    division every step not done reads passed over: the cancellation removed its timers on purpose,
    so the work is no longer owed and no rearm is advised."""
    lost = False
    parts: list[str] = []
    for step in progress.steps:
        if cancelled and step.state is not StepState.DONE:
            step = replace(step, state=StepState.PASSED_OVER)
        part, step_lost = _step(step, rnd, runs, leads, left_to_advance)
        parts.append(part)
        lost = lost or step_lost
    for session in progress.sessions:
        word = session.state.value
        parts.append(f"{_SESSION_MARKS[session.state]} {session.name} {word}")
    line = f"{progress.heading} — "
    if progress.state:
        line += progress.state + (": " if parts else "")
    return line + " · ".join(parts), lost


def _step(
    step: StepProgress,
    rnd: ActiveRound,
    runs: dict[tuple[int, str], datetime],
    leads: dict[str, RoundLead],
    left_to_advance: frozenset[str],
) -> tuple[str, bool]:
    """One step as the status writes it, and whether it has no timer."""
    if step.state is StepState.DONE:
        return f"{_DONE} {step.label} done", False
    if step.state is StepState.PASSED_OVER:
        return f"{_PASSED_OVER} {step.label} passed over", False
    held = runs.get((rnd.round_id, step.kind))
    if held is not None:
        due = held
    else:
        lead = leads.get(step.kind)
        due = rnd.scheduled_at + lead.offset if lead is not None else rnd.scheduled_at
    text = f"{step.label} due {discord_ts(due)}"
    lead = leads.get(step.kind)
    if held is not None or step.state is StepState.IN_HAND or (
        lead is not None and lead.without_timer
    ):
        return f"{_DUE} {text}", False
    if step.kind in left_to_advance:
        return f"{_BY_ADVANCE} {text} — run by `/test-mode advance`", False
    return f"{_NO_TIMER} {text} — no timer", True
