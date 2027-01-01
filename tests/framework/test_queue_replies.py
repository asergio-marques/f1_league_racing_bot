"""What the reply of a save says of the post that follows it (#1206): saved and being posted, then
posted, or why it is not up.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations. The reply of a save that fails or is refused is in `test_queue_saves.py`, and what the
log channel says of a stuck post in `test_stop_notice.py`.
"""
from __future__ import annotations

from typing import Any

import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    _lines,
    _queue,
    env,
)
from tests.support.change_queue import (
    discard_job,
    member_interaction,
    restart_queue,
    run_queue,
    updated_reply,
)
from tests.support.queue_jobs import (
    World,
    ask_job,
    missing_access,
    post_channel,
    post_kind,
    save_kind,
    until,
)

_NO_REPLIES = "#1206: a reply does not say yet what became of the post that follows a save"

PRO = "division:1"
CHANNEL = 601
CALENDAR = "the calendar"

POSTING = "Saved. Posting the calendar…"
POSTED = "✅ Saved, and the calendar is posted."


def _reads(interaction: Any) -> str:
    """What the member's reply reads now: its last update, each of these replies being one line."""
    return updated_reply(interaction).rpartition("\n")[2]


async def _save(env, name: str) -> Any:
    """A member's save *name* in Pro's queue, which asks for the calendar; gives their
    interaction."""
    interaction = member_interaction(env.bot)
    await ask_job(env, "save", name, queue=PRO, interaction=interaction, posts=[CALENDAR],
                  channel=CHANNEL)
    return interaction


@pytest.mark.xfail(strict=True, reason=_NO_REPLIES)
async def test_the_reply_says_saved_while_the_post_goes_up_and_posted_once_it_is(env):
    """A member moves a round, and the calendar is posted after the save. While Discord takes it
    the reply says it is saved and the calendar is being posted; then, that it is posted."""
    world = World()
    sending = world.hold(CALENDAR)
    _queue(env, save_kind(world), post_kind(world))
    await restart_queue(env.bot)

    interaction = await _save(env, "move")
    await until(sending.entered.is_set)
    await until(lambda: _reads(interaction) == POSTING)

    sending.release.set()
    await until(lambda: _reads(interaction) == POSTED)


@pytest.mark.xfail(strict=True, reason=_NO_REPLIES)
@pytest.mark.parametrize("error, after_one_try, opens, names, ends", [
    pytest.param(missing_access(), None, "⚠️ Saved, but the calendar isn't up: ", f"<#{CHANNEL}>",
                 "It will go up once that's fixed.", id="for the league to fix"),
    pytest.param(ConnectionResetError(104, "Connection reset by peer"), POSTING,
                 "⚠️ Saved, but the calendar isn't up yet: ", "Discord could not be reached",
                 "I'll keep trying.", id="temporary"),
    pytest.param(RuntimeError("boom"), None, "⚠️ Saved, but the calendar isn't up: ",
                 "the bot hit an internal fault",
                 "A league manager can press Retry on its notice in the log channel.",
                 id="the bot's own fault"),
])
async def test_the_reply_says_why_the_post_is_not_up_as_its_notice_appears(
    env, error, after_one_try, opens, names, ends,
):
    """A member's save goes through, and the calendar after it fails: the bot may not post in its
    channel, Discord cannot be reached, or the bot has a bug. The reply says so when the notice goes
    up, which for a temporary fault is at the second try; until then it says the calendar is being
    posted. Once it goes up, the same reply says it is posted."""
    world = World(fails={CALENDAR: error})
    post_channel(env, CHANNEL, view_channel=True)
    _queue(env, save_kind(world), post_kind(world))
    interaction = await _save(env, "move")
    await run_queue(env.bot)

    if after_one_try is not None:
        assert _reads(interaction) == after_one_try
        env.clock.advance(minutes=1)
        await run_queue(env.bot)
    reply = _reads(interaction)
    assert reply.startswith(opens) and names in reply and reply.endswith(ends)

    world.fails.clear()
    post_channel(env, CHANNEL, view_channel=True, send_messages=True)
    env.clock.advance(minutes=5)
    await run_queue(env.bot)
    assert _reads(interaction) == POSTED


@pytest.mark.xfail(strict=True, reason=_NO_REPLIES)
async def test_two_saves_that_wait_for_one_post_are_both_told_of_it(env):
    """A member's save leaves the calendar stuck. A second save needs the same calendar: it is not
    added again, and its reply says the calendar is not up, as the first one's does. Once it goes
    up, a single time, both replies say so."""
    world = World(fails={CALENDAR: missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    first = await _save(env, "move")
    await run_queue(env.bot)
    second = await _save(env, "another move")
    await run_queue(env.bot)
    assert _reads(first).startswith("⚠️ Saved, but the calendar isn't up: ")
    assert _reads(second) == _reads(first)

    world.fails.clear()
    env.clock.advance(minutes=1)
    await run_queue(env.bot)

    assert world.done == ["move", "another move", CALENDAR]
    assert _reads(first) == _reads(second) == POSTED


@pytest.mark.xfail(strict=True, reason=_NO_REPLIES)
@pytest.mark.parametrize("ends, says", [
    pytest.param("discarded", "⚠️ Saved, but the calendar was discarded, so it was not posted.",
                 id="discarded"),
    pytest.param("unneeded", "✅ Saved. The calendar is no longer needed, so it was not posted.",
                 id="no longer needed"),
])
async def test_the_reply_no_longer_promises_a_post_that_will_not_go_up(env, ends, says):
    """A member's save leaves the calendar stuck, and its reply says it will go up. A league admin
    then discards it, or it is no longer needed: the reply says that instead."""
    world = World(fails={CALENDAR: missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    interaction = await _save(env, "move")
    await run_queue(env.bot)
    assert _reads(interaction).endswith("It will go up once that's fixed.")

    if ends == "discarded":
        await discard_job(env.bot, lane=PRO)
    else:
        world.unneeded.add(CALENDAR)
        env.clock.advance(minutes=1)
        await run_queue(env.bot)

    assert _reads(interaction) == says


@pytest.mark.xfail(strict=True, reason=_NO_REPLIES)
@pytest.mark.parametrize("restarted", [
    pytest.param(False, id="fourteen minutes on"), pytest.param(True, id="after a restart"),
])
async def test_a_post_that_goes_up_too_late_for_the_reply_is_told_in_the_log_channel_alone(
    env, restarted,
):
    """A member's save leaves the calendar stuck. It goes up fifteen minutes later, or after the bot
    restarts: the reply is not updated again, and the log channel says the calendar went through."""
    world = World(fails={CALENDAR: missing_access()})
    _queue(env, save_kind(world), post_kind(world))
    interaction = await _save(env, "move")
    await run_queue(env.bot)
    told = updated_reply(interaction)
    assert told

    world.fails.clear()
    if restarted:
        await restart_queue(env.bot)
    else:
        env.clock.advance(minutes=15)
    await run_queue(env.bot)

    assert world.done == ["move", CALENDAR]
    assert updated_reply(interaction) == told
    assert any(line.startswith("✅") and CALENDAR in line for line in await _lines(env))
