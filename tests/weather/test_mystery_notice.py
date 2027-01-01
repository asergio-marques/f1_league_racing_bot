"""What is fixed of a mystery round: the words of its notice, and its check-in timers.

Covers these cases:
  1. mystery_notice_message() exact content
  2. cancel_round with no job stored removes none
  3. a MYSTERY round's check-in leads arm RSVP jobs as any other format's do

When the notice goes up and comes down is in `test_mystery_notice_post.py`. A round's arming and
cancelling (2 and 3) are core's round jobs' (`RoundJobs`, #544), over the framework's scheduler.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from leaguebot.weather.utils.message_builder import mystery_notice_message
from leaguebot.core.models.round import Round, RoundFormat
from tests.support.round_jobs import check_in_leads, round_jobs_over


# ---------------------------------------------------------------------------
# 1. mystery_notice_message content
# ---------------------------------------------------------------------------

class TestMysteryNoticeMessage:

    def test_exact_content(self):
        expected = (
            "🏁 **Weather Forecast**\n"
            "**Track**: Mystery\n"
            "Conditions are unknown to all — weather will be determined by the game at race time."
        )
        assert mystery_notice_message() == expected

    def test_no_role_mention(self):
        assert "<@&" not in mystery_notice_message()

    def test_it_names_no_horizon(self):
        """It posts at the phase 1 horizon and says so nowhere (issue #112).

        Already true when the three phase messages were not, this being fixed text that never
        described its own timing. Asserted so that a later edit reaching for the wording the
        other three lost does not reintroduce it here.
        """
        notice = mystery_notice_message()
        for horizon in ("days out", "hours out", "T−5", "T-5", "T−2", "T-2"):
            assert horizon not in notice

    def test_it_carries_no_phase_description(self):
        """It stands for no phase's forecast, so it is titled by none of the three.

        The mystery template declares no ``phase_description`` field either — the carve-out
        the weather specification names [WTH-MYS-004], pinned on the textual side.
        """
        from leaguebot.weather.utils.message_builder import PHASE_DESCRIPTIONS

        notice = mystery_notice_message()
        for description in PHASE_DESCRIPTIONS.values():
            assert description not in notice


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_scheduler_no_db():
    """Instantiate SchedulerService bypassing __init__ (no real APScheduler needed)."""
    from leaguebot.framework.services.jobs.scheduler import SchedulerService
    svc = SchedulerService.__new__(SchedulerService)
    svc._db_path = ":memory:"
    mock_sched = MagicMock()
    mock_sched.add_job = MagicMock()
    mock_sched.remove_job = MagicMock()
    mock_sched.get_jobs = MagicMock(return_value=[])
    svc._scheduler = mock_sched
    return svc



def _round_jobs(svc):
    """Core's round jobs over *svc*, built as the builder builds them."""
    from leaguebot.core.services.rounds.round_jobs import RoundJobs

    return RoundJobs(svc, svc._db_path)


def _future_round(round_id: int, fmt: RoundFormat) -> Round:
    """Round on 1 June 2099, so all RSVP job fire-times are still pending at `NOW`."""
    return Round(
        id=round_id,
        division_id=1,
        round_number=1,
        format=fmt,
        track_name=None if fmt == RoundFormat.MYSTERY else "Bahrain",
        scheduled_at=datetime(2099, 6, 1, 14, 0, 0, tzinfo=timezone.utc),
    )


# ---------------------------------------------------------------------------
# 2. cancel_round with no job stored
# ---------------------------------------------------------------------------

class TestCancelRoundIncludesMystery:

    def test_no_jobs_removed_when_jobstore_empty(self):
        svc = _make_scheduler_no_db()
        svc._scheduler.get_jobs.return_value = []
        round_jobs_over(svc, svc._db_path).cancel_round(7)
        svc._scheduler.remove_job.assert_not_called()


#: The moment the check-in is armed against, a month before `_future_round`'s.
NOW = datetime(2099, 5, 1, 14, 0, 0, tzinfo=timezone.utc)

# ---------------------------------------------------------------------------
# 3. a MYSTERY round's check-in leads arm RSVP jobs identical to any other
#    round format's
# ---------------------------------------------------------------------------

def _arm_check_in(svc, round_id: int, fmt: RoundFormat) -> None:
    """A round of *fmt* armed with attendance's check-in leads (call 3 days, last notice 24
    hours, deadline 2 hours before), against `NOW`."""
    _round_jobs(svc).arm_leads(
        _future_round(round_id, fmt), check_in_leads(notice_days=3), 1, 1, NOW
    )


class TestScheduleAttendanceRoundMystery:
    """A MYSTERY round's check-in leads are armed identically to any other format's."""

    @pytest.mark.parametrize(
        "expected_id",
        [
            "rsvp_notice_s1_d1_r1_id5",
            "rsvp_deadline_s1_d1_r1_id5",
            "rsvp_last_notice_s1_d1_r1_id5",
        ],
        ids=["notice", "deadline", "last_notice_when_enabled"],
    )
    def test_mystery_creates_each_rsvp_job(self, expected_id):
        svc = _make_scheduler_no_db()
        _arm_check_in(svc, 5, RoundFormat.MYSTERY)
        job_ids = [c.kwargs.get("id", "") for c in svc._scheduler.add_job.call_args_list]
        assert expected_id in job_ids

    def test_mystery_creates_same_rsvp_job_count_as_normal(self):
        """MYSTERY and NORMAL round must produce identical RSVP job counts."""
        svc = _make_scheduler_no_db()
        _arm_check_in(svc, 10, RoundFormat.MYSTERY)
        mystery_count = svc._scheduler.add_job.call_count

        svc._scheduler.add_job.reset_mock()
        _arm_check_in(svc, 11, RoundFormat.NORMAL)
        normal_count = svc._scheduler.add_job.call_count

        assert mystery_count == normal_count
