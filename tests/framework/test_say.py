"""A message said once (#1206): saved with the change that says it, then posted, tried again and
recorded as any post is, and never worked out again.

`save_rows` of `tests/support/posts.py` is a save that says one, in the bulletins' channel.
"""
from __future__ import annotations

from typing import Any

import pytest

from tests.framework.test_change_queue import _lines
from tests.support.change_queue import discard_job, run_queue
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    OTHER_CHANNEL,
    PRO,
    Bulletins,
    asked,
    bulletin_channel,
    bulletin_kind,
    channel_row,
    delete_by_hand,
    listen,
    post_queue,
    posting_env,
    row,
    save_bulletin,
    save_rows,
    standing,
    start_again,
)
from tests.support.queue_jobs import missing_access

_NOTHING_SAID = pytest.mark.xfail(
    strict=True, reason="#1206: no save can say a message of its own yet")

WORDS = "No more bulletins."
CALLED = "the notice that there are no more bulletins"
RAIN = "No 1: rain (by hand)"


def _notice(**more: Any) -> dict[str, Any]:
    """What a save says: `WORDS`, in Pro's queue."""
    return {"queue": PRO, "words": WORDS, "called": CALLED, **more}


@pytest.mark.parametrize("fails, said", [
    pytest.param(False, [WORDS], id="saved"), pytest.param(True, [], id="not saved"),
])
async def test_a_message_is_said_only_with_the_change_that_says_it(posting_env, fails, said):  # noqa: F811
    """A save says a message that calls a role. Where the save goes through it is posted, calling the
    role; where the save fails on a bug, it never is."""
    post_queue(posting_env, bulletin_kind(Bulletins()))

    await save_rows(posting_env, says=_notice(notify=[900]), fails=fails)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == said
    assert [this.notifies for this in posting_env.pro.tries] == [[900]] * len(said)


@pytest.mark.parametrize("then", [
    "another save", pytest.param("a restart", marks=_NOTHING_SAID),
    pytest.param("it is deleted by hand", marks=_NOTHING_SAID),
])
async def test_a_message_is_said_once(posting_env, then):  # noqa: F811
    """A message was said. Another save of the same division, a restart, or somebody deleting it does
    not have it said again."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_rows(posting_env, says=_notice())
    await run_queue(posting_env.bot)
    [message] = posting_env.pro.posted

    if then == "another save":
        await save_bulletin(posting_env)
        await run_queue(posting_env.bot)
    elif then == "a restart":
        await start_again(posting_env)
    else:
        listen(posting_env)
        await delete_by_hand(posting_env, posting_env.pro, message.id)
        await start_again(posting_env)

    assert [this.content for this in posting_env.pro.tries].count(WORDS) == 1
    assert message in posting_env.pro.posted or then == "it is deleted by hand"


async def test_the_same_words_said_by_two_saves_are_said_twice(posting_env):  # noqa: F811
    """Two saves, one straight after the other, each say the same words, as a module switched off
    twice would. Both messages go up."""
    post_queue(posting_env, bulletin_kind(Bulletins()))

    await save_rows(posting_env, says=_notice())
    await save_rows(posting_env, row("round:3", state="nothing"), says=_notice())
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == [WORDS, WORDS]


@_NOTHING_SAID
async def test_a_discarded_message_is_never_said(posting_env):  # noqa: F811
    """A message is refused by Discord, and a league admin discards it: the line names it. With the
    permission back, neither another save nor a restart says it."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    posting_env.pro.fails = missing_access()
    await save_rows(posting_env, says=_notice())
    await run_queue(posting_env.bot)

    await discard_job(posting_env.bot, lane=PRO)
    posting_env.pro.fails = None
    await save_bulletin(posting_env)
    await start_again(posting_env)

    assert standing(posting_env.pro) == [RAIN]
    [line] = [line for line in await _lines(posting_env) if "| Discarded" in line]
    assert CALLED in line


async def test_a_message_moves_with_its_channel(posting_env):  # noqa: F811
    """A message that called a role stands in Pro's channel, and the channel is changed. It goes up in
    the new one, notifying nobody, and comes down from the old one."""
    other = bulletin_channel(posting_env, OTHER_CHANNEL)
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_rows(posting_env, says=_notice(notify=[900]))
    await run_queue(posting_env.bot)

    await save_rows(posting_env, channel_row(PRO, OTHER_CHANNEL))
    await run_queue(posting_env.bot)

    assert (standing(posting_env.pro), standing(other)) == ([], [WORDS])
    assert [this.notifies for this in other.tries] == [[]]


@_NOTHING_SAID
@pytest.mark.parametrize("ends, left", [
    pytest.param("it goes up", [WORDS], id="until it is up"),
    pytest.param("it is discarded", [], id="until it is discarded"),
])
async def test_a_deletion_waits_for_a_message_to_be_read_first(posting_env, ends, left):  # noqa: F811
    """A bulletin is up. One save takes it down and says a message that is to be read first, which
    Discord refuses. The bulletin stays up, a restart included, until the message goes up or a league
    admin discards it; then it comes down."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    posting_env.pro.fails = missing_access()

    await save_rows(posting_env, row("round:3", state="nothing"), says=_notice(read_first=True))
    await run_queue(posting_env.bot)
    await start_again(posting_env)
    assert standing(posting_env.pro) == [RAIN]

    if ends == "it is discarded":
        await discard_job(posting_env.bot, lane=PRO)
    posting_env.pro.fails = None
    posting_env.clock.advance(minutes=5)
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == left
    assert await asked(posting_env) == []
