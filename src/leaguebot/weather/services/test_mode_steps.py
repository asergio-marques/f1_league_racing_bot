"""Weather's steps for `/test-mode advance`: what of each round it still has to post or take down,
and what advance passes over, and how the review marks them, read from weather's own state alone.

Core's `pending_steps_read` hook asks each module which of the rounds it hands over have steps
still pending (architecture.md, "How modules and core fit together"). Weather answers from its own
switch, its own columns on `rounds` (`phase1_done` to `phase3_done`, `mystery_notice_given`), the forecasts it keeps and
the forecast changes still in hand on the change queue; core hands it the rounds as it reads them,
their format, race time and status, and orders what comes back. Weather reads a round's format
itself, from the round it is handed, to tell a mystery round's notice from Phase 1.

Weather's steps of a round are a mystery round's notice (0) until it is posted, or each of Phases 1
to 3 (1, 2, 3) not done, and the forecast clean-up (8) while a forecast of Phases 1 to 3, or a
mystery round's notice, stands. A
step of a round whose race has been run is passed over: the change queue drops a forecast for a
race already run as not due, so advance does not offer it, though it names it. The clean-up is
never passed over, and never a step already asked of the change queue and not yet run: the advance
that asked for it cancelled the scheduler's job, so the database alone would offer it again. A
round called off has one step only, its first forecast's (0 or 1), standing for the note of its
cancellation, while its race is ahead and neither a forecast nor the note is done. While
weather is off nothing of it is armed and nothing is handed back.

The review's marks of a round come through core's `review_marks_read` hook: Phases 1 to 3 and the
clean-up, or a mystery round's notice and the clean-up, each done (✅), pending with its job queued
or with no scheduler to ask (⏳), pending with no job (⚠️), or, where the round's race has been run,
passed over (⏭️). The clean-up is done once nothing of Phases 1 to 3 stands and Phase 3 has run or
the race has; a mystery round's, once its notice no longer stands and was given or the race has run.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import aiosqlite

from leaguebot.framework.db.database import get_connection
from leaguebot.weather.models.forecast_kinds import CLEAN_UP_PHASES, FORECAST, FORECAST_CLEAN_UP
from leaguebot.framework.services.queue.queue_records import unfinished
from leaguebot.core.services.rounds.active_rounds import ActiveRound
from leaguebot.core.services.test_mode.test_mode_service import (
    PASSED_OVER,
    ModuleSteps,
    PendingStep,
    ReviewMarks,
    phase_mark,
)
from leaguebot.weather.services.draw_guard import weather_enabled_on
from leaguebot.weather.services.round_phases import PhasesDrawn, phases_drawn_on

#: The step that takes the forecasts of Phases 1 to 3, or a mystery round's notice, down, a day after
#: the round.
CLEAN_UP_PHASE = 8

#: The kind of round job each of weather's advance phases is armed under, the one map weather's
#: wiring signs its kinds up from, inverted, so the register and these steps cannot drift.
ADVANCE_KINDS = {1: "weather_p1", 2: "weather_p2", 3: "weather_p3", CLEAN_UP_PHASE: "cleanup"}

#: The kind each of weather's steps is armed under: its advance phases, and a mystery round's
#: notice (0), armed as `weather_p1`, which its step tells from Phase 1 by the round's format.
_STEP_KINDS = {0: "weather_p1", **ADVANCE_KINDS}


async def _standing_forecasts(db: aiosqlite.Connection) -> set[int]:
    """The rounds with a forecast of Phase 1 to 3, or a mystery round's notice, still standing."""
    cursor = await db.execute(
        "SELECT DISTINCT round_id FROM forecast_messages "
        "WHERE phase_number IN (?, ?, ?, ?)",
        CLEAN_UP_PHASES,
    )
    return {int(row["round_id"]) for row in await cursor.fetchall()}


def _owed(rnd: ActiveRound, done: PhasesDrawn) -> list[int]:
    """The weather steps of *rnd* not done, in order: a mystery round's notice (0) until it is
    posted, or each of Phases 1 to 3 not done."""
    if rnd.format.upper() == "MYSTERY":
        return [] if done.first_done(mystery=True) else [0]
    return [phase for phase in (1, 2, 3) if not done[phase]]


