"""Discard and Retry on a job that is stuck, in the queue's own kinds (#1206): what a discard ends,
where it is refused, and the notice of a failed edit, which offers Retry alone.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations. What a role left undone is to have done by hand is in `test_discord_work.py`, and the
presses on today's kinds of change are in `test_change_queue_controls.py`.
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    _lines,
    _queue,
    _try_at,
    env,
)
from tests.framework.test_change_queue_controls import (
    ADMIN,
    ADMIN_NAMED,
    MANAGER_NAMED,
    _admin,
    _buttons,
    _discard_audits,
    _manager,
    _press_on,
    _private,
)
from tests.support.change_queue import (
    discard_job,
    member_interaction,
    restart_queue,
    retry_job,
    run_queue,
    tier_member,
)
from tests.support.queue_jobs import (
    World,
    ask_job,
    missing_access,
    post_kind,
    save_kind,
    unfinished,
    work_kind,
)

PRO = "division:1"
CHECK_IN = 602


def _nobody() -> Any:
    return tier_member(None, member_id=7171, display_name="Driver", name="Driver#0001")


async def _stuck(env, kind: Any, name: str, **payload: Any) -> Any:
    """The one notice standing once the job *name* of *kind* has got stuck in Pro's queue."""
    await ask_job(env, kind, name, queue=PRO, by_bot=True, **payload)
    await run_queue(env.bot)
    [notice] = [message for message in env.bot.log_channel.posted if _buttons(message)]
    return notice


