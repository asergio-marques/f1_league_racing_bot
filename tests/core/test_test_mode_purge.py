"""`/test-mode purge` clears the bot's own stale posts and leaves every post a league relies on.

A purge deletes only the bot's messages, in the channels it covers, and spares every post any
part of the bot still holds a record of, in any season: the hub panel, lineups and calendars,
results and standings posts, verdicts, check-in calls, forecasts, the signup button, review
prompts and panels, and the queue's stop notices still standing. These pin what is held, how the
channels are chosen, and the change that carries the deletions out.
"""
from __future__ import annotations

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations

# ── The stop notices still standing ───────────────────────────────────────


@pytest.mark.xfail(strict=True, reason="#753: queue_records has no notice_message_ids_on yet")
async def test_notice_message_ids_on_returns_standing_stop_notices(tmp_path):
    """A stop notice stands while its job is stopped, and the purge must leave it.

    A job stopped on a running change keeps its notice; a job since cleared, and a job of a
    change since discarded, keep only a stale record of theirs, which is not a notice standing.
    """
    from leaguebot.framework.services.queue.queue_records import notice_message_ids_on

    path = str(tmp_path / "league.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        for change_id, state, done_at, notice in (
            (1, "RUNNING", None, 9001),
            (2, "DONE", "2026-12-01T10:00:00+00:00", 9002),
            (3, "DISCARDED", None, 9003),
            (4, "RUNNING", None, None),
        ):
            await db.execute(
                "INSERT INTO queued_changes (id, kind, dedup_key, payload, origin, state, what) "
                "VALUES (?, 'core.test', 'core.test', '{}', 'MEMBER', ?, 'a test change')",
                (change_id, state),
            )
            await db.execute(
                "INSERT INTO queued_change_steps (change_id, position, name, done_at, tries, "
                "failing_since, last_failure, notice_message_id, notice_channel_id) "
                "VALUES (?, 0, 'post', ?, 1, '2026-12-01T09:00:00+00:00', 'refused', ?, ?)",
                (change_id, done_at, notice, None if notice is None else 500),
            )
        await db.commit()

        standing = await notice_message_ids_on(db)

    assert set(standing) == {9001}
