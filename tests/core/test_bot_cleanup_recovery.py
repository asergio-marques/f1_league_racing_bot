"""A round's check-in clean-up that fell due while the bot was stopped is run when it starts again.

Issue #425. A round's check-in call, with its last notice and its distribution message, comes down 24
hours after the round's start, by the ``rsvp_cleanup`` job. A job that falls due while the bot is down
is discarded by the scheduler's five-minute misfire grace rather than run late, so without this a
restart at the wrong moment left those messages standing for good. The league decided that it catches
up (2026-09-24). A round's forecast comes down without a timer, and what the bot does of it after a
restart is in `tests/framework/test_wake_up.py` and weather's own tests of each post.

**Only what is at least a day past is taken down.** A round that started under a day ago still
has its job armed, which will run at its own moment.

**A round called off, or a round of a cancelled division, is left alone**, as its cancellation
removed the job. **A round whose every session was entered as not held is not**: it ends cancelled, but
its clean-up stays armed and its check-in comes down a day after its start like any round raced (#439,
slice 8, Part E). **A completed season is not**: the live jobs fire after a season completes, and the
catch-up does what they would have.

**Attendance's gate is the check-in clean-up change's own**, which this asks of the queue for every due
round. The clean-up itself is tested elsewhere; here what is pinned is which rounds reach it, read off
the change queue's asks. It is run as attendance's "missed check-in clean-ups" start-up step, the
queue's clock its moment. A round whose ask fails stops none of the others: the failures are raised
once at the end, and the sweep reports them in the log channel (#287).
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from leaguebot.framework.db.database import get_connection, run_migrations

SEASON_ID = 1
DIVISION_ID = 11
ROUND_ID = 21
#: The kind the check-in clean-up is asked of the queue under.
CHECK_IN_CLEAN_UP = "attendance.check_in.clean_up"


async def _make_db(
    tmp_path,
    *,
    hours_since_start: float = 25,
    round_status: str = "FINAL",
    division_status: str = "ACTIVE",
    season_status: str = "ACTIVE",
    season_stage: str | None = None,
    not_held: int | None = None,
) -> str:
    """A round *hours_since_start* past its start, with a call standing. *not_held*, where given,
    is written to the round's `not_held` flag, 1 marking a round whose every session was entered
    as not held.

    Placed against the clock rather than pinned, because the recovery reads the clock itself.
    """
    db_path = os.path.join(str(tmp_path), "cleanup_recovery.db")
    await run_migrations(db_path)
    started = datetime.now(timezone.utc) - timedelta(hours=hours_since_start)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status) "
            "VALUES (?, 1, '2026-01-01', ?)",
            (SEASON_ID, season_status),
        )
        if season_stage is not None:
            await db.execute("UPDATE seasons SET stage = ? WHERE id = ?",
                             (season_stage, SEASON_ID))
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id, status) "
            "VALUES (?, ?, 'Division 1', 1, 555, ?)",
            (DIVISION_ID, SEASON_ID, division_status),
        )
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, 1, 'NORMAL', 'Silverstone Circuit', ?, ?)",
            (ROUND_ID, DIVISION_ID, started.isoformat(), round_status),
        )
        if not_held is not None:
            await db.execute("UPDATE rounds SET not_held = ? WHERE id = ?", (not_held, ROUND_ID))
        await db.execute(
            "INSERT INTO rsvp_embed_messages "
            "(round_id, division_id, message_id, channel_id, posted_at) "
            "VALUES (?, ?, '900', '700', ?)",
            (ROUND_ID, DIVISION_ID, started.isoformat()),
        )
        await db.commit()
    return db_path


def _bot(db_path: str) -> MagicMock:
    bot = MagicMock()
    bot.db_path = db_path
    return bot


def _check_ins_asked(bot) -> list[int]:
    """The rounds whose check-in clean-up the bot's change queue was asked for, in order."""
    return [call.args[1]["round_id"] for call in bot.change_queue.ask.call_args_list
            if call.args[0] == CHECK_IN_CLEAN_UP]


