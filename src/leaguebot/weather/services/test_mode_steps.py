"""Weather's steps for `/test-mode advance`: what of each round it still has to post or take down,
and what advance passes over, read from weather's own state alone.

Core's `pending_steps_read` hook asks each module which of the rounds it hands over have steps
still pending (architecture.md, "How modules and core fit together"). Weather answers from its own
switch, its own columns on `rounds` (`phase1_done` to `phase3_done`, `mystery_notice_given`), the forecasts it keeps and
the forecast changes still in hand on the change queue; core hands it the rounds as it reads them,
their format, race time and status, and orders what comes back. Weather reads a round's format
itself, from the round it is handed, to tell a mystery round's notice from Phase 1.

Weather's steps of a round are a mystery round's notice (0) until it is posted, or each of Phases 1
to 3 (1, 2, 3) not done, and the forecast clean-up (8) while a forecast of Phases 1 to 3, a
mystery round's notice or an invalidation notice stands. A
step of a round whose race has been run is passed over: the change queue drops a forecast for a
race already run as not due, so advance does not offer it, though it names it. The clean-up is
never passed over, and never a step already asked of the change queue and not yet run: the advance
that asked for it cancelled the scheduler's job, so the database alone would offer it again. A
round called off has one step only, its first forecast's (0 or 1), standing for the note of its
cancellation, while its race is ahead and neither a forecast nor the note is done. While
weather is off nothing of it is armed and nothing is handed back.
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
    ModuleSteps,
    PendingStep,
)
from leaguebot.weather.services.draw_guard import weather_enabled_on
from leaguebot.weather.services.round_phases import PhasesDrawn, phases_drawn_on

#: The step that takes the forecasts of Phases 1 to 3, a mystery round's notice or an invalidation
#: notice down, a day after the round.
CLEAN_UP_PHASE = 8

#: The kind of round job each of weather's advance phases is armed under, the one map weather's
#: wiring signs its kinds up from, inverted, so the register and these steps cannot drift.
ADVANCE_KINDS = {1: "weather_p1", 2: "weather_p2", 3: "weather_p3", CLEAN_UP_PHASE: "cleanup"}

#: The kind each of weather's steps is armed under: its advance phases, and a mystery round's
#: notice (0), armed as `weather_p1`, which its step tells from Phase 1 by the round's format.
_STEP_KINDS = {0: "weather_p1", **ADVANCE_KINDS}


async def standing_forecasts(db: aiosqlite.Connection) -> set[int]:
    """The rounds with a forecast of Phase 1 to 3, a mystery round's notice or an invalidation
    notice still standing."""
    cursor = await db.execute(
        "SELECT DISTINCT round_id FROM forecast_messages "
        "WHERE phase_number IN (?, ?, ?, ?, ?)",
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
        standing = await standing_forecasts(db)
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
