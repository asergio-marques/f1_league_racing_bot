"""Attendance's part of `/season status` (#717): where each round stands in its check-in, read from
attendance's own state alone and handed to core through the `round_progress_read` hook.

Attendance hands back, for each round, its heading, the check-in's word (not called yet, open,
closed, cleared) and its steps: the call, the last notice (left out where the league set it to 0),
the deadline and the clean-up, each done, pending or in hand on the change queue, keyed by the kind
of job it is armed under."""

from __future__ import annotations

import pytest

from tests.attendance.test_attendance_test_mode_steps import AHEAD, NOW, _seed
from tests.support.season_status import CHECK_IN, CLEARED, CLOSED, NOT_CALLED_YET, OPEN


def _round():
    """Round 1 as core reads it and hands it to each module."""
    from leaguebot.core.models.round import read_scheduled_at
    from leaguebot.core.services.rounds.active_rounds import ActiveRound

    return ActiveRound(
        round_id=1, round_number=1, division_id=1, division_name="Division A", format="NORMAL",
        track_name="Bahrain", scheduled_at=read_scheduled_at(AHEAD), status="NOT_RUN",
    )


def _steps(
    call: str, last_notice: str | None, deadline: str, clean_up: str
) -> list[tuple[str, str, str]]:
    """A round's check-in steps as (label, kind, the name of its state): the call, the last notice
    (left out where *last_notice* is None), the deadline and the clean-up."""
    steps = [("Call", "rsvp_notice", call)]
    if last_notice is not None:
        steps.append(("Last notice", "rsvp_last_notice", last_notice))
    return steps + [("Deadline", "rsvp_deadline", deadline), ("Clean-up", "rsvp_cleanup", clean_up)]


@pytest.mark.parametrize("state, word, steps", [
    pytest.param({}, NOT_CALLED_YET, _steps("PENDING", "PENDING", "PENDING", "PENDING"),
                 id="no call posted"),
    pytest.param({"in_hand": ("attendance.check_in.call",)}, NOT_CALLED_YET,
                 _steps("IN_HAND", "PENDING", "PENDING", "PENDING"),
                 id="the call in hand on the change queue"),
    pytest.param({"call": True}, OPEN, _steps("DONE", "PENDING", "PENDING", "PENDING"),
                 id="the call posted"),
    pytest.param({"call": True, "in_hand": ("attendance.check_in.last_notice",)}, OPEN,
                 _steps("DONE", "IN_HAND", "PENDING", "PENDING"),
                 id="the last notice in hand on the change queue"),
    pytest.param({"call": True, "last_notice": True, "in_hand": ("attendance.check_in.deadline",)},
                 OPEN, _steps("DONE", "DONE", "IN_HAND", "PENDING"),
                 id="the deadline in hand on the change queue"),
    pytest.param({"call": True, "last_notice_hours": 0}, OPEN,
                 _steps("DONE", None, "PENDING", "PENDING"),
                 id="the call posted, with no last notice set"),
    pytest.param({"call": True, "last_notice": True, "deadline_marked": True}, CLOSED,
                 _steps("DONE", "DONE", "DONE", "PENDING"), id="the deadline marked as run"),
    pytest.param({"call": True, "deadline_marked": True}, CLOSED,
                 _steps("DONE", "PASSED_OVER", "DONE", "PENDING"),
                 id="the deadline run with no last notice ever sent"),
    pytest.param({"call": True, "last_notice": True, "announced": True}, CLOSED,
                 _steps("DONE", "DONE", "DONE", "PENDING"),
                 id="the deadline's announcement posted"),
    pytest.param({"call": True, "last_notice": True, "deadline_marked": True,
                  "in_hand": ("attendance.check_in.clean_up",)}, CLOSED,
                 _steps("DONE", "DONE", "DONE", "IN_HAND"),
                 id="the clean-up in hand on the change queue"),
    pytest.param({"cleared": True}, CLEARED, _steps("DONE", "DONE", "DONE", "DONE"),
                 id="the check-in taken down"),
    pytest.param({"cleared": True, "last_notice_hours": 0}, CLEARED,
                 _steps("DONE", None, "DONE", "DONE"),
                 id="the check-in taken down, with no last notice set"),
    pytest.param({"attendance_on": False, "call": True}, None, None, id="attendance off"),
])
async def test_attendance_hands_the_status_its_own_progress(tmp_path, state, word, steps) -> None:
    """It is noon on 12 October 2026, and round 1 (Bahrain) races in a week. Attendance hands back
    its progress of the round headed Check-in: "not called yet" until the call is posted, "open"
    while it stands, "closed" once the deadline has run (marked, or its announcement posted) and
    "cleared" once the check-in is taken down; and its steps, the call (kind `rsvp_notice`), the
    last notice (`rsvp_last_notice`, left out where the league set it to 0), the deadline
    (`rsvp_deadline`) and the clean-up (`rsvp_cleanup`). A step is done once run, all four once the
    check-in is taken down; a last notice the deadline ran before is passed over; a step asked of
    the change queue and not yet run is in hand; any other is pending. While attendance is off, it
    hands back nothing."""
    from leaguebot.attendance.services.hooks.round_progress import round_progress

    db_path = str(tmp_path / "attendance_progress.db")
    await _seed(db_path, **state)

    handed_back = await round_progress(db_path, [_round()], now=NOW, queued=set())

    if word is None:
        assert handed_back == {}
        return
    assert list(handed_back) == [1]
    progress = handed_back[1]
    assert progress.heading == CHECK_IN
    assert progress.state == word
    assert [(s.label, s.kind, s.state.name) for s in progress.steps] == steps
    assert progress.sessions == ()
