"""Weather's part of `/season status`: where each round stands in its forecasts, read from
weather's own state alone.

Core's `round_progress_read` hook asks each module for its progress of the rounds core hands it
[ARC-MOD-003]; core lays the status out and writes each step, and weather only says where each
step stands. Weather hands back, for each round, the heading "Forecasts" with no word of its own
for the round, and its steps in order: Phases 1 to 3 and the clean-up, or a mystery round's
notice and the clean-up, keyed by the kind each goes by with `/test-mode advance` (`ADVANCE_KINDS`).

A phase is done once drawn. A notice is done once it is up or has been given up, and one taken down
for a change to the round is still to come (`RoundPosts.given`). The clean-up is done once no
forecast, notice or note is up and Phase 3 is drawn or the race run; a mystery round's, once its
notice is not up and was given or the race has run. A step called, waiting to be posted or asked of
the change queue and not yet run is in hand, as is a clean-up whose posts are coming down. Any other step not done is
passed over where the round's race has been run (advance passes it over too), and pending
otherwise. While weather is off nothing is handed back.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from leaguebot.core.models.round_progress import RoundProgress, StepProgress, StepState
from leaguebot.core.services.rounds.active_rounds import ActiveRound
from leaguebot.framework.db.database import get_connection
from leaguebot.framework.services.posting.wake_up import awaited, marked_times
from leaguebot.weather.models.forecast_kinds import MYSTERY_NOTICE_POST
from leaguebot.weather.services.draw_guard import weather_enabled_on
from leaguebot.weather.services.round_phases import phases_drawn_on
from leaguebot.weather.services.draw_step import DRAW_STEP, phase_subject
from leaguebot.weather.services.test_mode_steps import (
    ADVANCE_KINDS,
    asked_steps,
    round_posts_on,
)
from leaguebot.weather.services.weather_rounds import round_subject, taken_down_early_of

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
    *queued* is the jobs the scheduler holds as (round, kind), which weather does not read, having
    no timer. Nothing is handed back while weather is off."""
    asked = await asked_steps(db_path)
    async with get_connection(db_path) as db:
        if not await weather_enabled_on(db):
            return {}
        ids = [r.round_id for r in rounds]
        done = await phases_drawn_on(db, ids)
        called = await awaited(db, DRAW_STEP)
        posts = await round_posts_on(db, ids)
        reached = await marked_times(db, MYSTERY_NOTICE_POST)
        early = await taken_down_early_of(db, {r.round_id: r.scheduled_at for r in rounds})

    progress: dict[int, RoundProgress] = {}
    for rnd in rounds:
        rid = rnd.round_id
        raced = rnd.scheduled_at <= now
        drawn = done[rid]
        of_round = posts[rid]
        mystery = rnd.format.upper() == "MYSTERY"

        def step(label: str, kind: str, is_done: bool, in_hand: bool) -> StepProgress:
            """A forecast or notice step: passed over where undone on a raced round."""
            if is_done:
                state = StepState.DONE
            elif in_hand:
                state = StepState.IN_HAND
            elif raced:
                state = StepState.PASSED_OVER
            else:
                state = StepState.PENDING
            return StepProgress(label, kind, state)

        def clean_up(is_over: bool) -> StepProgress:
            """The clean-up, done once nothing is up and *is_over* says no more is to come."""
            if of_round.coming_down or (rid, "cleanup") in asked or (of_round.up and rid in early):
                state = StepState.IN_HAND
            elif is_over and not of_round.up:
                state = StepState.DONE
            else:
                state = StepState.PENDING
            return StepProgress("Clean-up", ADVANCE_KINDS[8], state)

        steps: tuple[StepProgress, ...]
        if mystery:
            given = of_round.given(MYSTERY_NOTICE_POST, over=raced or rid in early)
            steps = (
                step("Mystery notice", "weather_p1", given,
                     MYSTERY_NOTICE_POST in of_round.waiting
                     or round_subject(rid) in reached or (rid, "notice") in asked),
                clean_up(given or raced),
            )
        else:
            steps = (
                *(
                    step(f"Phase {phase}", ADVANCE_KINDS[phase], drawn[phase],
                         phase_subject(rid, phase) in called or (rid, f"phase_{phase}") in asked)
                    for phase in (1, 2, 3)
                ),
                clean_up(drawn[3] or raced),
            )
        progress[rid] = RoundProgress(heading=HEADING, state=None, steps=steps)
    return progress
