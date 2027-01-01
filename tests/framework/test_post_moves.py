"""The posts of a division move with its channel (#1206, #688): each goes up in the new channel as it
stood, notifying nobody, and comes down from the old one after.

The posts are the made-up bulletins of `tests/support/posts.py`, sent from Pro's channel to another.
"""
from __future__ import annotations

import asyncio

import pytest

from tests.support.change_queue import restart_queue, run_queue, stopped_job
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    OTHER_CHANNEL,
    PRO,
    PRO_CHANNEL,
    Bulletins,
    asked,
    bulletin_channel,
    bulletin_kind,
    channel_row,
    delete_channel,
    post_queue,
    post_rows,
    posting_env,
    row,
    save_bulletin,
    save_rows,
    set_state,
    standing,
    start_again,
    states,
)
from tests.support.queue_jobs import missing_access, until

_NOT_MOVED = pytest.mark.xfail(
    strict=True, reason="#1206: no post moves when its channel is changed yet")

RAIN = "No 1: rain (by hand)"
SUN = "No 1: sun (by hand)"
#: Words too long for one message: three messages, beginning with "No 1", b and c.
LONG = "|".join(letter * 1500 for letter in "abc")


@pytest.fixture
def other(posting_env):  # noqa: F811
    """The channel Pro's bulletins are sent to."""
    return bulletin_channel(posting_env, OTHER_CHANNEL)


async def _up(env, **columns) -> None:
    """Have round 3's bulletin up in Pro's channel."""
    post_queue(env, bulletin_kind(Bulletins()))
    await save_bulletin(env, **columns)
    await run_queue(env.bot)
    assert await states(env) == ["UP"]


@_NOT_MOVED
@pytest.mark.parametrize("words", ["rain", LONG], ids=["one message", "three messages"])
async def test_a_post_moves_whole_as_it_stood_and_notifies_nobody(posting_env, other, words):  # noqa: F811
    """A bulletin is up, in one message or in three, mentioning its role. One save changes Pro's
    channel, and a thing the bulletin shows that does not count. It goes up in the new channel
    exactly as it stood, notifying nobody, and then every message of it is deleted from the old one.
    The record names the new channel and messages."""
    await _up(posting_env, words=words, role=900)
    stood = standing(posting_env.pro)
    put_up = len(posting_env.events)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL), row("round:3", aside="by email"))
    await run_queue(posting_env.bot)

    assert standing(other) == stood
    assert standing(posting_env.pro) == []
    assert [this.notifies for this in other.tries] == [[]] * len(stood)
    assert [(what, where) for what, where, _message in posting_env.events[put_up:]] == [
        *[("post", OTHER_CHANNEL)] * len(stood), *[("delete", PRO_CHANNEL)] * len(stood)]
    [record] = [each for each in await post_rows(posting_env) if each["state"] == "UP"]
    assert (record["channel_id"], record["message_ids"]) == (
        OTHER_CHANNEL, [each.id for each in other.posted])


@_NOT_MOVED
async def test_a_post_that_changes_as_its_channel_does_goes_up_new_in_the_new_channel(posting_env, other):  # noqa: F811
    """One save changes Pro's channel and the bulletin's words. The new one goes up once, in the new
    channel, mentioning the role; the old one never moves, and comes down."""
    await _up(posting_env, role=900)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL), row("round:3", words="sun"))
    await run_queue(posting_env.bot)

    assert [(this.content, this.notifies) for this in other.tries] == [(f"<@&900> {SUN}", [900])]
    assert standing(posting_env.pro) == []


@_NOT_MOVED
@pytest.mark.parametrize("state", ["DISCARDED", "GONE", "LEFT"])
async def test_a_post_that_is_not_up_does_not_move(posting_env, other, state):  # noqa: F811
    """The last bulletin of a round was discarded, deleted by hand, or left as its season was
    completed. Pro's channel is changed: nothing is posted in the new one, and nothing is deleted."""
    await _up(posting_env)
    await set_state(posting_env, state)
    before = list(posting_env.events)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert other.tries == []
    assert posting_env.events == before
    assert await states(posting_env) == [state]


@_NOT_MOVED
async def test_a_post_that_is_to_come_down_comes_down_where_it_stands(posting_env, other):  # noqa: F811
    """A bulletin is no longer wanted, and Discord refuses to delete it. Pro's channel is changed:
    it is not posted in the new one, and is deleted from the old one once Discord allows it."""
    await _up(posting_env)
    posting_env.pro.fails_delete = missing_access()
    await save_bulletin(posting_env, state="nothing")
    await run_queue(posting_env.bot)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    posting_env.pro.fails_delete = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert other.tries == []
    assert standing(posting_env.pro) == []
    assert await asked(posting_env) == []


