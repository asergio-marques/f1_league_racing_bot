"""`/test-mode purge` clears the bot's own stale posts and leaves every post a league relies on.

A purge deletes only the bot's messages, in the channels it covers, and spares every post any
part of the bot still holds a record of, in any season: the hub panel, lineups and calendars,
results and standings posts, verdicts, check-in calls, forecasts, the signup button, review
prompts and panels, and the queue's stop notices still standing. These pin what is held, how the
channels are chosen, and the change that carries the deletions out.
"""
from __future__ import annotations

import importlib

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations
from tests.support.held_messages import held_on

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


# ── What each part holds ──────────────────────────────────────────────────

_POSTED_AT = "2026-11-20T18:00:00+00:00"


async def _seed_league(db) -> None:
    """Two seasons, so that what an earlier one holds is seen to count: season 1 completed with
    division 1, season 2 live with divisions 2 and 3, and a round in each of 1 and 2."""
    await db.execute(
        "INSERT INTO seasons (id, start_date, status, season_number) VALUES "
        "(1, '2026-01-10', 'COMPLETED', 1), (2, '2026-09-05', 'ACTIVE', 2)"
    )
    await db.execute(
        "INSERT INTO divisions (id, season_id, name, mention_role_id, status) VALUES "
        "(1, 1, 'Old', 11, 'FINISHED'), (2, 2, 'Pro', 12, 'ACTIVE'), (3, 2, 'Am', 13, 'ACTIVE')"
    )
    await db.execute(
        "INSERT INTO rounds (id, division_id, round_number, format, scheduled_at) VALUES "
        "(1, 1, 1, 'NORMAL', '2026-02-01T18:00:00+00:00'), "
        "(2, 2, 1, 'NORMAL', '2026-10-01T18:00:00+00:00')"
    )


async def _core_messages(db) -> frozenset[int]:
    """Core's: the hub panel, each division's lineup and calendar (division 3 has posted
    neither), a review prompt and the reports beneath it, and the stop notices. A stopped job's
    notice is held; a cleared job's is a stale record, not held."""
    await db.execute("INSERT INTO server_configs (id, hub_message_id) VALUES (1, 1001)")
    for division_id, lineup, calendar in ((1, 1011, 1012), (2, 1021, 1022)):
        await db.execute(
            "UPDATE divisions SET lineup_message_id = ?, calendar_message_id = ? WHERE id = ?",
            (lineup, calendar, division_id),
        )
    await db.execute(
        "INSERT INTO season_review_prompts (message_id, season_id, channel_id, reviewer_id, "
        "review, report_message_ids, posted_at) VALUES (1031, 2, 600, 700, 'placements', "
        "'[1032, 1033]', ?)",
        (_POSTED_AT,),
    )
    for change_id, state, done_at, notice in (
        (1, "RUNNING", None, 1041),
        (2, "DONE", _POSTED_AT, 1042),
    ):
        await db.execute(
            "INSERT INTO queued_changes (id, kind, dedup_key, payload, origin, state, what) "
            "VALUES (?, 'core.test', 'core.test', '{}', 'MEMBER', ?, 'a test change')",
            (change_id, state),
        )
        await db.execute(
            "INSERT INTO queued_change_steps (change_id, position, name, done_at, tries, "
            "failing_since, last_failure, notice_message_id, notice_channel_id) "
            "VALUES (?, 0, 'post', ?, 1, ?, 'refused', ?, 500)",
            (change_id, done_at, _POSTED_AT, notice),
        )
    return frozenset({1001, 1011, 1012, 1021, 1022, 1031, 1032, 1033, 1041})


async def _weather_messages(db) -> frozenset[int]:
    """Weather's: each forecast, every part of one posted in parts, and the one message of a
    forecast recorded before parts were kept."""
    await db.execute(
        "INSERT INTO forecast_messages (round_id, division_id, phase_number, message_id, "
        "posted_at, channel_id, message_ids) VALUES "
        "(1, 1, 1, 2001, ?, 800, '[2001, 2002]'), (2, 2, 2, 2011, ?, 801, NULL)",
        (_POSTED_AT, _POSTED_AT),
    )
    return frozenset({2001, 2002, 2011})


#: Each part that holds messages: the module and function the purge's hook asks it through,
#: and the seeding of every message column the part owns, handing back the ids it should hold.
#: Every part's columns are seeded in every case, so that a reader is seen to answer for its own
#: alone.
_PARTS = {
    "core": ("leaguebot.core.services.test_mode.test_mode_purge", "core_held_messages",
             _core_messages),
    "weather": ("leaguebot.weather.services.forecast_cleanup_service", "held_messages",
                _weather_messages),
}

_HELD_CASES = [
    pytest.param("core", id="core", marks=pytest.mark.xfail(
        strict=True, reason="#753: core has no reader of the messages it holds yet")),
    pytest.param("weather", id="weather", marks=pytest.mark.xfail(
        strict=True, reason="#753: weather has no reader of the forecasts it holds yet")),
]


@pytest.mark.parametrize("part", _HELD_CASES)
async def test_each_part_hands_the_purge_the_messages_it_holds(tmp_path, part):
    """Each part hands back exactly the messages it holds a record of, in any season, and no
    other part's; and the builder's hook signs it up, so the purge sees them."""
    path = str(tmp_path / "league.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await _seed_league(db)
        held = {name: await seed(db) for name, (_, _, seed) in _PARTS.items()}
        await db.commit()
    module, function, _ = _PARTS[part]
    reader = getattr(importlib.import_module(module), function)

    assert await reader(path) == held[part]
    assert held[part] <= await held_on(path)
