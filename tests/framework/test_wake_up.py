"""What falls due, without timers (#1206): the bot sleeps until the earliest moment of any kind, marks
what has been reached in one save, and carries out its steps.

The steps are the made-up bells of `tests/support/posts.py`: each rings once, at the moment saved for
it, by writing its name down. `_scratch` gives those that rang, in order.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta

import pytest

from tests.framework.test_change_queue import _scratch
from tests.support.change_queue import Clock, discard_job, restart_queue, run_queue, stopped_job
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    AM,
    NOW,
    PRO,
    Bells,
    Bulletins,
    bell,
    bulletin_kind,
    post_queue,
    posting_env,
    row,
    save_rows,
    standing,
    start_again,
    step_kind,
    step_states,
)

#: Why the bot stands still, as restore staging gives it.
STOOD = "⛔ A restore is waiting: the bot takes nothing until it is restarted."


def _at(minutes: float) -> datetime:
    return NOW + timedelta(minutes=minutes)


class _RunningClock(Clock):
    """A clock that goes on by itself from `NOW`, for a queue that is to wake by itself."""

    def __init__(self) -> None:
        super().__init__(NOW)
        self._began = time.monotonic()

    def __call__(self) -> datetime:
        return self.now + timedelta(seconds=time.monotonic() - self._began)


async def test_the_bot_wakes_by_itself_for_the_earliest_moment_also_one_just_saved(posting_env):  # noqa: F811
    """One bell is due in an hour, and the bot sleeps. A save then adds another, due in a fraction of a
    second: the bot wakes for it by itself and rings it, and the first has not rung."""
    posting_env.clock = _RunningClock()
    post_queue(posting_env, step_kind(world=Bells()))
    await restart_queue(posting_env.bot)
    await save_rows(posting_env, bell("in an hour", _at(60)))

    soon = posting_env.clock() + timedelta(seconds=0.4)
    await save_rows(posting_env, bell("soon", soon, queue=AM))

    deadline = time.monotonic() + 5
    while await _scratch(posting_env) == []:
        assert time.monotonic() < deadline, "the bot did not wake"
        await asyncio.sleep(0.02)
    assert posting_env.clock() >= soon
    assert await _scratch(posting_env) == ["soon"]


@pytest.mark.parametrize("moves, rings_at", [
    pytest.param([], [60], id="not moved"),
    pytest.param([(30, 180)], [180], id="later, before it came"),
    pytest.param([(90, 180)], [60, 180], id="later, once it had rung"),
    pytest.param([(30, 15)], [30], id="earlier, to a time already past"),
    pytest.param([(90, 30)], [60], id="earlier, once it had rung"),
    pytest.param([(90, 180), (120, 60)], [60, 120], id="later and back, once it had rung"),
])
async def test_a_step_is_done_once_for_each_time_its_moment_comes(posting_env, moves, rings_at):  # noqa: F811
    """A bell is due in an hour, and a save may move it, before or after it rang. It rings as its
    moment comes and once alone. Moved later, it has its mark forgotten and rings at the new moment,
    or at once where it is moved back to a time already past. Moved to a time already past before it
    rang, it rings at once; once it rang, moved earlier, it does not ring again."""
    post_queue(posting_env, step_kind(world=Bells()))
    await save_rows(posting_env, bell("bell", _at(60)))
    moved = dict(moves)
    rang: list[int] = []

    for minute in range(0, 241, 15):
        posting_env.clock.now = _at(minute)
        if minute in moved:
            await save_rows(posting_env, bell("bell", _at(moved[minute])))
        await run_queue(posting_env.bot)
        rang += [minute] * (len(await _scratch(posting_env)) - len(rang))

    assert rang == rings_at


async def test_a_post_goes_up_as_its_moment_comes(posting_env):  # noqa: F811
    """A bulletin is to go up in an hour. It is not posted before, and is posted then, with no save
    of anybody's in between."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_rows(posting_env, row("round:3", timed=1, due_at=_at(60)))
    posting_env.clock.now = _at(59)
    await run_queue(posting_env.bot)
    assert standing(posting_env.pro) == []

    posting_env.clock.now = _at(60)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["No 1: rain (by hand)"]


