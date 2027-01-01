"""A save of the queue (#1206): checked again and saved in one transaction, held by no stuck post,
and undone where it fails.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations. Which save is next is in `test_queue_order.py`.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    NAMED,
    _lines,
    _queue,
    _scratch,
    env,
)
from tests.framework.test_change_queue_controls import _admin, _buttons, _press_on
from tests.support.change_queue import (
    change_rows,
    member_interaction,
    restart_queue,
    run_queue,
    stopped_job,
    updated_reply,
)
from tests.support.queue_jobs import (
    WHAT,
    World,
    ask_job,
    busy_database,
    missing_access,
    post_kind,
    save_kind,
    unfinished,
    until,
    work_kind,
)

PRO = "division:1"
AM = "division:2"


def _told_nothing_was_saved(interaction: Any) -> bool:
    """Whether the member was told what failed, that nothing was saved, that the fault is the
    bot's, to ask again, and where it is recorded."""
    reply = updated_reply(interaction)
    return (reply.startswith("❌") and WHAT in reply and "othing was saved" in reply
            and "fault in the bot" in reply and "again" in reply
            and "recorded in the log channel" in reply)


async def test_a_save_goes_through_past_a_stuck_post_of_its_own_queue(env):
    """A division's calendar is stuck. A member's save in the same queue, asked after it, is saved
    at once, and the calendar stays stuck."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await run_queue(env.bot)

    await ask_job(env, "save", "check-in", queue=PRO)
    await run_queue(env.bot)

    assert await _scratch(env) == ["check-in"]
    assert await unfinished(env) == ["calendar"]


async def test_a_save_goes_through_while_discord_is_slow_to_take_a_post_of_its_queue(env):
    """The calendar is being sent and Discord has not answered. A save asked meanwhile in the same
    queue is saved before it does."""
    world = World()
    sending = world.hold("calendar")
    _queue(env, save_kind(world), post_kind(world))
    await restart_queue(env.bot)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await until(sending.entered.is_set)

    await ask_job(env, "save", "check-in", queue=PRO)
    await until(lambda: "check-in" in world.done)
    assert "calendar" not in world.done

    sending.release.set()
    await until(lambda: "calendar" in world.done)


async def test_a_save_is_checked_again_in_its_own_transaction(env):
    """A member's save passes its check as it is asked. As it comes up to run it is checked again,
    on the connection that saves and inside its transaction."""
    world = World()
    _queue(env, save_kind(world))

    await ask_job(env, "save", "move")
    await run_queue(env.bot)

    checked_on, in_transaction = world.checks[-1]
    assert len(world.checks) > 1
    assert in_transaction
    assert checked_on is world.saves[-1]


@pytest.mark.parametrize("turned_away, why", [
    pytest.param("refused", "The round is over.", id="refused when checked again"),
    pytest.param("unneeded", "the round was cancelled", id="no longer needed when checked again"),
    pytest.param("says so", "the round was cancelled", id="no longer needed, found as it saves"),
])
async def test_a_member_s_save_refused_as_it_runs_saves_nothing_and_holds_nothing(
    env, turned_away, why,
):
    """A save passes its check as it is asked. As it comes up it is refused when checked again, or is
    no longer needed, by its check or as it saves. The member is told why, and of no fault; nothing
    is saved, and the save behind it goes through [COR-QUE-014]."""
    world = World()
    _queue(env, save_kind(world))
    interaction = member_interaction(env.bot)
    await ask_job(env, "save", "move", interaction=interaction)
    await ask_job(env, "save", "later")

    if turned_away == "refused":
        world.refuses["move"] = f"⛔ {why}"
    elif turned_away == "unneeded":
        world.unneeded.add("move")
    else:
        from leaguebot.framework.models.fault import NoLongerNeeded

        world.fails["move"] = NoLongerNeeded(why)
    await run_queue(env.bot)

    assert why in updated_reply(interaction)
    assert "fault" not in updated_reply(interaction)
    assert await _scratch(env) == ["later"]
    assert await unfinished(env) == []


async def test_a_save_that_meets_a_busy_database_is_tried_three_times_at_once(env):
    """The database is busy at the first two tries of a member's save. The third, made at once, goes
    through: it is saved once, and the log channel says nothing of a failure."""
    world = World(fails={"move": busy_database()})
    _queue(env, save_kind(world))
    await ask_job(env, "save", "move")
    meet = world.meet

    async def _free_at_the_third(name: str) -> None:
        if len(world.tried) == 2:
            world.fails.clear()
        await meet(name)

    world.meet = _free_at_the_third
    await run_queue(env.bot)

    assert world.tried == ["move"] * 3
    assert await _scratch(env) == ["move"]
    assert not any("❌" in line for line in await _lines(env))


@pytest.mark.parametrize("where, error, tries, fault", [
    pytest.param("fails", busy_database(), 3, "the bot could not read or write its database",
                 id="the database still busy at the third try"),
    pytest.param("fails", RuntimeError("boom"), 1, "the bot hit an internal fault",
                 id="a bug in the save"),
    pytest.param("check_fails", RuntimeError("boom"), 0, "the bot hit an internal fault",
                 id="a bug in the check"),
])
async def test_a_member_s_save_that_fails_is_undone_and_they_are_told_to_ask_again(
    env, where, error, tries, fault,
):
    """A member's save fails as it runs. What it wrote is undone; the member is told what failed,
    that nothing was saved, that the fault is the bot's, to ask again, and where it is recorded; one
    line in the log channel names the command, the member and the kind of fault. It is not tried
    again, and the save behind it goes through [COR-QUE-043, COR-FLT-004]."""
    world = World()
    _queue(env, save_kind(world))
    interaction = member_interaction(env.bot)
    await ask_job(env, "save", "move", interaction=interaction)
    await ask_job(env, "save", "later")

    getattr(world, where)["move"] = error
    await run_queue(env.bot)
    env.clock.advance(minutes=10)
    await run_queue(env.bot)

    assert world.tried == ["move"] * tries + ["later"]
    assert await _scratch(env) == ["later"]
    assert await unfinished(env) == []
    assert _told_nothing_was_saved(interaction)
    [line] = [line for line in await _lines(env) if "❌" in line]
    assert all(named in line for named in (WHAT, NAMED, fault))


@pytest.mark.parametrize("where, error", [
    pytest.param("fails", busy_database(), id="a busy database"),
    pytest.param("refuses", "the team has no role", id="refused for what the league can put right"),
])
async def test_a_save_of_the_bot_s_own_that_fails_is_tried_again_and_holds_only_what_names_it(
    env, where, error,
):
    """The bot's own save of a lineup fails. A save that waits for it by name waits; another save,
    and a post of the same queue, go ahead. A minute later the lineup is saved, and then the one
    that waited."""
    world = World()
    _queue(env, save_kind(world), post_kind(world))
    await ask_job(env, "save", "lineup", queue=PRO, by_bot=True)
    await ask_job(env, "save", "seat change", queue=PRO, waits_for=["lineup"])
    await ask_job(env, "save", "other", queue=PRO)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)

    getattr(world, where)["lineup"] = error
    await run_queue(env.bot)

    assert await _scratch(env) == ["other"]
    assert "calendar" in world.done
    assert await unfinished(env) == ["lineup", "seat change"]

    getattr(world, where).clear()
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert await _scratch(env) == ["other", "lineup", "seat change"]
    assert await unfinished(env) == []


async def test_a_save_of_the_bot_s_own_no_longer_needed_is_dropped(env):
    """The bot asks for a save, and its round is cancelled before it runs. The save is dropped:
    nothing is saved, nothing is stuck, and what waited for it goes ahead."""
    world = World()
    _queue(env, save_kind(world))
    await ask_job(env, "save", "lineup", by_bot=True)
    await ask_job(env, "save", "seat change", waits_for=["lineup"])

    world.unneeded.add("lineup")
    await run_queue(env.bot)

    assert await _scratch(env) == ["seat change"]
    assert await stopped_job(env.db_path) is None
    assert await unfinished(env) == []


async def test_a_save_of_the_bot_s_own_found_no_longer_needed_as_it_saves_has_its_work_undone(env):
    """A role is given for a save of the bot's own, which finds as it saves that it is no longer
    needed. Nothing is saved, and the role is taken back by a job of its own."""
    from leaguebot.framework.models.fault import NoLongerNeeded

    world = World()
    _queue(env, save_kind(world), work_kind(world))
    await ask_job(env, "save", "placement", first=["role"], by_bot=True)

    world.fails["placement"] = NoLongerNeeded("the round was cancelled")
    await run_queue(env.bot)

    assert world.done == ["role", "undo role"]
    assert await _scratch(env) == []
    assert await unfinished(env) == []


# ---------------------------------------------------------------------------
# Work on Discord before a save
# ---------------------------------------------------------------------------


async def test_what_a_save_needs_on_discord_is_done_before_it(env):
    """A save that needs a role given and a channel made first is saved after both, and neither is
    undone."""
    world = World()
    _queue(env, save_kind(world), work_kind(world))

    await ask_job(env, "save", "placement", first=["role", "channel"])
    await run_queue(env.bot)

    assert sorted(world.done[:2]) == ["channel", "role"]
    assert world.done[2:] == ["placement"]
    assert await unfinished(env) == []


@pytest.mark.parametrize("where, error", [
    pytest.param("refuses", "⛔ The season has ended.", id="refused"),
    pytest.param("fails", RuntimeError("boom"), id="failed"),
])
async def test_what_was_done_on_discord_for_a_save_that_does_not_go_through_is_undone(
    env, where, error,
):
    """A role is given for a member's save, which is then refused, or fails. Nothing is saved, and
    the role is taken back by a job of its own."""
    world = World()
    _queue(env, save_kind(world), work_kind(world))
    await ask_job(env, "save", "placement", first=["role"])

    getattr(world, where)["placement"] = error
    await run_queue(env.bot)

    assert world.done == ["role", "undo role"]
    assert await _scratch(env) == []
    assert await unfinished(env) == []


async def test_a_member_s_save_whose_work_on_discord_fails_is_dropped_without_another_try(env):
    """A member's save needs a channel made and a role given, and Discord refuses the role. Nothing
    is saved, the member is told so and to ask again, the channel is undone, and the role is not
    tried again later. One line in the log channel names the command, the member and that Discord
    refused [COR-QUE-043, COR-FLT-004]."""
    world = World(fails={"role": missing_access()})
    _queue(env, save_kind(world), work_kind(world))
    interaction = member_interaction(env.bot)

    await ask_job(env, "save", "placement", first=["channel", "role"], interaction=interaction)
    await run_queue(env.bot)
    world.fails.clear()
    env.clock.advance(minutes=10)
    await run_queue(env.bot)

    assert world.tried.count("role") == 1
    assert world.done == ["channel", "undo channel"]
    assert await _scratch(env) == []
    assert await unfinished(env) == []
    assert _told_nothing_was_saved(interaction)
    [line] = [line for line in await _lines(env) if "❌" in line]
    assert all(named in line for named in (WHAT, NAMED, "Discord refused"))


async def test_work_still_under_way_when_a_member_s_save_fails_is_undone_once_it_is_done(env):
    """A member's save needs a channel made in one queue and a role given in another. The channel is
    still being made when Discord refuses the role: nothing is saved, and the member is told so and
    to ask again. The channel is then made, and undone by a job of its own; the role is not tried
    again."""
    world = World(fails={"role": missing_access()})
    making, giving = world.hold("channel"), world.hold("role")
    work = replace(work_kind(world),
                   queue=lambda payload: AM if payload["name"] == "role" else PRO)
    _queue(env, save_kind(world), work)
    await restart_queue(env.bot)
    interaction = member_interaction(env.bot)
    await ask_job(env, "save", "placement", first=["channel", "role"], interaction=interaction)
    await until(lambda: making.entered.is_set() and giving.entered.is_set())

    giving.release.set()
    await until(lambda: _told_nothing_was_saved(interaction))
    assert world.done == []
    assert await unfinished(env) == ["channel"]

    making.release.set()
    await until(lambda: "undo channel" in world.done)
    world.fails.clear()
    env.clock.advance(minutes=10)
    await run_queue(env.bot)

    assert world.done == ["channel", "undo channel"]
    assert world.tried.count("role") == 1
    assert await _scratch(env) == []
    assert await unfinished(env) == []


async def test_discarding_a_stuck_save_of_the_bot_s_own_undoes_the_work_done_for_it(env):
    """The bot asks for a save that needs a role given first. The role is given, and the save fails
    and stops. A league admin presses Discard on its notice: the save ends discarded, the role is
    taken back by a job of its own, and nothing is left unfinished."""
    world = World(fails={"placement": missing_access()})
    _queue(env, save_kind(world), work_kind(world))
    asked = await ask_job(env, "save", "placement", by_bot=True, first=["role"])
    await run_queue(env.bot)
    assert world.done == ["role"]
    assert await unfinished(env) == ["placement"]
    [notice] = [message for message in env.bot.log_channel.posted if _buttons(message)]

    await _press_on(env, "discard", notice.id, _admin())

    [save] = [row for row in await change_rows(env.db_path) if row["id"] == asked]
    assert save["state"] == "DISCARDED"
    assert world.done == ["role", "undo role"]
    assert await _scratch(env) == []
    assert await unfinished(env) == []


async def test_work_discarded_before_its_save_is_dropped_is_not_undone(env):
    """The bot asks for a save that needs a role given first. Discord refuses the role, a league
    admin discards it, and the save is then found no longer needed: no role is taken back, as none
    was given."""
    world = World(fails={"role": missing_access()})
    _queue(env, save_kind(world), work_kind(world))
    await ask_job(env, "save", "placement", by_bot=True, first=["role"])
    await run_queue(env.bot)
    [notice] = [message for message in env.bot.log_channel.posted if _buttons(message)]
    world.unneeded.add("placement")

    await _press_on(env, "discard", notice.id, _admin())

    assert world.done == []
    assert await _scratch(env) == []
    assert await unfinished(env) == []


async def test_work_whose_payload_holds_a_tuple_is_undone(env):
    """A member's save needs a role given, asked with the roles as a tuple. The role is given and
    the save then fails: the role is taken back."""
    world = World(fails={"placement": RuntimeError("boom")})
    kind = save_kind(world)

    def _first(payload):
        return tuple(
            replace(piece, do=replace(piece.do, payload={**piece.do.payload, "roles": (1, 2)}))
            for piece in kind.first(payload)
        )

    _queue(env, replace(kind, first=_first), work_kind(world))
    await ask_job(env, "save", "placement", first=["role"])

    await run_queue(env.bot)

    assert world.done == ["role", "undo role"]
    assert await unfinished(env) == []


async def test_a_save_waiting_for_work_dropped_with_another_save_is_saved(env):
    """A member's save needs two roles given. Another save waits for the second by name. Discord
    refuses the first, so the first save is undone and the second role is never given; the save
    that waited for it then goes through."""
    world = World(fails={"first role": missing_access()})
    _queue(env, save_kind(world), post_kind(world), work_kind(world))
    await ask_job(env, "save", "driver", queue=PRO, first=("first role", "second role"))
    await ask_job(env, "save", "seat", queue=PRO, waits_for=("second role",))

    await run_queue(env.bot)

    assert await _scratch(env) == ["seat"]
    assert "second role" not in world.tried
    assert await unfinished(env) == []


@pytest.mark.parametrize("telling", ["line", "reply"])
async def test_a_save_goes_through_while_discord_is_slow_to_be_told_of_an_earlier_one(
    env, telling,
):
    """Discord is slow to take the log line of a failed save, or the edit of a saved one's
    reply. Another save asked meanwhile is saved before it answers, and what the first is owed
    still arrives."""
    import asyncio

    from tests.support.change_queue import maybe_await

    world = World(fails={"first": RuntimeError("boom")} if telling == "line" else {})
    _queue(env, save_kind(world))
    await restart_queue(env.bot)
    interaction = member_interaction(env.bot)
    slow = interaction.edit_original_response if telling == "reply" else env.bot.log_channel.send
    taken = slow.side_effect
    held, release, arrived = asyncio.Event(), asyncio.Event(), []

    async def _hold(*args: Any, **kwargs: Any) -> Any:
        held.set()
        await release.wait()
        answer = await maybe_await(taken(*args, **kwargs))
        arrived.append(True)
        return answer

    slow.side_effect = _hold
    await ask_job(env, "save", "first", queue=PRO, interaction=interaction)
    await until(held.is_set)
    await ask_job(env, "save", "second", queue=AM)

    await until(lambda: "second" in world.done)
    assert not arrived

    release.set()
    await until(lambda: bool(arrived))


def _slow(call: Any, *, refused: bool = False) -> Any:
    """Hold *call*, a call to Discord already stood in for, until `release` is set, `held` being set
    once it is under way; `answered` then says it returned, or, where *refused*, it raises."""
    import asyncio
    from types import SimpleNamespace

    from tests.support.change_queue import maybe_await

    taken = call.side_effect
    slow = SimpleNamespace(held=asyncio.Event(), release=asyncio.Event(), answered=[])

    async def _hold(*args: Any, **kwargs: Any) -> Any:
        slow.held.set()
        await slow.release.wait()
        slow.answered.append(True)
        if refused:
            raise RuntimeError("Discord refused it")
        return None if taken is None else await maybe_await(taken(*args, **kwargs))

    call.side_effect = _hold
    return slow


@pytest.mark.parametrize("refused", [False, True], ids=["taken", "refused"])
async def test_a_save_goes_through_while_discord_is_slow_to_take_an_acknowledgement(env, refused):
    """Discord is slow to take the acknowledgement of a member's save. That save, and another asked
    meanwhile, are saved before it answers. The member's reply is then updated once the
    acknowledgement is taken, and a save asked after is told as ever where it was refused."""
    import asyncio

    world = World()
    _queue(env, save_kind(world))
    await restart_queue(env.bot)
    interaction, later = member_interaction(env.bot), member_interaction(env.bot)
    slow = _slow(interaction.response.send_message, refused=refused)

    asking = asyncio.create_task(
        ask_job(env, "save", "first", queue=PRO, interaction=interaction)
    )
    await until(slow.held.is_set)
    await asyncio.wait_for(ask_job(env, "save", "second", queue=AM, by_bot=True), 5)
    await until(lambda: world.done == ["first", "second"])
    assert not slow.answered
    assert not interaction.edit_original_response.await_args_list

    slow.release.set()
    await asking
    await ask_job(env, "save", "third", queue=PRO, interaction=later)
    await until(lambda: bool(later.edit_original_response.await_args_list))
    assert bool(interaction.edit_original_response.await_args_list) is not refused


async def test_a_save_waiting_to_be_done_goes_through_while_a_change_s_acknowledgement_is_slow(
    env,
):
    """A member's save is saved and not yet done. Discord is slow to take the acknowledgement of
    another member's change with steps. The save goes through before Discord answers."""
    import asyncio

    from tests.framework.test_change_queue import _ask, _type

    world = World()
    _queue(env, save_kind(world), _type(steps=[]))
    await ask_job(env, "save", "placement", queue=PRO)
    interaction = member_interaction(env.bot)
    slow = _slow(interaction.response.send_message)
    asking = asyncio.create_task(_ask(env, "dummy", interaction=interaction))
    await until(slow.held.is_set)

    await env.bot.change_queue.start()
    await until(lambda: "placement" in world.done)
    assert not slow.answered

    slow.release.set()
    await asking
    await env.bot.change_queue.stop()


