"""The scheduler's lifecycle: starting it, pausing it, shutting it down, removing a job.

Split from `tests/core/test_round_jobs_scheduling.py` (#544), whose round scheduling
stayed in core.

**The service registers itself as the global only when it starts.** Constructing a second
service — a test, a reset — must not redirect jobs already firing at the running one.

**Cancelling something that is not scheduled is not an error.** A job that has already fired,
or was never armed, is the ordinary case for every cancellation; that is pinned, for each of
them, in `tests/core/test_round_jobs_cancels.py`.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

import leaguebot.framework.services.jobs.scheduler as scheduler_module
from leaguebot.framework.services.jobs.scheduler import SchedulerService


@pytest.fixture(autouse=True)
def _restore_global():
    before = scheduler_module._GLOBAL_SERVICE
    yield
    scheduler_module._GLOBAL_SERVICE = before


def _service():
    service = SchedulerService.__new__(SchedulerService)
    service._db_path = "/tmp/not-read.db"
    service._jobstore_path = "/tmp/not-read-jobs.db"
    service._scheduler = MagicMock()
    service._scheduler.running = False
    return service



# ---------------------------------------------------------------------------
# Starting
# ---------------------------------------------------------------------------


def test_starting_makes_the_service_the_one_jobs_reach():
    service = _service()

    service.start()

    assert scheduler_module._GLOBAL_SERVICE is service
    service._scheduler.start.assert_called_once()


def test_constructing_a_service_does_not_redirect_running_jobs(tmp_path):
    """Only `start` sets the global — a second service built for a reset or a test must not
    take jobs from the one already running."""
    running = _service()
    running.start()

    second = SchedulerService(str(tmp_path / "bot.db"), report=AsyncMock())
    try:
        assert scheduler_module._GLOBAL_SERVICE is running
    finally:
        # Released explicitly: Windows will not remove a SQLite file an engine still holds.
        second._scheduler._jobstores["default"].engine.dispose()


def test_paused_pauses_and_resumes_the_scheduler():
    """A running scheduler is paused for the block and resumed after it, and resumed too where
    the block raises, the error going on to the caller."""
    service = _service()
    service._scheduler.running = True

    with service.paused():
        service._scheduler.pause.assert_called_once_with()
        service._scheduler.resume.assert_not_called()
    service._scheduler.resume.assert_called_once_with()

    with pytest.raises(OSError, match="the disk is full"):
        with service.paused():
            raise OSError("the disk is full")
    assert service._scheduler.pause.call_count == 2
    assert service._scheduler.resume.call_count == 2


def test_a_stopped_scheduler_is_neither_paused_nor_resumed():
    """Resuming a scheduler nobody paused would start one the bot deliberately left down."""
    service = _service()

    with service.paused():
        pass

    service._scheduler.pause.assert_not_called()
    service._scheduler.resume.assert_not_called()


def _running(state=None):
    """A service whose scheduler is running, its pause and resume moving its state as
    APScheduler's do."""
    from apscheduler.schedulers.base import STATE_PAUSED, STATE_RUNNING

    service = _service()
    service._scheduler.running = True
    service._scheduler.state = STATE_RUNNING if state is None else state

    def _pause():
        service._scheduler.state = STATE_PAUSED

    def _resume():
        service._scheduler.state = STATE_RUNNING

    service._scheduler.pause.side_effect = _pause
    service._scheduler.resume.side_effect = _resume
    return service


def test_a_held_scheduler_stays_held_after_a_paused_block():
    """A restore is staged, so the scheduler is held; a backup copy then pauses it for its block.
    Leaving the block does not resume it: it stays held until released."""
    service = _running()

    service.hold()
    with service.paused():
        pass

    service._scheduler.pause.assert_called_once_with()
    service._scheduler.resume.assert_not_called()


def test_a_hold_taken_inside_a_paused_block_outlasts_it():
    """A backup copy pauses the scheduler for its block, and a restore is staged while the block is
    open, so the scheduler is held inside it. Leaving the block does not resume it: the hold owns
    the pause now. The release resumes it, once; a second release does nothing."""
    service = _running()

    with service.paused():
        service.hold()

    service._scheduler.pause.assert_called_once_with()
    service._scheduler.resume.assert_not_called()

    service.release()
    service.release()

    service._scheduler.resume.assert_called_once_with()


def test_a_release_inside_a_paused_block_leaves_the_resume_to_the_block():
    """A backup copy pauses the scheduler for its block, a restore staged meanwhile holds it, and
    the staging gives up while the copy still runs, so the hold is released inside the block. The
    release resumes nothing, since the copy is not done; leaving the block resumes the scheduler,
    once, and a further release does nothing."""
    service = _running()

    with service.paused():
        service.hold()
        service.release()
        service._scheduler.resume.assert_not_called()

    service._scheduler.resume.assert_called_once_with()
    service.release()
    service._scheduler.resume.assert_called_once_with()


@pytest.mark.parametrize(
    "state", ["running", "started paused", "not running"],
    ids=["running", "held by the start-up", "not running"],
)
def test_release_resumes_only_a_scheduler_the_hold_paused(state):
    """A running scheduler is paused by the hold and resumed by the release, once: a second
    release does nothing. One the start-up started paused is left paused by both, since only the
    start-up's last act may let its jobs run, and one not running is neither paused nor resumed."""
    from apscheduler.schedulers.base import STATE_PAUSED

    if state == "not running":
        service = _service()
    else:
        service = _running(STATE_PAUSED if state == "started paused" else None)

    service.hold()
    service.release()
    service.release()

    if state == "running":
        service._scheduler.pause.assert_called_once_with()
        service._scheduler.resume.assert_called_once_with()
    else:
        service._scheduler.pause.assert_not_called()
        service._scheduler.resume.assert_not_called()


def test_starting_a_running_scheduler_does_not_start_it_again():
    service = _service()
    service._scheduler.running = True

    service.start()

    service._scheduler.start.assert_not_called()


def test_shutting_down_stops_a_running_scheduler():
    service = _service()
    service._scheduler.running = True

    service.shutdown(wait=False)

    service._scheduler.shutdown.assert_called_once_with(wait=False)


def test_shutting_down_a_stopped_scheduler_does_nothing():
    service = _service()

    service.shutdown()

    service._scheduler.shutdown.assert_not_called()


# ---------------------------------------------------------------------------
# Removing a job
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cancel,args,job_id",
    [
        ("cancel_job", ("weather_p1_x",), "weather_p1_x"),
    ],
)
def test_a_cancellation_removes_its_job(cancel, args, job_id):
    service = _service()

    getattr(service, cancel)(*args)

    service._scheduler.remove_job.assert_called_once_with(job_id)
