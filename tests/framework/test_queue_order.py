"""Which job of the queue is next (#1206): saves oldest first across every queue, and the posts of
each queue in their own order.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations. What becomes of a save is in `test_queue_saves.py`, and of a post in
`test_queue_posts.py`.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    NOW,
    _queue,
    env,
)
from tests.support.change_queue import restart_queue, run_queue
from tests.support.queue_jobs import (
    World,
    ask_job,
    missing_access,
    post_kind,
    save_kind,
    unfinished,
    until,
    work_kind,
)

PRO = "division:1"
AM = "division:2"


async def test_saves_are_done_oldest_first_whichever_queue_they_were_asked_in(env):
    """Saves asked in two divisions' queues, the league's and a conversation's are done in the
    order they were asked, not queue by queue."""
    world = World()
    _queue(env, save_kind(world))
    for name, queue in [("a", AM), ("b", "league"), ("c", "channel:7"), ("d", PRO), ("e", AM),
                        ("f", "league")]:
        await ask_job(env, "save", name, queue=queue)

    await run_queue(env.bot)

    assert world.done == ["a", "b", "c", "d", "e", "f"]


@pytest.mark.parametrize("needs", [
    pytest.param({"first": ["role"]}, id="work on Discord first"),
    pytest.param({"waits_for": ["role"]}, id="waiting for a post"),
])
async def test_a_save_made_ready_late_joins_the_back_of_the_line(env, needs):
    """The first save asked needs a role given first, or a post up, and that fails for a minute. The
    saves asked after it go ahead; once that is done, once and for good, the save is ready and goes
    behind one asked just before then."""
    world = World(fails={"role": missing_access()})
    _queue(env, save_kind(world), post_kind(world), work_kind(world))
    if "waits_for" in needs:
        await ask_job(env, "post", "role", by_bot=True)
    await ask_job(env, "save", "first asked", by_bot=True, **needs)
    await ask_job(env, "save", "second asked")
    await run_queue(env.bot)
    assert world.done == ["second asked"]

    world.fails.clear()
    await ask_job(env, "save", "third asked")
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert [name for name in world.done if name != "role"] == [
        "second asked", "third asked", "first asked",
    ]
    assert world.done.count("role") == 1
    assert world.done.index("role") < world.done.index("first asked")


@pytest.mark.parametrize("restarted", [
    pytest.param(False, id="at once"), pytest.param(True, id="after a restart"),
])
async def test_the_posts_of_a_queue_go_up_by_due_time_then_place_then_part(env, restarted):
    """Six posts of one division, asked out of order: they go up by the time each was due, then by
    the place of their kind, then by their part, and a restart before they do changes nothing."""
    world = World()
    _queue(env, post_kind(world, "results", place=4), post_kind(world, "sheet", place=3))
    earlier, later = NOW - timedelta(hours=2), NOW - timedelta(hours=1)
    for kind, name, due, part in [
        ("results", "later results", later, 0),
        ("results", "second part", earlier, 2),
        ("sheet", "later sheet", later, 0),
        ("results", "first part", earlier, 1),
        ("sheet", "second sheet", earlier, 9),
        ("sheet", "first sheet", earlier, 3),
    ]:
        await ask_job(env, kind, name, queue=PRO, by_bot=True, due=due, part=part)

    if restarted:
        await restart_queue(env.bot)
        await until(lambda: len(world.done) == 6)
    else:
        await run_queue(env.bot)

    assert world.done == ["first sheet", "second sheet", "first part", "second part",
                          "later sheet", "later results"]


@pytest.mark.parametrize("queue", [
    pytest.param(PRO, id="behind it in its own queue"), pytest.param(AM, id="in another queue"),
])
async def test_a_post_that_waits_for_another_steps_aside_until_that_one_is_up(env, queue):
    """A review's message waits for results that Discord refuses, and is due before them. The sheet
    behind it goes up meanwhile; once the results are up, the review's message follows."""
    world = World(fails={"results": missing_access()})
    _queue(env, post_kind(world), post_kind(world, "review", waits_for_kinds=("post",)))
    await ask_job(env, "review", "review", queue=PRO, by_bot=True, waits_for=["results"],
                  due=NOW - timedelta(minutes=3))
    await ask_job(env, "post", "sheet", queue=PRO, by_bot=True, due=NOW - timedelta(minutes=2))
    await ask_job(env, "post", "results", queue=queue, by_bot=True, due=NOW - timedelta(minutes=1))

    await run_queue(env.bot)
    assert world.done == ["sheet"]
    assert "review" not in world.tried

    world.fails.clear()
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert world.done == ["sheet", "results", "review"]


async def test_an_edit_or_a_deletion_goes_past_a_stuck_post(env):
    """A division's calendar is stuck. An edit and a deletion asked after it, due later, are made
    all the same."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world), post_kind(world, "edit", holds_up=False),
           post_kind(world, "deletion", holds_up=False, deletes=True))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True, due=NOW - timedelta(minutes=3))
    await ask_job(env, "edit", "edit the call", queue=PRO, by_bot=True)
    await ask_job(env, "deletion", "delete the forecast", queue=PRO, by_bot=True)

    await run_queue(env.bot)

    assert sorted(world.done) == ["delete the forecast", "edit the call"]
    assert await unfinished(env) == ["calendar"]


@pytest.mark.parametrize("deletes", [
    pytest.param(False, id="an edit"), pytest.param(True, id="a deletion"),
])
async def test_a_failed_edit_or_deletion_holds_back_no_post_even_one_that_waits_for_its_name(
    env, deletes,
):
    """An edit of the call, or its deletion, is refused by Discord. The next post of its queue goes
    up, and so does one that waits for the call by name, as neither holds anything up."""
    world = World(fails={"call": missing_access()})
    _queue(env, post_kind(world, "change", holds_up=False, deletes=deletes), post_kind(world),
           post_kind(world, "review", waits_for_kinds=("change",)))
    await ask_job(env, "change", "call", queue=PRO, by_bot=True, due=NOW - timedelta(minutes=3))
    await ask_job(env, "post", "sheet", queue=PRO, by_bot=True, due=NOW - timedelta(minutes=2))
    await ask_job(env, "review", "review", queue=PRO, by_bot=True, waits_for=["call"],
                  due=NOW - timedelta(minutes=1))

    await run_queue(env.bot)

    assert world.done == ["sheet", "review"]
    assert await unfinished(env) == ["call"]


async def test_posts_one_save_asks_for_go_up_by_their_place_however_the_clock_reads(env):
    """A save asks for the calendar and then the verdicts, whose place is ahead of the calendar's,
    while the clock moves on at every reading. The verdicts go up first."""
    from dataclasses import replace

    from leaguebot.framework.models.change import FollowOn, StepResult

    world = World()

    async def _run(db, ctx):
        world.done.append("save")
        return StepResult(follow_ons=tuple(
            FollowOn(name, {"name": name, "queue": ctx.payload["queue"]}, name)
            for name in ("calendar", "verdicts")
        ))

    _queue(env, replace(save_kind(world), run=_run), post_kind(world, "calendar", place=5),
           post_kind(world, "verdicts", place=2))

    def _ticking():
        env.clock.advance(microseconds=1)
        return env.clock.now

    env.bot.change_queue._clock = _ticking
    await ask_job(env, "save", "result", queue=PRO)

    await run_queue(env.bot)

    assert world.done == ["save", "verdicts", "calendar"]