async def _recover(bot) -> list[int]:
    """Run attendance's "missed check-in clean-ups" start-up step, as its module's
    `start_up_steps(bot)` gives it, the queue's clock pinned at the host's moment the rounds are
    timed from. Returns the rounds whose check-in clean-up it asked the queue for."""
    from leaguebot.attendance.wiring import start_up_steps

    bot.change_queue.ask = AsyncMock(return_value=1)
    bot.change_queue.now = MagicMock(return_value=datetime.now(timezone.utc))
    await dict(start_up_steps(bot))["missed check-in clean-ups"]()
    return _check_ins_asked(bot)


# ---------------------------------------------------------------------------
# What is taken down
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [
    pytest.param({"hours_since_start": 25}, id="a day past"),
    # The live jobs fire at the round's start plus a day, so that moment is already due.
    pytest.param({"hours_since_start": 24}, id="exactly a day past"),
    # The live jobs outlive the season's completion, and the catch-up does as they would.
    pytest.param({"season_status": "COMPLETED"}, id="a completed season"),
    # A season awaiting completion is not in an ongoing stage, but its last round's check-in
    # still comes down a day after the race, as its timer would take it (decided 2026-11-13).
    pytest.param({"season_stage": "PENDING_COMPLETION"}, id="a season pending completion"),
    # Round 21 started 25 hours ago, its call standing, and ended cancelled because every session
    # of it was entered as not held: the catch-up asks its clean-up, as for any round a day past
    # (#439, slice 8, Part E) [ATT-CAN-017].
    pytest.param({"round_status": "CANCELLED", "not_held": 1}, id="every session not held"),
])
async def test_a_round_a_day_past_has_its_check_in_clean_up_run(tmp_path, seed):
    """A round at least a day past its start, its call standing, has its check-in clean-up asked
    when the bot starts again."""
    db_path = await _make_db(tmp_path, **seed)

    assert await _recover(_bot(db_path)) == [ROUND_ID]


async def test_the_clean_ups_missed_are_asked_in_the_order_their_rounds_raced(tmp_path):
    """Round 21 started 25 hours ago, and round 22, added after it, started 49 hours ago, each
    with its call standing and its moment stored in UTC with its offset. The restart asks round
    22's clean-up before round 21's: the rounds are taken in the order they raced, not the order they
    were added."""
    db_path = await _make_db(tmp_path)
    earlier = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, 2, 'NORMAL', 'Monza Circuit', ?, 'FINAL')",
            (ROUND_ID + 1, DIVISION_ID, earlier),
        )
        await db.execute(
            "INSERT INTO rsvp_embed_messages "
            "(round_id, division_id, message_id, channel_id, posted_at) "
            "VALUES (?, ?, '901', '700', ?)",
            (ROUND_ID + 1, DIVISION_ID, earlier),
        )
        await db.commit()

    assert await _recover(_bot(db_path)) == [ROUND_ID + 1, ROUND_ID]


async def test_a_round_under_a_day_past_is_left_to_its_own_job(tmp_path):
    db_path = await _make_db(tmp_path, hours_since_start=23)

    assert await _recover(_bot(db_path)) == []


async def test_the_check_in_clean_up_catch_up_reads_the_queue_s_clock(tmp_path):
    """Round 21 started two hours ago by the host's clock, its call standing, while the queue's
    clock, the bot's, stands a day and three hours after its start. Attendance's "missed check-in
    clean-ups" start-up step judges the round a day past at the queue's clock, and asks the queue
    for its check-in clean-up."""
    from leaguebot.attendance.wiring import start_up_steps

    bot = _bot(await _make_db(tmp_path, hours_since_start=2))
    bot.change_queue.ask = AsyncMock(return_value=1)
    bot.change_queue.now = MagicMock(
        return_value=datetime.now(timezone.utc) + timedelta(hours=25)
    )

    await dict(start_up_steps(bot))["missed check-in clean-ups"]()

    assert _check_ins_asked(bot) == [ROUND_ID]