async def test_a_save_goes_through_while_discord_is_slow_to_take_a_retry_s_line(env):
    """A calendar is stuck, and the log channel is slow to take the line of a manager's Retry. A
    member's save asked meanwhile is saved before it answers."""
    import asyncio

    world = World(fails={"calendar": missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await run_queue(env.bot)
    [notice] = [message for message in env.bot.log_channel.posted if _buttons(message)]
    await restart_queue(env.bot)
    await until(lambda: world.tried.count("calendar") == 2)
    slow = _slow(env.bot.log_channel.send)
    presser = member_interaction(env.bot, user=_admin())
    presser.message.id = notice.id
    pressing = asyncio.create_task(env.bot.change_queue.retry(notice.id, presser))
    await until(slow.held.is_set)

    await asyncio.wait_for(ask_job(env, "save", "placement", queue=AM), 5)
    await until(lambda: "placement" in world.done)
    assert not slow.answered

    slow.release.set()
    await pressing


async def test_a_cleared_league_is_told_nothing_more_of_the_saves_made_before_it(env):
    """Discord is slow to take the edit of a saved change's reply, and a second save, which fails,
    waits to be told after it. The league's state is then cleared, as a factory reset clears it.
    Neither is told any more: the edit under way is given up and the failure's line is not sent. A
    save asked afterwards is told as ever [ARC-MOD-030]."""
    import asyncio

    world = World(fails={"second": RuntimeError("boom")})
    _queue(env, save_kind(world))
    await restart_queue(env.bot)
    first, third = member_interaction(env.bot), member_interaction(env.bot)
    held, release, arrived = asyncio.Event(), asyncio.Event(), []

    async def _hold(*args: Any, **kwargs: Any) -> None:
        held.set()
        await release.wait()
        arrived.append(True)

    first.edit_original_response.side_effect = _hold
    await ask_job(env, "save", "first", queue=PRO, interaction=first)
    await until(held.is_set)
    await ask_job(env, "save", "second", queue=AM)
    await until(lambda: "second" in world.tried)
    # The second save has failed once it is over.
    for _ in range(200):
        if not await unfinished(env):
            break
        await asyncio.sleep(0.01)
    assert await unfinished(env) == []

    env.bot.change_queue.forget_held()
    release.set()
    await ask_job(env, "save", "third", queue=PRO, interaction=third)
    await until(lambda: bool(third.edit_original_response.await_args_list))

    assert not arrived
    assert not any("❌" in line for line in env.bot.log_channel.sent)


async def test_the_same_save_asked_twice_before_it_starts_is_refused_the_second_time(env):
    """A member's save is asked, then asked again before it has started: the second is refused as a
    repeat. Once another save has been asked for in its queue, the same one is accepted again
    [COR-QUE-015]."""
    world = World()
    _queue(env, save_kind(world))
    again = member_interaction(env.bot)
    await ask_job(env, "save", "move")

    assert await ask_job(env, "save", "move", interaction=again) is None
    assert "has already been asked for" in str(again.response.send_message.call_args)
    await ask_job(env, "save", "other")
    assert await ask_job(env, "save", "move") is not None
    await run_queue(env.bot)

    assert world.done == ["move", "other", "move"]