async def test_a_discarded_post_is_not_posted_and_the_next_of_its_queue_goes_up(env):
    """Pro's calendar is stuck, with a sheet behind it. A league admin presses Discard: the sheet
    goes up, one line names the admin and the calendar, the discard is audited, and the buttons come
    off. Neither a later try nor a restart posts the calendar."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world))
    notice = await _stuck(env, "post", "calendar")
    await ask_job(env, "post", "sheet", queue=PRO, by_bot=True)

    world.fails.clear()
    await _press_on(env, "discard", notice.id, _admin())
    await _try_at(env, 10)
    await restart_queue(env.bot)
    await run_queue(env.bot)

    assert world.done == ["sheet"]
    assert await unfinished(env) == []
    assert _buttons(notice) == set()
    [line] = [line for line in await _lines(env) if "| Discarded" in line]
    assert ADMIN_NAMED in line and "calendar" in line
    assert await _discard_audits(env) == [{"actor_id": ADMIN["member_id"]}]


@pytest.mark.parametrize("kind", ["post", "save"])
async def test_discarding_a_job_ends_the_wait_of_what_waits_for_it_by_name(env, kind):
    """A post, or a save of the bot's own, is stuck, and a save waits for it by name. Discarding it
    lets that save go ahead."""
    world = World(fails={"first": missing_access()})
    _queue(env, post_kind(world), save_kind(world))
    notice = await _stuck(env, kind, "first")
    await ask_job(env, "save", "second", queue=PRO, waits_for=["first"])
    await run_queue(env.bot)
    assert world.done == []

    await _press_on(env, "discard", notice.id, _admin())

    assert world.done == ["second"]


async def test_discarding_a_post_the_league_needs_is_refused_saying_what_would_be_stuck(env):
    """A review's message is stuck, and the round could not go on without it. A league admin's
    Discard is refused, saying so, and recorded; the message still holds its queue. Once the cause
    is put right, Retry posts it, and then the sheet behind it [COR-QUE-068]."""
    stuck = "the round could never be approved"
    world = World(fails={"review message": missing_access()})
    _queue(env, post_kind(world))
    notice = await _stuck(env, "post", "review message", undiscardable=stuck)
    await ask_job(env, "post", "sheet", queue=PRO, by_bot=True)

    refused = await _press_on(env, "discard", notice.id, _admin())

    assert any("can't be discarded" in told and stuck in told for told in _private(refused))
    [line] = [line for line in await _lines(env) if line.startswith("⛔")]
    assert ADMIN_NAMED in line and "can't be discarded" in line
    assert await _discard_audits(env) == []
    assert await unfinished(env) == ["review message", "sheet"]

    world.fails.clear()
    await _press_on(env, "retry", notice.id, _manager())
    assert world.done == ["review message", "sheet"]


async def test_a_discarded_deletion_names_the_message_to_delete_by_hand(env):
    """Discord refuses the deletion of an old calendar. Its notice has both buttons, unlike that of a
    failed edit. A league admin discards it: the line names the message to delete by hand
    [COR-QUE-084]."""
    old = "https://discord.test/601/7001"
    world = World(fails={"deleting the old calendar": missing_access()})
    _queue(env, post_kind(world, "deletion", holds_up=False, deletes=True))
    notice = await _stuck(env, "deletion", "deleting the old calendar",
                          by_hand=f"delete the earlier message {old}")
    assert _buttons(notice) == {"queue:retry", "queue:discard"}

    await _press_on(env, "discard", notice.id, _admin())

    [line] = [line for line in await _lines(env) if "| Discarded" in line]
    assert old in line and "by hand" in line
    assert await unfinished(env) == []


async def test_retry_on_the_notice_of_failed_edits_tries_each_of_them_and_works_after_a_restart(env):
    """Two edits of the check-in channel are stuck on one notice, with Retry alone. The bot restarts,
    and its own try fails again. A league manager then presses Retry on that notice: both edits are
    made, and the button comes off."""
    world = World(fails={name: missing_access() for name in ("round 3", "round 4")})
    _queue(env, post_kind(world, "edit", holds_up=False))
    await ask_job(env, "edit", "round 3", queue=PRO, by_bot=True, channel=CHECK_IN)
    notice = await _stuck(env, "edit", "round 4", channel=CHECK_IN)
    assert _buttons(notice) == {"queue:retry"}

    await restart_queue(env.bot)
    await run_queue(env.bot)
    world.fails.clear()
    [retry, *_] = [button for call in env.bot.add_view.call_args_list
                   for button in call.args[0].children if button.custom_id == "queue:retry"]
    interaction = member_interaction(env.bot, user=_manager())
    interaction.message.id = notice.id
    await retry.callback(interaction)
    await run_queue(env.bot)

    assert sorted(world.done) == ["round 3", "round 4"]
    assert _buttons(notice) == set()
    assert await unfinished(env) == []


async def test_a_failed_edit_of_an_unknown_channel_cannot_be_discarded(env):
    """An edit is stuck for which no channel is known, so it has a notice of its own. It offers
    Retry alone, in its buttons and its words, and a Discard is refused."""
    world = World(fails={"round 3": missing_access()})
    _queue(env, post_kind(world, "edit", holds_up=False))
    notice = await _stuck(env, "edit", "round 3")

    assert _buttons(notice) == {"queue:retry"}
    assert "Retry" in notice.content and "Discard" not in notice.content
    refused = await _press_on(env, "discard", notice.id, _admin())

    assert any("can't be discarded" in told for told in _private(refused))
    assert await unfinished(env) == ["round 3"]


@pytest.mark.parametrize("action, presser", [
    pytest.param("discard", _manager, id="a league manager discards"),
    pytest.param("discard", _nobody, id="a driver discards"),
    pytest.param("retry", _nobody, id="a driver retries"),
])
@pytest.mark.parametrize("kind", ["post", "work"])
async def test_a_press_by_who_may_not_make_it_changes_nothing(env, kind, action, presser):
    """Retry is a league manager's or a league admin's, and Discard an admin's alone. Anybody else
    who presses one on a stuck post or role is refused, privately and on the record, and the job
    stays as it was."""
    world = World(fails={"stuck": missing_access()})
    _queue(env, post_kind(world), work_kind(world))
    notice = await _stuck(env, kind, "stuck")
    world.fails.clear()

    interaction = await _press_on(env, action, notice.id, presser())

    assert any(told.startswith("⛔") for told in _private(interaction))
    assert len([line for line in await _lines(env) if line.startswith("⛔")]) == 1
    assert world.tried == ["stuck"]
    assert await unfinished(env) == ["stuck"]
    assert len(_buttons(notice)) == 2


@pytest.mark.parametrize("goes_up", [
    pytest.param(True, id="the try posts it"), pytest.param(False, id="the try fails"),
])
@pytest.mark.parametrize("press, presser, named", [
    pytest.param(discard_job, _admin, ADMIN_NAMED, id="discard"),
    pytest.param(retry_job, _manager, MANAGER_NAMED, id="retry"),
])
async def test_a_press_while_the_post_is_being_tried_is_refused_and_the_try_s_outcome_stands(
    env, press, presser, named, goes_up,
):
    """Pro's calendar is stuck, and is being tried again a minute later when a league admin presses
    Discard, or a league manager Retry. The press is refused, privately and on the record, saying to
    press again after the try. The try then ends as it would have: the calendar is up, or still
    stuck and next tried five minutes on [COR-QUE-066]."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world))
    notice = await _stuck(env, "post", "calendar")
    if goes_up:
        world.fails.clear()
    in_hand = world.hold("calendar")

    env.clock.advance(minutes=1)
    trying = asyncio.create_task(run_queue(env.bot))
    try:
        await asyncio.wait_for(in_hand.entered.wait(), timeout=5)
        interaction = await press(env.bot, user=presser(), run=False)
    finally:
        in_hand.release.set()
        await trying

    [told] = _private(interaction)
    assert told.startswith("⛔") and "being tried" in told and "again" in told
    assert [named in line for line in await _lines(env) if line.startswith("⛔")] == [True]
    assert await _discard_audits(env) == []
    assert world.tried == ["calendar"] * 2
    assert world.done == ["calendar"] * goes_up
    assert await unfinished(env) == ["calendar"] * (not goes_up)
    assert len(_buttons(notice)) == (0 if goes_up else 2)

    await _try_at(env, 5)
    assert len(world.tried) == 2
    await _try_at(env, 6)
    assert len(world.tried) == (2 if goes_up else 3)


