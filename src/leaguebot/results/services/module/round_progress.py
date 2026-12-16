"""Results' part of `/season status`: where each round stands in its results, read from results'
own state alone.

Core's `round_progress_read` hook asks each module for its progress of the rounds core hands it
(architecture.md, "How modules and core fit together"); core lays the status out and writes each
step, and results only says where each stands. Results hands back, for each round, the heading
"Results", the round's stage in words (not open yet, results to enter, in reports, in appeals,
final), its result submission as the one step while the submission is still to open, and from the
opening on each of the round's sessions by name: in where its results stand, not held where
entered as not held, pending where not yet entered. Results reads its own `session_results` and
takes the round's format and stage from the round core hands it; its sessions, their order and
their names are the ones the results review uses, not core's. A round ended because every
session was entered as not held reads "not held", and a round the league called off is left to
core, which lists it as called off.

While results is off nothing of its submission is armed, but each round's start still is, and it
is the round's one way off Not run: results then hands back, for each round, the heading "Round
start" and its one step, Start, keyed by the same kind. A step asked of the change queue and not
yet run is in hand, which counts as holding its timer.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from leaguebot.core.models.round import RoundFormat
from leaguebot.core.models.round_progress import (
    RoundProgress,
    SessionProgress,
    SessionState,
    StepProgress,
    StepState,
)
from leaguebot.core.services.rounds.active_rounds import ActiveRound
from leaguebot.framework.db.database import get_connection, tuple_rows_in
from leaguebot.framework.services.queue.queue_records import unfinished
from leaguebot.results.services.module.module_switch_settings import results_enabled_on
from leaguebot.results.services.submission.result_submission_service import get_sessions_for_format
from leaguebot.results.services.submission.round_start import ROUND_START_KIND
from leaguebot.results.services.submission.submission_changes import KIND as SUBMISSION_OPEN
from leaguebot.results.utils.results_formatter import format_session_label

#: The headings of results' lines of the status: its results, and the round's start alone.
HEADING = "\U0001f3c1 Results"
START_HEADING = "\U0001f3c1 Round start"

#: The round's stage in words, by the status a round stands at.
_STAGES = {
    "NOT_RUN": "\U0001f512 not open yet",
    "AWAITING_RESULTS": "✍️ results to enter",
    "AWAITING_REPORT_VERDICTS": "\U0001f6a9 in reports",
    "AWAITING_APPEAL_VERDICTS": "⚖️ in appeals",
    "FINAL": "\U0001f3c6 final",
}
_NOT_HELD_STAGE = "➖ not held"


async def round_progress(
    db_path: str,
    rounds: Sequence[ActiveRound],
    *,
    now: datetime,
    queued: set[tuple[int, str]],
) -> dict[int, RoundProgress]:
    """Results' progress of *rounds* for `/season status`, by round id. *now* and *queued* judge
    nothing here: core judges a step's timer by *queued*, and results asks the change queue alone
    for a submission in hand. While results is off each round hands back its start alone."""
    in_hand = {int(p["round_id"]) for p in await unfinished(db_path, (SUBMISSION_OPEN,))}
    async with get_connection(db_path) as db:
        on = await results_enabled_on(db)
        entered = {
            (int(r[0]), str(r[1])): str(r[2])
            for r in await tuple_rows_in(
                db,
                "SELECT round_id, session_type, status FROM session_results "
                "WHERE round_id IN ({marks})",
                [r.round_id for r in rounds],
            )
        } if on else {}

    progress: dict[int, RoundProgress] = {}
    for rnd in rounds:
        rid = rnd.round_id
        called_off = rnd.status == "CANCELLED" and not rnd.not_held
        if called_off:
            continue
        if not on:
            if rnd.status == "NOT_RUN":
                state = StepState.IN_HAND if rid in in_hand else StepState.PENDING
            else:
                state = StepState.DONE
            progress[rid] = RoundProgress(
                START_HEADING, None, (StepProgress("Start", ROUND_START_KIND, state),)
            )
        elif rnd.status == "NOT_RUN":
            state = StepState.IN_HAND if rid in in_hand else StepState.PENDING
            progress[rid] = RoundProgress(
                HEADING, _STAGES["NOT_RUN"], (StepProgress("Submission", ROUND_START_KIND, state),)
            )
        else:
            is_sprint = rnd.format.upper() == RoundFormat.SPRINT.value
            sessions = tuple(
                SessionProgress(
                    format_session_label(session, is_sprint=is_sprint),
                    _session_state(entered.get((rid, session.value))),
                )
                for session in get_sessions_for_format(RoundFormat(rnd.format.upper()))
            )
            progress[rid] = RoundProgress(
                HEADING,
                _NOT_HELD_STAGE if rnd.status == "CANCELLED" else _STAGES[rnd.status],
                (),
                sessions,
            )
    return progress


def _session_state(stored: str | None) -> SessionState:
    """A session's state from its stored status: ACTIVE is in, CANCELLED not held, no row
    pending."""
    if stored is None:
        return SessionState.PENDING
    return SessionState.IN if stored == "ACTIVE" else SessionState.NOT_HELD
