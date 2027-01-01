"""A post somebody deletes on Discord (#1206): the bot hears of it, records it and says so once, and
the post stays deleted until something on it calls for a new one.

The posts are the made-up bulletins of `tests/support/posts.py`. Its `listen` has Discord tell the
bot of every message deleted, the bot's own deletions included.
"""
from __future__ import annotations

import asyncio

import pytest

from tests.framework.test_change_queue import _lines
from tests.support.change_queue import restart_queue, run_queue
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    AM,
    OTHER_CHANNEL,
    PRO,
    Bulletins,
    asked,
    bulletin_channel,
    bulletin_kind,
    channel_row,
    delete_by_hand,
    delete_channel,
    heard,
    listen,
    post_queue,
    post_rows,
    posting_env,
    row,
    save_bulletin,
    save_rows,
    standing,
    start_again,
    states,
)
from tests.support.queue_jobs import until

_NOT_HEARD = pytest.mark.xfail(
    strict=True, reason="#1206: the bot does not hear of a post deleted by hand yet")

RAIN = "No 1: rain (by hand)"
SUN = "No 1: sun (by hand)"
#: Words too long for one message: three messages, beginning with "No 1", b and c.
LONG = "|".join(letter * 1500 for letter in "abc")


async def _up(env, *statements) -> None:
    """Have the bulletins of *statements* up, or round 3's, the bot hearing of every deletion."""
    post_queue(env, bulletin_kind(Bulletins()))
    await save_rows(env, *(statements or (row("round:3"),)))
    await run_queue(env.bot)
    assert await asked(env) == []
    listen(env)


async def _told_of(env, subject: str) -> int:
    """How many lines of the log channel name the bulletin of *subject*."""
    return len([line for line in await _lines(env) if f"the bulletin of {subject}" in line])


@_NOT_HEARD
async def test_a_post_deleted_by_hand_stays_deleted_and_is_told_once(posting_env):  # noqa: F811
    """Somebody deletes a bulletin. It is recorded as gone, and one line in the log channel names it.
    Neither a changed number nor a restart brings it back or tells of it again; new words do bring a
    new one."""
    await _up(posting_env)

    await delete_by_hand(posting_env, posting_env.pro, posting_env.pro.posted[0].id)
    assert await states(posting_env) == ["GONE"]
    await save_bulletin(posting_env, number=4)
    await run_queue(posting_env.bot)
    await start_again(posting_env)
    assert standing(posting_env.pro) == []
    assert await _told_of(posting_env, "round:3") == 1

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    assert standing(posting_env.pro) == ["No 4: sun (by hand)"]


async def test_several_posts_deleted_at_once_are_each_recorded(posting_env):  # noqa: F811
    """Another bot clears two of Pro's three bulletins in one go. Both are recorded as gone, with a
    line for each, and the third is still up."""
    await _up(posting_env, row("round:3"), row("round:4"), row("round:5", words="sun"))
    first, second, _third = (message.id for message in posting_env.pro.posted)

    await delete_by_hand(posting_env, posting_env.pro, first, second)

    assert standing(posting_env.pro) == [SUN]
    for subject, state, lines in (("round:3", "GONE", 1), ("round:4", "GONE", 1), ("round:5", "UP", 0)):
        assert await states(posting_env, subject) == [state]
        assert await _told_of(posting_env, subject) == lines


@pytest.mark.parametrize("part", [0, 1, 2])
async def test_what_is_left_of_a_post_deleted_in_part_comes_down_with_its_replacement(posting_env, part):  # noqa: F811
    """Somebody deletes one message of a bulletin that stands in three. The part is not put back, and
    one line names the bulletin. Once its words change, the new one goes up and the two messages left
    of the old one come down."""
    await _up(posting_env, row("round:3", words=LONG))

    await delete_by_hand(posting_env, posting_env.pro, posting_env.pro.posted[part].id)
    assert len(posting_env.pro.tries) == 3
    assert await _told_of(posting_env, "round:3") == 1

    await save_bulletin(posting_env, words="sun")
    await run_queue(posting_env.bot)
    assert standing(posting_env.pro) == [SUN]
    assert await asked(posting_env) == []


async def test_every_post_of_a_deleted_channel_is_gone(posting_env):  # noqa: F811
    """Somebody deletes Pro's channel, with two bulletins in it. Both are recorded as gone, and Am's
    is still up. Pro is given another channel, and the two are not brought back there."""
    other = bulletin_channel(posting_env, OTHER_CHANNEL)
    await _up(posting_env, row("round:3"), row("round:4"), row("round:8", queue=AM))

    await delete_channel(posting_env, posting_env.pro)
    assert [(each["subject"], each["state"]) for each in await post_rows(posting_env)] == [
        ("round:3", "GONE"), ("round:4", "GONE"), ("round:8", "UP")]

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)
    assert other.tries == []
    assert await asked(posting_env) == []