@_NOT_MOVED
@pytest.mark.parametrize("replaces", [
    pytest.param(False, id="nothing up before it"), pytest.param(True, id="one up before it"),
])
async def test_a_post_stuck_in_the_old_channel_goes_up_at_once_in_the_new(posting_env, other, replaces):  # noqa: F811
    """A bulletin is stuck, the bot having lost the permission to post in Pro's channel, which it
    never gets back; the one it is to replace may still be up there. Pro's channel is changed. The
    stuck one goes up in the new channel at once, mentioning its role, as it is its first time. The
    one before it does not move, and comes down."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    if replaces:
        await save_bulletin(posting_env, role=900)
        await run_queue(posting_env.bot)
    posting_env.pro.fails = missing_access()
    await save_bulletin(posting_env, words="sun", role=900)
    await run_queue(posting_env.bot)
    assert await stopped_job(posting_env.db_path, PRO) is not None

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert [(this.content, this.notifies) for this in other.tries] == [(f"<@&900> {SUN}", [900])]
    assert standing(posting_env.pro) == []
    assert await asked(posting_env) == []


@_NOT_MOVED
async def test_where_the_old_channel_is_gone_there_is_nothing_to_move(posting_env, other):  # noqa: F811
    """Pro's channel is deleted from the server while the bot is off, and Pro is given another. The
    bulletin that stood in it is not brought back and nothing is stuck. Once its words change, it
    goes up in the new channel."""
    await _up(posting_env)
    await delete_channel(posting_env, posting_env.pro)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    assert other.tries == []
    assert await states(posting_env) == ["GONE"]
    assert await asked(posting_env) == []

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    assert standing(other) == [SUN]


@_NOT_MOVED
async def test_a_post_stays_in_the_old_channel_until_the_new_one_takes_it(posting_env, other):  # noqa: F811
    """Pro's channel is changed to one the bot may not post in. The bulletin stays up in the old
    channel. Once the permission is there, it moves."""
    await _up(posting_env)
    other.fails = missing_access()
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    assert standing(posting_env.pro) == [RAIN]

    other.fails = None
    posting_env.clock.advance(minutes=1)
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], [RAIN])


@_NOT_MOVED
@pytest.mark.parametrize("last, stands_in", [
    pytest.param(504, 504, id="to a third channel"),
    pytest.param(PRO_CHANNEL, PRO_CHANNEL, id="and back"),
])
async def test_two_moves_close_together_make_one_or_none(posting_env, other, last, stands_in):  # noqa: F811
    """Pro's channel is changed twice before the bulletin moves: to another and on to a third, or to
    another and back. Nothing is ever posted in the one in between. The bulletin stands in the last,
    and was not posted again where that is where it stood."""
    third = bulletin_channel(posting_env, 504)
    await _up(posting_env)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await save_rows(posting_env, channel_row(PRO, last))
    await run_queue(posting_env.bot)

    assert other.tries == []
    channels = {PRO_CHANNEL: posting_env.pro, 504: third}
    assert {where: standing(each) for where, each in channels.items()} == {
        where: [RAIN] if where == stands_in else [] for where in channels}
    assert len(posting_env.pro.tries) == 1


@_NOT_MOVED
async def test_a_channel_changed_again_while_a_post_is_moving_has_it_follow(posting_env, other):  # noqa: F811
    """Discord is slow to take a bulletin in its new channel, and the channel is changed again
    meanwhile. The bulletin ends up in the last one alone."""
    third = bulletin_channel(posting_env, 504)
    await _up(posting_env)
    sending = other.hold()
    await restart_queue(posting_env.bot)
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await until(sending.entered.is_set)

    await save_rows(posting_env, channel_row(PRO, 504))
    await asyncio.sleep(0.05)
    sending.release.set()
    await until(lambda: standing(third) == [RAIN] and not other.posted and not posting_env.pro.posted)
    await run_queue(posting_env.bot)

    assert len(third.tries) == 1
    assert await asked(posting_env) == []


@_NOT_MOVED
async def test_a_stop_as_a_post_moves_leaves_one_copy(posting_env, other):  # noqa: F811
    """The bot stops once Discord has taken a bulletin in its new channel and before that is recorded.
    Back within a minute, it finds the same message by its tag: one copy stands, in the new channel."""
    await _up(posting_env)
    other.loses_the_answer = asyncio.CancelledError()
    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    with pytest.raises(asyncio.CancelledError):
        await run_queue(posting_env.bot)

    posting_env.clock.advance(minutes=1)
    await start_again(posting_env)

    assert (standing(posting_env.pro), standing(other)) == ([], [RAIN])
