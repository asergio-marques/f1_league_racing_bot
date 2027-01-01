"""The register of every kind of post and timed step (#1206): a kind that leaves something out, takes
another's name or closes a circle of waiting stops the bot from starting, as it is added there while
the bot is built.

The kinds are the made-up ones of `tests/support/posts.py`.
"""
from __future__ import annotations

from functools import partial

import pytest

from tests.support.posts import Bulletins, bulletin_kind, post_queue, posting_env, step_kind  # noqa: F401

_NO_REGISTER = pytest.mark.xfail(strict=True, reason="#1206: there is no register of kinds yet")


@_NO_REGISTER
@pytest.mark.parametrize("make, named, without", [
    *(pytest.param(partial(bulletin_kind, Bulletins()), "BulletinKind", part, id=f"a post: {part}")
      for part in ("kind", "place", "channel", "read", "subjects", "wanted", "called", "moments",
                   "caption", "text", "picture")),
    *(pytest.param(step_kind, "BellStep", part, id=f"a step: {part}")
      for part in ("kind", "read", "subjects", "called", "moments", "save")),
])
async def test_a_kind_that_leaves_something_out_stops_the_bot_from_starting(
        posting_env, make, named, without):  # noqa: F811
    """A kind of post, or a timed step, is written without one part of its form. Adding it to the
    register is refused, naming the class and the part left out."""
    with pytest.raises((TypeError, ValueError)) as refused:
        post_queue(posting_env, make(without=without))

    assert named in str(refused.value)
    assert without in str(refused.value)


@_NO_REGISTER
@pytest.mark.parametrize("second", [
    pytest.param(lambda: bulletin_kind(Bulletins(), "notice"), id="two posts"),
    pytest.param(lambda: step_kind("notice"), id="a post and a step"),
])
async def test_two_kinds_of_one_name_stop_the_bot_from_starting(posting_env, second):  # noqa: F811
    """Two kinds are written under one name, whose records the bot could not tell apart. The second
    is refused, naming it."""
    with pytest.raises(ValueError, match="notice"):
        post_queue(posting_env, bulletin_kind(Bulletins(), "notice"), second())


@_NO_REGISTER
async def test_kinds_of_post_written_to_wait_for_each_other_stop_the_bot_from_starting(posting_env):  # noqa: F811
    """A call is written to wait for the sheet, and the sheet for the call, so neither could ever go
    up. The second added is refused, naming both."""
    with pytest.raises(ValueError) as refused:
        post_queue(
            posting_env,
            bulletin_kind(Bulletins(), "call", waits_for_kinds=("sheet",)),
            bulletin_kind(Bulletins(), "sheet", waits_for_kinds=("call",)),
        )

    assert "call" in str(refused.value) and "sheet" in str(refused.value)
