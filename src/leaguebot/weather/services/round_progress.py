"""Weather's part of `/season status`: where each round stands in its forecasts, read from
weather's own state alone.

Core's `round_progress_read` hook asks each module for its progress of the rounds core hands it
(architecture.md, "How modules and core fit together"); core lays the status out and writes each
step, and weather only says where each step stands. Weather hands back, for each round, the
heading "Forecasts" with no word of its own for the round, and its steps in order: Phases 1 to 3
and the clean-up, or a mystery round's notice and the clean-up, keyed by the kind of job each is
armed under.

A step is done once run. The clean-up is done once nothing of Phases 1 to 3 stands and Phase 3 has
run or the race has; a mystery round's, once its notice no longer stands and was given or the race
has run. A step asked of the change queue and not yet run is in hand, which counts as holding its
timer. Any other step not done is passed over where the round's race has been run (advance passes
it over: the change queue drops a forecast for a race already run as not due), and pending
otherwise. While weather is off nothing of it is armed and nothing is handed back.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from leaguebot.core.models.round_progress import RoundProgress, StepProgress, StepState
from leaguebot.core.services.rounds.active_rounds import ActiveRound
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.queue.queue_records import unfinished
from leaguebot.weather.models.forecast_kinds import FORECAST, FORECAST_CLEAN_UP
from leaguebot.weather.services.draw_guard import weather_enabled_on
from leaguebot.weather.services.round_phases import phases_drawn_on
from leaguebot.weather.services.test_mode_steps import ADVANCE_KINDS, standing_forecasts

#: The heading of weather's lines of the status.
HEADING = "\U0001f326️ Forecasts"


async def round_progress(
    db_path: str,
    rounds: Sequence[ActiveRound],
    *,
    now: datetime,
    queued: set[tuple[int, str]],
) -> dict[int, RoundProgress]:
    """Weather's progress of *rounds* for `/season status`, as *now* stands, by round id.
    *queued* is the jobs the scheduler holds as (round, kind), which core judges a step's timer by
    and weather does not read. Nothing is handed back while weather is off."""
    async with get_connection(db_path) as db:
        if not await weather_enabled_on(db):
            return {}
        done = await phases_drawn_on(db, [r.round_id for r in rounds])
        standing = await standing_forecasts(db)
    forecasts_in_hand = {
        (int(p["round_id"]), int(p["phase"])) for p in await unfinished(db_path, (FORECAST,))
    }
    clean_ups_in_hand = {
        int(p["round_id"]) for p in await unfinished(db_path, (FORECAST_CLEAN_UP,))
    }

    progress: dict[int, RoundProgress] = {}
    for rnd in rounds:
        rid = rnd.round_id
        raced = rnd.scheduled_at <= now
        drawn = done[rid]
        mystery = rnd.format.upper() == "MYSTERY"

        def phase_step(label: str, phase: int, is_done: bool) -> StepProgress:
            """A forecast step: in hand where asked of the change queue and not yet run, passed
            over where undone on a raced round."""
            if is_done:
                state = StepState.DONE
            elif (rid, phase) in forecasts_in_hand:
                state = StepState.IN_HAND
            elif raced:
                state = StepState.PASSED_OVER
            else:
                state = StepState.PENDING
            return StepProgress(label, ADVANCE_KINDS.get(phase, "weather_p1"), state)

        def clean_up(is_done: bool) -> StepProgress:
            """The clean-up: in hand where asked of the change queue and not yet run."""
            if is_done:
                state = StepState.DONE
            elif rid in clean_ups_in_hand:
                state = StepState.IN_HAND
            else:
                state = StepState.PENDING
            return StepProgress("Clean-up", ADVANCE_KINDS[8], state)

        steps: tuple[StepProgress, ...]
        if mystery:
            first = drawn.first_done(mystery=True)
            steps = (
                phase_step("Mystery notice", 0, first),
                clean_up((first or raced) and rid not in standing),
            )
        else:
            steps = (
                phase_step("Phase 1", 1, drawn[1]),
                phase_step("Phase 2", 2, drawn[2]),
                phase_step("Phase 3", 3, drawn[3]),
                clean_up((drawn[3] or raced) and rid not in standing),
            )
        progress[rid] = RoundProgress(heading=HEADING, state=None, steps=steps)
    return progress
