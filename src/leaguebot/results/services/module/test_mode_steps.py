"""Results' step for `/test-mode advance`: whether a round's result submission is still to open,
and how the review marks it, read from results' own state alone.

Core's `pending_steps_read` hook asks each module which of the rounds it hands over have steps
still pending (architecture.md, "How modules and core fit together"). Results answers from its own
switch, the session results it keeps and the submission changes still in hand on the change queue;
core hands it the rounds as it reads them, their status among it, and orders what comes back.

A round's result submission (4) is pending while the round is not yet run or is awaiting its
results, no session's results stand and no submission is already asked of the change queue: it
never comes from the job store, so database state alone says it is due, whatever the round's
format. Of a round called off (cancelled, and not ended as not held) it hands back the same step
while no note of the round is recorded in `called_off_notes`, its cancellation notes are not
already asked of the change queue, and its division has a results or a standings channel set:
advance asks the notes in the submission's place (#757). A note never posted leaves no record, so
a division with neither channel would be offered the step on every advance and hold up the rounds
behind it; it is not offered. Where a channel is set but both notes were discarded, the step is
offered again and the notes are tried again.
Results passes nothing over, and while it is off nothing of it is armed and nothing is handed
back.

The review's mark of a round comes through core's `review_marks_read` hook: its result submission
is finalized (✅) once the round is final, pending review (⏸️) once a session's results stand, and
otherwise pending with its job queued or with no scheduler to ask (⏳), or with no job (⚠️).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import aiosqlite

from leaguebot.framework.db.database import get_connection, tuple_rows_in
from leaguebot.framework.services.queue.queue_records import unfinished
from leaguebot.core.services.rounds.active_rounds import ActiveRound
from leaguebot.core.services.test_mode.test_mode_service import (
    ModuleSteps,
    PendingStep,
    ReviewMarks,
    phase_mark,
)
from leaguebot.results.services.module.module_switch_settings import results_enabled_on
from leaguebot.results.services.publishing.cancellation_notice import CANCELLED_NOTICE_KIND
from leaguebot.results.services.submission.round_start import ROUND_START_KIND
from leaguebot.results.services.submission.submission_changes import KIND as SUBMISSION_OPEN

#: The phase of the result submission, and the statuses a round stands at while it is still due.
SUBMISSION_PHASE = 4
_DUE_STATUSES = frozenset({"NOT_RUN", "AWAITING_RESULTS"})


async def _with_results(db: aiosqlite.Connection, round_ids: Sequence[int]) -> set[int]:
    """The rounds of *round_ids* that have at least one session's results standing."""
    return {
        int(r[0])
        for r in await tuple_rows_in(
            db,
            "SELECT DISTINCT round_id FROM session_results "
            "WHERE status = 'ACTIVE' AND round_id IN ({marks})",
            round_ids,
        )
    }


async def _with_notes(db: aiosqlite.Connection, round_ids: Sequence[int]) -> set[int]:
    """The rounds of *round_ids* whose cancellation note stands recorded."""
    return {
        int(r[0])
        for r in await tuple_rows_in(
            db,
            "SELECT DISTINCT round_id FROM called_off_notes WHERE round_id IN ({marks})",
            round_ids,
        )
    }


async def _with_a_note_channel(db: aiosqlite.Connection, division_ids: Sequence[int]) -> set[int]:
    """The divisions of *division_ids* with a results or a standings channel set, where a
    cancellation note can be posted at all."""
    return {
        int(r[0])
        for r in await tuple_rows_in(
            db,
            "SELECT division_id FROM division_results_config WHERE "
            "(results_channel_id IS NOT NULL OR standings_channel_id IS NOT NULL) "
            "AND division_id IN ({marks})",
            division_ids,
        )
    }


async def pending_steps(
    db_path: str, rounds: Sequence[ActiveRound], *, now: datetime
) -> ModuleSteps:
    """Results' pending steps of *rounds*. It passes nothing over, so *now* judges nothing;
    nothing is handed back while results is off."""
    async with get_connection(db_path) as db:
        if not await results_enabled_on(db):
            return ModuleSteps(pending=[])
        with_results = await _with_results(db, [r.round_id for r in rounds])
        with_notes = await _with_notes(db, [r.round_id for r in rounds])
        with_channel = await _with_a_note_channel(db, [r.division_id for r in rounds])
    # Rounds whose submission, or whose cancellation notes, an earlier advance asked of the queue
    # and which it has not carried out yet: the database alone would offer the round start again.
    in_hand = {
        int(p["round_id"])
        for p in await unfinished(db_path, (SUBMISSION_OPEN, CANCELLED_NOTICE_KIND))
    }
    return ModuleSteps(
        pending=[
            PendingStep(r.round_id, SUBMISSION_PHASE, ROUND_START_KIND)
            for r in rounds
            if r.round_id not in in_hand
            and (
                (r.status in _DUE_STATUSES and r.round_id not in with_results)
                or (
                    r.status == "CANCELLED" and not r.not_held and r.round_id not in with_notes
                    and r.division_id in with_channel
                )
            )
        ]
    )


async def review_marks(
    db_path: str,
    rounds: Sequence[ActiveRound],
    *,
    now: datetime,
    queued: set[tuple[int, str]] | None,
) -> ReviewMarks:
    """Results' marks of *rounds* for `/test-mode review`; *queued* is the jobs the scheduler holds
    as (round, event type), None where there is no scheduler. It marks nothing by *now*, and
    nothing is handed back while results is off."""
    async with get_connection(db_path) as db:
        if not await results_enabled_on(db):
            return {}
        with_results = await _with_results(db, [r.round_id for r in rounds])
    marks: ReviewMarks = {}
    for rnd in rounds:
        if rnd.status == "FINAL":
            mark = "✅ finalized"
        elif rnd.round_id in with_results:
            mark = "⏸️ pending review"
        else:
            mark = phase_mark(False, (rnd.round_id, "results"), queued)
        marks[rnd.round_id] = [("Results", mark)]
    return marks