@pytest.mark.parametrize("words", ["rain", LONG], ids=["one message", "three messages"])
async def test_the_bot_does_not_take_its_own_deletion_for_somebody_else_s(posting_env, words):  # noqa: F811
    """A bulletin is replaced, and another is no longer wanted. Discord tells the bot of each message
    it deleted itself. Neither is recorded as deleted by hand, the log channel says nothing, and the
    replacement stays up."""
    await _up(posting_env, row("round:3", words=words), row("round:4", words=words))

    await save_rows(posting_env, row("round:3", words="sun"), row("round:4", state="nothing"))
    await run_queue(posting_env.bot)
    assert posting_env.hearing
    await heard(posting_env)

    assert standing(posting_env.pro) == [SUN]
    assert "GONE" not in [each["state"] for each in await post_rows(posting_env)]
    assert await _lines(posting_env) == []


@pytest.mark.parametrize("where", ["another message of the channel", "another server"])
async def test_a_deletion_that_is_not_of_the_bot_s_posts_is_passed_over(posting_env, where):  # noqa: F811
    """A message the bot never posted is deleted in Pro's channel, or Discord tells the bot of a
    deletion on a server that is not the league's. The bulletin is still recorded as up, and the log
    channel says nothing."""
    await _up(posting_env)
    [mine] = posting_env.pro.posted

    if where == "another server":
        await delete_by_hand(posting_env, posting_env.pro, mine.id, server=999)
    else:
        await delete_by_hand(posting_env, posting_env.pro, 1)

    assert await states(posting_env) == ["UP"]
    assert await _lines(posting_env) == []


async def test_a_post_deleted_by_hand_while_its_replacement_is_being_sent(posting_env):  # noqa: F811
    """Discord is slow to take the bulletin that is to replace another, and somebody deletes the old
    one meanwhile. The new one goes up once, is recorded as up, and nothing is stuck."""
    await _up(posting_env)
    [old] = posting_env.pro.posted
    sending = posting_env.pro.hold()
    await restart_queue(posting_env.bot)
    await save_bulletin(posting_env, words="sun")
    await until(sending.entered.is_set)

    await delete_by_hand(posting_env, posting_env.pro, old.id, run=False)
    sending.release.set()
    await until(lambda: standing(posting_env.pro) == [SUN])
    await heard(posting_env)

    assert [this.content for this in posting_env.pro.tries] == [RAIN, SUN]
    up = [each["message_ids"] for each in await post_rows(posting_env) if each["state"] == "UP"]
    assert up == [[posting_env.pro.posted[0].id]]
    assert await asked(posting_env) == []


async def test_the_bot_s_deletions_in_an_edit_are_heard_before_the_edit_is_recorded(posting_env):  # noqa: F811
    """A bulletin stands as text in three messages, and a picture can be had when its number changes:
    the edit puts the picture in the first and deletes the other two. The bot hears of those
    deletions while the edit is still being tried. The bulletin is not taken for deleted by
    somebody else: it is recorded as up in its one message, and the log channel says nothing."""
    world = Bulletins()
    post_queue(posting_env, bulletin_kind(world))
    await save_rows(posting_env, row("round:3", words=LONG))
    await run_queue(posting_env.bot)
    listen(posting_env)
    channel = posting_env.pro
    assert len(channel.posted) == 3
    kept = channel.posted[0].id
    deleted, record = asyncio.Event(), asyncio.Event()
    last = channel.posted[-1]
    delete = last.delete.side_effect

    async def _delete_then_wait():
        await delete()
        deleted.set()
        await record.wait()

    last.delete.side_effect = _delete_then_wait
    world.picture = "drawn"
    await restart_queue(posting_env.bot)
    await save_bulletin(posting_env, number=4)
    await until(deleted.is_set)
    await heard(posting_env, run=False)
    await asyncio.sleep(0.1)
    record.set()
    await until(lambda: ("edit", channel.id, kept) in posting_env.events)
    for _ in range(50):
        await asyncio.sleep(0.01)

    [up] = await post_rows(posting_env)
    assert (up["state"], up["message_ids"]) == ("UP", [kept])
    assert await _lines(posting_env) == []
    assert await asked(posting_env) == []