async def test_what_fell_due_while_the_bot_was_off_is_done_in_the_order_it_fell_due(posting_env):  # noqa: F811
    """One bell rang before the bot stopped. While it was off, three more fell due, in two divisions.
    At the start each rings once, in the order they fell due, and the first does not ring again."""
    post_queue(posting_env, step_kind(world=Bells()))
    await save_rows(
        posting_env, bell("at 180", _at(180)), bell("at 60", _at(60)), bell("at 10", _at(10)),
        bell("at 120", _at(120), queue=AM))
    posting_env.clock.now = _at(10)
    await run_queue(posting_env.bot)

    posting_env.clock.now = _at(300)
    await start_again(posting_env)

    assert await _scratch(posting_env) == ["at 10", "at 60", "at 120", "at 180"]


async def test_a_stop_between_a_moment_s_mark_and_its_step_loses_no_step(posting_env):  # noqa: F811
    """A bell's moment comes and is marked as reached, and the bot stops before it rings. After the
    restart it rings, once."""
    post_queue(posting_env, step_kind(world=Bells()))
    await save_rows(posting_env, bell("bell", _at(60)))
    await run_queue(posting_env.bot)
    posting_env.clock.now = _at(60)
    await run_queue(posting_env.bot, steps=1)
    assert await step_states(posting_env, "bell") == ["REACHED"]
    assert await _scratch(posting_env) == []

    await start_again(posting_env)

    assert await _scratch(posting_env) == ["bell"]
    assert await step_states(posting_env, "bell") == ["DONE"]


async def test_nothing_is_marked_while_the_bot_stands_still(posting_env):  # noqa: F811
    """The bot stands still for a restore as a bell's moment passes. The moment is not marked, so that
    the copy taken holds no mark of it. Once the bot goes on, the bell rings."""
    post_queue(posting_env, step_kind(world=Bells()))
    await save_rows(posting_env, bell("bell", _at(60)))
    await run_queue(posting_env.bot)
    await restart_queue(posting_env.bot)
    queue = posting_env.bot.change_queue
    assert await queue.stand_still(STOOD, limit=5)

    posting_env.clock.now = _at(61)
    await run_queue(posting_env.bot)
    await asyncio.sleep(0.1)
    assert await step_states(posting_env, "bell") == []

    queue.resume()
    await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == ["bell"]


@pytest.mark.parametrize("also_due", [
    pytest.param(False, id="before its time"), pytest.param(True, id="as its time comes"),
])
async def test_a_step_called_by_the_advance_command_is_not_done_again_by_the_clock(posting_env, also_due):  # noqa: F811
    """A bell is due in an hour, and a save reaches it, as the advance command does, before its time
    or at the moment the clock does. It rings at once, and only once, however late it gets."""
    post_queue(posting_env, step_kind(world=Bells()))
    await save_rows(posting_env, bell("bell", _at(60)))
    await run_queue(posting_env.bot)

    await save_rows(posting_env, reaches=[("bell", "bell")])
    if also_due:
        posting_env.clock.now = _at(60)
    await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == ["bell"]

    posting_env.clock.now = _at(120)
    await start_again(posting_env)
    assert await _scratch(posting_env) == ["bell"]
    assert await step_states(posting_env, "bell") == ["DONE"]


async def test_a_stuck_step_moved_later_waits_for_its_new_moment(posting_env):  # noqa: F811
    """A bell fails on a bug as its moment comes, and is stuck. A save moves it two hours later, and the
    bug is gone. It does not ring before its new moment, and then rings once."""
    world = Bells(fails={"bell": RuntimeError("a fault in the step")})
    post_queue(posting_env, step_kind(world=world))
    await save_rows(posting_env, bell("bell", _at(60)))
    posting_env.clock.now = _at(60)
    await run_queue(posting_env.bot)
    assert await stopped_job(posting_env.db_path, PRO) is not None

    world.fails.clear()
    await save_rows(posting_env, bell("bell", _at(180)))
    posting_env.clock.now = _at(120)
    await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == []
    assert await stopped_job(posting_env.db_path, PRO) is None

    posting_env.clock.now = _at(180)
    await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == ["bell"]


async def test_a_discarded_step_is_done_only_once_a_rearming_brings_it_back(posting_env):  # noqa: F811
    """A bell is stuck on a bug, and a league admin discards it. Neither another save nor a restart
    rings it. A save that brings back what was discarded, as a re-arming does, has it ring at once."""
    world = Bells(fails={"bell": RuntimeError("a fault in the step")})
    post_queue(posting_env, step_kind(world=world))
    await save_rows(posting_env, bell("bell", _at(60)))
    posting_env.clock.now = _at(60)
    await run_queue(posting_env.bot)
    await discard_job(posting_env.bot, lane=PRO)
    assert await step_states(posting_env, "bell") == ["DISCARDED"]

    world.fails.clear()
    await save_rows(posting_env, bell("another", _at(600)))
    await start_again(posting_env)
    assert await _scratch(posting_env) == []

    await save_rows(posting_env, brings_back=["bell"])
    await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == ["bell"]