async def pending_steps(
    db_path: str, rounds: Sequence[ActiveRound], *, now: datetime
) -> ModuleSteps:
    """Weather's pending steps of *rounds* as *now* stands, and those advance passes over.

    A step of a raced round (`scheduled_at` by *now*) is passed over, not pending; the clean-up is
    pending for any round while a forecast stands that no clean-up already in hand will take down.
    Nothing is handed back while weather is off.
    """
    async with get_connection(db_path) as db:
        if not await weather_enabled_on(db):
            return ModuleSteps(pending=[], passed_over=[])
        done = await phases_drawn_on(db, [r.round_id for r in rounds])
        standing = await _standing_forecasts(db)
    forecasts_in_hand = {
        (int(p["round_id"]), int(p["phase"])) for p in await unfinished(db_path, (FORECAST,))
    }
    clean_ups_in_hand = {
        int(p["round_id"]) for p in await unfinished(db_path, (FORECAST_CLEAN_UP,))
    }

    pending: list[PendingStep] = []
    passed_over: list[PendingStep] = []
    for rnd in rounds:
        raced = rnd.scheduled_at <= now
        if rnd.status == "CANCELLED" and not rnd.not_held:
            # A round called off is owed the note of its cancellation in its first forecast's
            # place, and nothing else: only while its race is ahead, nothing is drawn for it, and
            # the note is not given. Nothing of it is passed over, nor is a clean-up offered.
            first = 0 if rnd.format.upper() == "MYSTERY" else 1
            drawn = done[rnd.round_id]
            if (
                not raced and not drawn.first_done(mystery=first == 0) and not drawn.note_given
                and (rnd.round_id, first) not in forecasts_in_hand
            ):
                pending.append(PendingStep(rnd.round_id, first, _STEP_KINDS[first]))
            continue
        for phase in _owed(rnd, done[rnd.round_id]):
            if (rnd.round_id, phase) in forecasts_in_hand:
                continue
            (passed_over if raced else pending).append(
                PendingStep(rnd.round_id, phase, _STEP_KINDS[phase])
            )
        if rnd.round_id in standing and rnd.round_id not in clean_ups_in_hand:
            pending.append(PendingStep(rnd.round_id, CLEAN_UP_PHASE, _STEP_KINDS[CLEAN_UP_PHASE]))
    return ModuleSteps(pending=pending, passed_over=passed_over)


async def review_marks(
    db_path: str,
    rounds: Sequence[ActiveRound],
    *,
    now: datetime,
    queued: set[tuple[int, str]] | None,
) -> ReviewMarks:
    """Weather's marks of *rounds* for `/test-mode review`, as *now* stands; *queued* is the jobs
    the scheduler holds as (round, event type), None where there is no scheduler. Nothing is
    handed back while weather is off."""
    async with get_connection(db_path) as db:
        if not await weather_enabled_on(db):
            return {}
        done = await phases_drawn_on(db, [r.round_id for r in rounds])
        standing = await _standing_forecasts(db)

    marks: ReviewMarks = {}
    for rnd in rounds:
        rid = rnd.round_id
        raced = rnd.scheduled_at <= now
        drawn = done[rid]
        p1, p2, p3 = drawn[1], drawn[2], drawn[3]
        first = drawn.first_done(mystery=rnd.format.upper() == "MYSTERY")

        def mark(is_done: bool, event: str) -> str:
            """A step's mark: passed over where undone on a raced round."""
            if raced and not is_done:
                return PASSED_OVER
            return phase_mark(is_done, (rid, event), queued)

        if rnd.format.upper() == "MYSTERY":
            # A mystery round's notice is armed as `weather_p1`: weather's `ask_forecast` reads
            # the round's format as it fires.
            marks[rid] = [
                ("Notice", mark(first, "weather_p1")),
                (
                    "Cleanup",
                    phase_mark((first or raced) and rid not in standing, (rid, "cleanup"), queued),
                ),
            ]
        else:
            marks[rid] = [
                ("P1", mark(p1, "weather_p1")),
                ("P2", mark(p2, "weather_p2")),
                ("P3", mark(p3, "weather_p3")),
                (
                    "Cleanup",
                    phase_mark((p3 or raced) and rid not in standing, (rid, "cleanup"), queued),
                ),
            ]
    return marks