@pytest.mark.parametrize("over", ["it went up", "it was discarded", "it is no longer needed"])
async def test_a_press_on_the_notice_of_a_post_that_is_over_is_refused(env, over):
    """Pro's calendar was stuck, and has since gone up, been discarded, or been dropped as no longer
    needed. Retry and Discard pressed on its old notice are each refused, privately and on the
    record, and nothing is posted or discarded [COR-QUE-066]."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world))
    notice = await _stuck(env, "post", "calendar")
    world.fails.clear()
    if over == "it was discarded":
        await _press_on(env, "discard", notice.id, _admin())
    elif over == "it is no longer needed":
        world.unneeded.add("calendar")
    await _try_at(env, 1)
    assert await unfinished(env) == []
    tried, audits = list(world.tried), await _discard_audits(env)

    retried = await _press_on(env, "retry", notice.id, _manager())
    discarded = await _press_on(env, "discard", notice.id, _admin())

    assert all(told.startswith("⛔") for press in (retried, discarded) for told in _private(press))
    assert _private(retried) and _private(discarded)
    refusals = [line for line in await _lines(env) if line.startswith("⛔")]
    assert len(refusals) == 2
    assert MANAGER_NAMED in refusals[0] and ADMIN_NAMED in refusals[1]
    assert world.tried == tried
    assert await _discard_audits(env) == audits


async def test_a_retry_of_a_stuck_post_that_fails_is_recorded_and_moves_no_later_try(env):
    """Pro's calendar has failed twice, and is next tried at six minutes. A league manager's Retry
    at three minutes fails too: one line says so, naming them, the calendar and the kind of fault,
    the same notice stands, and the bot's own next try still falls at six minutes [COR-QUE-076]."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world))
    notice = await _stuck(env, "post", "calendar")
    await _try_at(env, 1)
    before = await _lines(env)

    env.clock.advance(minutes=2)
    await _press_on(env, "retry", notice.id, _manager())

    assert len(world.tried) == 3
    [line] = [line for line in (await _lines(env))[len(before):] if "❌" in line]
    assert all(named in line for named in (MANAGER_NAMED, "calendar", "Discord refused"))
    assert [message for message in env.bot.log_channel.posted if _buttons(message)] == [notice]

    await _try_at(env, 5)
    assert len(world.tried) == 3
    await _try_at(env, 6)
    assert len(world.tried) == 4


async def test_a_post_asked_for_again_as_soon_as_it_is_discarded_goes_up(env):
    """Pro's calendar is stuck and a league admin discards it. It is asked for again before the
    queue has taken its next turn: a new job is asked, and the calendar goes up."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world))
    await _stuck(env, "post", "calendar")
    world.fails.clear()
    await discard_job(env.bot, user=_admin(), run=False)

    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await run_queue(env.bot)

    assert world.done == ["calendar"]
    assert await unfinished(env) == []
