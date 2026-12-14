"""The standstill: while a restore is staged, the scheduler and the change queue are held together,
and resumed together where the staging comes to nothing (#826).

What the queue does while it stands still is pinned in `test_change_queue.py`, and the scheduler's
hold in `test_scheduler_lifecycle.py`; here, only that the service drives both.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

#: The reason the bot is stood still with, as restore staging gives it.
STOOD = "⛔ A restore is waiting: the bot takes nothing until it is restarted."
#: The reason restore staging stands the bot still with while it waits and copies, before it
#: restates it as `STOOD` (owner, 2026-12-14).
PREPARING = "⛔ A restore is being prepared: try again in a minute."


@pytest.mark.parametrize("queue_still", [True, False], ids=["queue still", "queue not still"])
async def test_stand_still_holds_the_scheduler_and_the_queue_and_resume_releases_both(queue_still):
    """Standing still holds the scheduler, then stands the queue still with the reason and the
    limit, and says what the queue said; meanwhile the service is active and carries the reason.
    Resuming resumes the queue and releases the scheduler, and the service is no longer active."""
    from leaguebot.framework.services.queue.standstill import Standstill

    calls = MagicMock()
    scheduler = calls.scheduler
    queue = calls.queue
    queue.stand_still = AsyncMock(return_value=queue_still)
    standstill = Standstill(scheduler, queue)
    assert standstill.active is False
    assert standstill.reason is None

    assert await standstill.stand_still(STOOD, limit=60) is queue_still

    assert standstill.active is True
    assert standstill.reason == STOOD
    assert [c[0] for c in calls.mock_calls] == ["scheduler.hold", "queue.stand_still"]
    queue.stand_still.assert_awaited_once_with(STOOD, limit=60)

    standstill.resume()

    assert standstill.active is False
    assert standstill.reason is None
    assert [c[0] for c in calls.mock_calls][2:] == ["queue.resume", "scheduler.release"]


@pytest.mark.xfail(strict=True, reason="#826: the standstill cannot yet restate why it stands still")
async def test_restating_the_reason_keeps_the_bot_still_and_tells_the_queue():
    """The bot stands still saying a restore is being prepared; once the restore is staged the
    reason is restated as a restore waiting. The service carries the new reason and stays active,
    the queue is told the new reason for its own refusals, and nothing is resumed or released."""
    from leaguebot.framework.services.queue.standstill import Standstill

    calls = MagicMock()
    queue = calls.queue
    queue.stand_still = AsyncMock(return_value=True)
    standstill = Standstill(calls.scheduler, queue)
    await standstill.stand_still(PREPARING, limit=60)
    assert standstill.reason == PREPARING

    standstill.restate(STOOD)

    assert standstill.active is True
    assert standstill.reason == STOOD
    assert [c[0] for c in calls.mock_calls][2:] == ["queue.restate"]
    queue.restate.assert_called_once_with(STOOD)