async def test_a_moment_moved_to_the_time_of_an_earlier_mark_still_falls_due(posting_env):  # noqa: F811
    """A bell has two moments, an hour before its time and at it. The first has rung when a save
    moves the bell an hour earlier, so that its second moment stands at the time the first rang.
    The second rings, the first does not ring again, and another bell still rings at both of its
    own moments."""
    from leaguebot.framework.models.posts import Moment

    def _twice(_self, rows):
        return [
            Moment(name, datetime.fromisoformat(each["due_at"]) - timedelta(minutes=before))
            for name, each in rows.items() for before in (60, 0)]

    one = type(step_kind(world=Bells()))
    post_queue(posting_env, type("TwiceBell", (one,), {"moments": _twice})())
    await save_rows(posting_env, bell("bell", _at(180)), bell("other", _at(300), queue=AM))
    posting_env.clock.now = _at(120)
    await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == ["bell"]

    posting_env.clock.now = _at(150)
    await save_rows(posting_env, bell("bell", _at(120)))
    await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == ["bell", "bell"]
    assert await step_states(posting_env, "bell") == ["DONE", "DONE"]
    assert await stopped_job(posting_env.db_path, PRO) is None

    for minute in (240, 300):
        posting_env.clock.now = _at(minute)
        await run_queue(posting_env.bot)
    assert await _scratch(posting_env) == ["bell", "bell", "other", "other"]


async def test_a_moment_falling_due_while_an_acknowledgement_is_slow_is_marked(posting_env):  # noqa: F811
    """A bell falls due as Discord is slow to take the acknowledgement of a member's change with
    steps. The bell is marked and rings before Discord answers."""
    from tests.framework.test_change_queue import _ask, _type
    from tests.support.change_queue import member_interaction

    post_queue(posting_env, step_kind(world=Bells()), types=[_type(steps=[])])
    await save_rows(posting_env, bell("bell", _at(60)))
    await run_queue(posting_env.bot)
    interaction = member_interaction(posting_env.bot)
    held, release = asyncio.Event(), asyncio.Event()

    async def _hold(*_args, **_kwargs):
        held.set()
        await release.wait()

    interaction.response.send_message.side_effect = _hold
    asking = asyncio.create_task(_ask(posting_env, "dummy", interaction=interaction))
    await asyncio.wait_for(held.wait(), 5)

    posting_env.clock.now = _at(60)
    await posting_env.bot.change_queue.start()

    deadline = time.monotonic() + 5
    while await _scratch(posting_env) == []:
        assert time.monotonic() < deadline, "the bell did not ring"
        await asyncio.sleep(0.02)
    assert not asking.done()
    release.set()
    await asking
    await posting_env.bot.change_queue.stop()


@pytest.mark.parametrize("part", ["read", "moments"])
async def test_a_bug_in_working_out_when_a_step_is_due_is_told_once(
    posting_env, monkeypatch, part,  # noqa: F811
):
    """A bell is to ring in an hour, and what its kind reads, or works out as its moments, fails on a
    bug. Two saves follow. The log channel is told once. The bug is then put right for a save, and
    strikes again: it is told again. No line shows the error."""
    from tests.framework.test_change_queue import _lines

    kind = step_kind(world=Bells())
    post_queue(posting_env, kind)

    def broken(*_args):
        raise RuntimeError("a fault in the bells")

    async def broken_read(*_args):
        broken()

    async def told() -> list[str]:
        lines = await _lines(posting_env)
        assert not [line for line in lines if "RuntimeError" in line]
        return [line for line in lines if "the bell steps" in line]

    fault = broken_read if part == "read" else broken
    with monkeypatch.context() as patched:
        patched.setattr(type(kind), part, fault)
        await save_rows(posting_env, bell("bell", _at(60)))
        await run_queue(posting_env.bot)
        await save_rows(posting_env, bell("other", _at(90)))
        await run_queue(posting_env.bot)
        assert len(await told()) == 1

    await save_rows(posting_env, bell("third", _at(120)))
    await run_queue(posting_env.bot)
    with monkeypatch.context() as patched:
        patched.setattr(type(kind), part, fault)
        await save_rows(posting_env, bell("fourth", _at(150)))
        await run_queue(posting_env.bot)

    assert len(await told()) == 2
