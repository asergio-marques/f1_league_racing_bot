"""Attendance's part of `/season status`: where each round stands in its check-in, read from
attendance's own state alone.

Core's `round_progress_read` hook asks each module for its progress of the rounds core hands it
(architecture.md, "How modules and core fit together"); core lays the status out and writes each
step, and attendance only says where each stands. Attendance hands back, for each round, the
heading "Check-in", the check-in's word (not called yet, open, closed once the deadline has run,
cleared once it is taken down) and its steps in order: the call, the last notice (left out where
the league set it to 0), the deadline and the clean-up, keyed by the kind of job each is armed
under.

A step is done once run, and all four are once the check-in is taken down. A step asked of the
change queue and not yet run is in hand, which counts as holding its timer, though the advance
that asked for it cancelled its scheduler job. A last notice the deadline has overtaken, never
sent, is passed over: it is never owed once the deadline has run, and no re-arm could bring it
back. Any other step is pending. A round called off is left to core, which lists it as called off. While attendance
is off nothing of it is armed and nothing is handed back.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from leaguebot.attendance.services.hooks.test_mode_steps import (
    ADVANCE_KINDS,
    check_in_state,
    check_ins_in_hand,
    deadline_has_run,
)
from leaguebot.core.models.round_progress import RoundProgress, StepProgress, StepState
from leaguebot.core.services.rounds.active_rounds import ActiveRound

#: The heading of attendance's lines of the status, and the check-in's word at each stage.
HEADING = "\U0001f4cb Check-in"
NOT_CALLED_YET = "\U0001f4a4 not called yet"
OPEN = "\U0001f4ec open"
CLOSED = "\U0001f510 closed"
CLEARED = "\U0001f9f9 cleared"


async def round_progress(
    db_path: str,
    rounds: Sequence[ActiveRound],
    *,
    now: datetime,
    queued: set[tuple[int, str]],
) -> dict[int, RoundProgress]:
    """Attendance's progress of *rounds* for `/season status`, by round id. It passes nothing
    over, so *now* judges nothing, and *queued*, the jobs the scheduler holds, is judged by core:
    nothing is handed back while attendance is off."""
    round_ids = [r.round_id for r in rounds]
    state = await check_in_state(db_path, round_ids)
    if state is None:
        return {}
    last_notice_on, cleared, calls = state
    in_hand = await check_ins_in_hand(db_path)

    progress: dict[int, RoundProgress] = {}
    for rnd in rounds:
        rid = rnd.round_id
        if rnd.status == "CANCELLED" and not rnd.not_held:
            continue
        call = calls.get(rid)
        taken_down = rid in cleared

        deadline_run = call is not None and deadline_has_run(call)

        def step(label: str, phase: int, is_done: bool, overtaken: bool = False) -> StepProgress:
            """A check-in step: done once run, in hand where asked of the change queue, passed
            over where the deadline has overtaken it."""
            if taken_down or is_done:
                state_of = StepState.DONE
            elif (rid, phase) in in_hand:
                state_of = StepState.IN_HAND
            elif overtaken:
                state_of = StepState.PASSED_OVER
            else:
                state_of = StepState.PENDING
            return StepProgress(label, ADVANCE_KINDS[phase], state_of)

        steps = [step("Call", 5, call is not None)]
        if last_notice_on:
            steps.append(step(
                "Last notice", 6, call is not None and bool(call[1]), overtaken=deadline_run
            ))
        steps += [step("Deadline", 7, deadline_run), step("Clean-up", 9, False)]
        if taken_down:
            word = CLEARED
        elif call is None:
            word = NOT_CALLED_YET
        else:
            word = CLOSED if deadline_run else OPEN
        progress[rid] = RoundProgress(HEADING, word, tuple(steps))
    return progress