# ---------------------------------------------------------------------------
# What is left
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [{"round_status": "CANCELLED"}, {"division_status": "CANCELLED"}],
    ids=["cancelled-round", "cancelled-division"],
)
async def test_a_cancelled_round_is_left_alone(tmp_path, kwargs):
    """A round called off, or one of a division cancelled, is left alone: its cancellation removed
    the job."""
    db_path = await _make_db(tmp_path, **kwargs)

    assert await _recover(_bot(db_path)) == []


def _swept_bot(db_path: str) -> MagicMock:
    """The bot as the start-up sweep hands it to attendance's step: its change queue asked by an
    `AsyncMock`, its clock the host's, which the seeded rounds are timed from."""
    bot = _bot(db_path)
    bot.change_queue.ask = AsyncMock(return_value=1)
    bot.change_queue.now = MagicMock(return_value=datetime.now(timezone.utc))
    return bot


async def test_a_database_the_clean_up_catch_up_cannot_read_is_reported_in_the_log_channel(
    tmp_path,
):
    """The database holding the standing check-in calls cannot be opened. Run through the
    start-up sweep, attendance's "missed check-in clean-ups" step asks no clean-up, and the sweep
    posts one line to the log channel, its failure line for that step, rather than the fault
    going to the host's log alone. The step fails as a whole, for no round, so the line is today's,
    naming none (#287, B11)."""
    from tests.support.start_up_sweep import run_attendance_start_up_step

    bot = _swept_bot(os.path.join(str(tmp_path), "missing", "nowhere.db"))

    lines, error = await run_attendance_start_up_step(bot, "missed check-in clean-ups")

    assert error is not None
    assert lines == [
        "❌ The bot's start-up step `missed check-in clean-ups` failed — the bot could not read or "
        "write its database. "
        "The details are in the host's log."
    ]
    bot.change_queue.ask.assert_not_called()


async def test_a_clean_up_that_cannot_be_asked_is_reported_once_and_the_next_round_s_still_is(
    tmp_path,
):
    """Division 1 has two check-in calls standing: round 21's, raced 25 hours ago, and round
    22's, raced 30 hours ago. At the restart the queue refuses round 22's clean-up. Run through
    the start-up sweep, attendance's "missed check-in clean-ups" step still asks round 21's, and
    the sweep posts one line to the log channel, its failure line for that step, naming round 22
    in core's form, "round 2 in **Division 1**" (#287, B11); the error the step raised names round
    22 alone, with the queue's error."""
    from tests.support.start_up_sweep import round_failures, run_attendance_start_up_step

    db_path = await _make_db(tmp_path)
    earlier = datetime.now(timezone.utc) - timedelta(hours=30)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (22, ?, 2, 'NORMAL', 'Monza Circuit', ?, 'FINAL')",
            (DIVISION_ID, earlier.isoformat()),
        )
        await db.execute(
            "INSERT INTO rsvp_embed_messages "
            "(round_id, division_id, message_id, channel_id, posted_at) "
            "VALUES (22, ?, '901', '700', ?)",
            (DIVISION_ID, earlier.isoformat()),
        )
        await db.commit()
    bot = _swept_bot(db_path)
    refused = RuntimeError("the database is locked")

    async def ask(kind, payload, **_):
        if payload["round_id"] == 22:
            raise refused
        return 1

    bot.change_queue.ask = AsyncMock(side_effect=ask)

    lines, error = await run_attendance_start_up_step(bot, "missed check-in clean-ups")

    asked = [call.args[1]["round_id"] for call in bot.change_queue.ask.call_args_list]
    assert asked == [22, ROUND_ID]
    assert round_failures(error, module="attendance") == {22: refused}
    assert lines == [
        "❌ The bot's start-up step `missed check-in clean-ups` failed for round 2 in "
        "**Division 1** — the bot hit an internal fault. The details are in the host's log."
    ]
