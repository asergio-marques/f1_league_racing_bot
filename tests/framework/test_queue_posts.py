"""The posts of a queue (#1206): a stuck one holds the rest of its queue and no other, and each post
has one job waiting for it.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations. The order of the posts, and which pass a stuck one, are in `test_queue_order.py`.
"""
from __future__ import annotations

import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    _lines,
    _queue,
    env,
)
from tests.framework.test_change_queue_controls import _buttons
from tests.support.change_queue import restart_queue, run_queue, stopped_job
from tests.support.queue_jobs import (
    World,
    ask_job,
    missing_access,
    post_kind,
    unfinished,
    until,
)

PRO = "division:1"
AM = "division:2"


async def test_a_stuck_post_holds_the_later_posts_of_its_queue_and_of_no_other(env):
    """Pro's calendar is stuck: Pro's sheet waits behind it, while Am's sheet, the hub and a league
    notice go up. Once the calendar is up, Pro's sheet follows."""
    world = World(fails={"pro calendar": missing_access()})
    _queue(env, post_kind(world))
    for name, queue in [("pro calendar", PRO), ("pro sheet", PRO), ("am sheet", AM),
                        ("hub", "hub"), ("notice", "league")]:
        await ask_job(env, "post", name, queue=queue, by_bot=True)

    await run_queue(env.bot)
    assert sorted(world.done) == ["am sheet", "hub", "notice"]
    assert await unfinished(env) == ["pro calendar", "pro sheet"]

    world.fails.clear()
    env.clock.advance(minutes=1)
    await run_queue(env.bot)
    assert world.done[3:] == ["pro calendar", "pro sheet"]


async def test_every_division_s_queue_works_at_the_same_time(env):
    """Five divisions each have a post that Discord is slow to take: all five are being sent at
    once, none waiting for another's queue."""
    world = World()
    names = [f"calendar {number}" for number in range(5)]
    sending = [world.hold(name) for name in names]
    _queue(env, post_kind(world))
    await restart_queue(env.bot)

    for number, name in enumerate(names):
        await ask_job(env, "post", name, queue=f"division:{number}", by_bot=True)

    await until(lambda: all(each.entered.is_set() for each in sending))
    assert world.done == []
    for each in sending:
        each.release.set()
    await until(lambda: len(world.done) == 5)


@pytest.mark.parametrize("stuck", [
    pytest.param(False, id="not yet tried"), pytest.param(True, id="stuck"),
])
async def test_a_post_already_waiting_is_not_added_again(env, stuck):
    """The calendar is asked for three times while it waits, or while it is stuck. One job stands
    for it, and it goes up once."""
    world = World(fails={"calendar": missing_access()} if stuck else {})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    if stuck:
        await run_queue(env.bot)

    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    assert await unfinished(env) == ["calendar"]

    world.fails.clear()
    env.clock.advance(minutes=1)
    await run_queue(env.bot)
    assert world.done == ["calendar"]


async def test_a_post_asked_for_while_it_is_being_sent_goes_up_once_more(env):
    """The calendar is being sent as it stood when its try began. A round moves, and the calendar is
    asked for twice more: it goes up once more, showing the new date."""
    world = World(shows={"calendar": "old date"})
    sending = world.hold("calendar")
    _queue(env, post_kind(world))
    await restart_queue(env.bot)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await until(sending.entered.is_set)

    world.shows["calendar"] = "new date"
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    assert await unfinished(env) == ["calendar", "calendar"]
    sending.release.set()
    await until(lambda: len(world.shown) == 2)
    await run_queue(env.bot)

    assert world.shown == ["old date", "new date"]


async def test_a_post_asked_for_while_being_sent_leaves_one_job_where_that_try_fails(env):
    """The calendar is being sent when it is asked for again, so a second job waits. Discord then
    refuses the first try: one job waits for the calendar while it is stuck. Once the cause is put
    right, it goes up once."""
    world = World(fails={"calendar": missing_access()})
    sending = world.hold("calendar")
    _queue(env, post_kind(world))
    await restart_queue(env.bot)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await until(sending.entered.is_set)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    assert await unfinished(env) == ["calendar", "calendar"]

    sending.release.set()
    await until(lambda: bool(env.bot.log_channel.posted))
    assert await unfinished(env) == ["calendar"]
    assert await stopped_job(env.db_path, PRO) is not None

    world.fails.clear()
    env.clock.advance(minutes=1)
    await run_queue(env.bot)
    assert world.done == ["calendar"]
    assert await unfinished(env) == []


@pytest.mark.parametrize("stuck, says_so", [
    pytest.param(False, False, id="not yet tried"),
    pytest.param(True, False, id="stuck"),
    pytest.param(False, True, id="found as it is being posted"),
])
async def test_a_post_no_longer_needed_is_dropped_and_frees_its_queue(env, stuck, says_so):
    """A check-in call waits to go up, or is stuck, and its round is cancelled; or the call itself
    finds so as it is being posted. It is dropped, no notice of it stands, and the sheet behind it
    goes up. Where it was stuck, one line in the log channel says it no longer stops the queue."""
    world = World(fails={"call": missing_access()})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "call", queue=PRO, by_bot=True)
    await ask_job(env, "post", "sheet", queue=PRO, by_bot=True)
    if stuck:
        await run_queue(env.bot)
        assert await unfinished(env) == ["call", "sheet"]
        job = await stopped_job(env.db_path, PRO)

    if says_so:
        from leaguebot.framework.models.fault import NoLongerNeeded

        world.fails["call"] = NoLongerNeeded("the round was cancelled")
    else:
        world.unneeded.add("call")
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert world.tried == ["call"] * (stuck or says_so) + ["sheet"]
    assert world.done == ["sheet"]
    posted = env.bot.log_channel.posted
    assert len(posted) >= stuck
    assert not any(_buttons(message) for message in posted)
    cleared = [line for line in await _lines(env) if "no longer stops" in line]
    assert len(cleared) == stuck
    if stuck:
        assert f"#{job['id']}" in cleared[0] and "call" in cleared[0]
    assert await stopped_job(env.db_path, PRO) is None
    assert await unfinished(env) == []


@pytest.mark.parametrize("waits", [
    pytest.param({"review": ("results",), "results": ("review",)}, id="two for each other"),
    pytest.param({"review": ("results",), "results": ("sheet",), "sheet": ("review",)},
                 id="three in a circle"),
])
async def test_kinds_of_post_that_wait_for_each_other_stop_the_bot_from_starting(env, waits):
    """Two kinds of post are written to wait for each other, or three in a circle: making them known
    to the queue, as the bot is built, is refused, naming the kinds."""
    world = World()
    kinds = [post_kind(world, kind, waits_for_kinds=after) for kind, after in waits.items()]

    with pytest.raises(ValueError) as refused:
        _queue(env, *kinds)

    assert all(kind in str(refused.value) for kind in waits)


@pytest.mark.parametrize("kind", ["post", "work"])
async def test_a_member_can_ask_for_no_post_nor_work_on_discord_by_itself(env, kind):
    """A post, or work on Discord, is asked for with a member's interaction: it is refused before
    anything is saved or said to the member, so that no reply is left to promise it."""
    from tests.support.change_queue import member_interaction
    from tests.support.queue_jobs import work_kind

    world = World()
    _queue(env, post_kind(world), work_kind(world))
    interaction = member_interaction(env.bot)

    with pytest.raises(ValueError, match="is not a save"):
        await ask_job(env, kind, "calendar", queue=PRO, interaction=interaction)

    assert await unfinished(env) == []
    interaction.response.send_message.assert_not_called()

