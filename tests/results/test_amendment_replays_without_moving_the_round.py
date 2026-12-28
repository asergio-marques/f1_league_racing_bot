"""An amendment replays a round's review stages without moving the round (#345, #439).

The replay reuses the report and appeal *screens* wholesale — the same views, the same staging.
What it must **not** reuse is the part of each first-pass approval that moves the round on or
publishes as it goes, because an amended round has already been everywhere it is going:

- the report approval sets `AWAITING_APPEAL_VERDICTS`, reposts the round, announces its penalties
  and runs the attendance jobs;
- the appeals approval sets `FINAL`, refreshes the division's status, and may wind the season down.

Replaying those against a settled round would send it backwards through states it left weeks
ago, could finish a division or wind down a season a second time, and would publish a round
half-amended — which an amendment abandoned part-way could then not take back.

So an amendment's two stages are changes of their own kinds on the queue (#439, slice 2),
`results.amendment.reports.approve` and `results.amendment.appeals.approve`, carried out by
`results/services/round_amendment/amendment_stage_changes.py`. These tests pin that split, and the
jobs the report stage leaves out.

`test_amendment_stage_changes.py` runs the stages through the queue and counts rows; this pins which
jobs a stage can run at all. The change types are read from a queue the real builder
(`register_change_types`) has registered them on, as the bot registers them.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.support.change_queue import attach_queue, league_double

REPORTS = "results.amendment.reports.approve"
APPEALS = "results.amendment.appeals.approve"

NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)


def _change_type(tmp_path: Path, kind: str) -> Any:
    """The change type of *kind*, as the builder registers it on the bot's queue."""
    bot = league_double(str(tmp_path / "league.db"))
    queue = attach_queue(bot, str(tmp_path / "league.db"), now=NOW)
    return queue._type(kind)


#: The jobs that publish, move a round on or run the attendance after a review.
PUBLISHING_JOBS = [
    "post_batch_notice",
    "post_session_results",
    "post_standings",
    "announce_verdict",
    "attendance_sheet",
    "plan_sanctions",
    "check_sanction",
    "apply_sanction",
    "sanction_roles",
    "announce_sanction",
    "refresh_lineup",
]


# ── The split ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", [REPORTS, APPEALS])
async def test_each_stage_of_an_amendment_is_a_change_of_its_own_kind(tmp_path, kind):
    """An amendment runs none of the first pass: its stages are kinds of their own, never a
    branch inside the first pass's approvals."""
    change_type = _change_type(tmp_path, kind)

    assert change_type.kind == kind
    assert "apply" in change_type.steps
    assert "close" in change_type.steps


# ── The report stage ──────────────────────────────────────────────────────


@pytest.mark.parametrize("job", PUBLISHING_JOBS)
async def test_the_amendments_report_stage_publishes_and_moves_nothing(tmp_path, job):
    """Nothing is published until the last stage, and the attendance is the last stage's.

    Anything posted here would stay posted if the amendment were then reverted — the revert
    restores the classification and the verdicts, not the channels or the attendance record.
    """
    assert job not in _change_type(tmp_path, REPORTS).steps


# ── The flags themselves ──────────────────────────────────────────────────


def test_the_state_carries_the_flags_and_defaults_to_a_first_pass():
    """Defaulting to False is what keeps every existing caller a first pass. Whether an
    amendment's reports are approved is read from its row's `reports_approved_at` (#439)."""
    from leaguebot.results.services.review.review_state import PenaltyReviewState

    state = PenaltyReviewState(
        round_id=1, division_id=1, submission_channel_id=1,
        session_types_present=[], db_path=":memory:", bot=None,
        queue=MagicMock(), server_config=AsyncMock(return_value=None), router=MagicMock(), attendance=MagicMock(),
    )

    assert state.is_amendment is False
