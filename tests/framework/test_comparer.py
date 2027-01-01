"""What the bot finds when it compares the posts that should be up with those that are (#1206).

Each test changes a bulletin (`tests/support/posts.py`) through a save and reads what the bot then
asks to be put right, before any of it is done. That the jobs are saved with the change is pinned in
`test_compare_in_the_save.py`.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests.framework.test_change_queue import _lines
from tests.support.change_queue import restart_queue, run_queue
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    AM,
    NOW,
    PRO,
    Bulletins,
    asked,
    bulletin_kind,
    post_queue,
    posting_env,
    row,
    save_bulletin,
    save_rows,
    set_state,
    standing,
    states,
)

_NOTHING_COMPARES = pytest.mark.xfail(
    strict=True, reason="#1206: nothing compares what is up with what should be yet")

#: A change of a fact that needs a new post, of each that needs an edit, and of one only shown.
NEW_FACT = {"words": "sun"}
EDIT_FACT = {"number": 4}


async def _save_alone(env, *statements, touches=None) -> list[tuple[str, str]]:
    """Save *statements* and give what the bot asks to be put right, none of it done yet."""
    await save_rows(env, *statements, touches=touches)
    await run_queue(env.bot, steps=1)
    return await asked(env)


async def _up(env, *subjects: str, **columns) -> None:
    """Have a bulletin posted for each of *subjects*, by default round 3's, in Pro's channel."""
    for subject in subjects or ("round:3",):
        await save_bulletin(env, subject, **columns)
    await run_queue(env.bot)
    assert await asked(env) == []
    for subject in subjects or ("round:3",):
        assert await states(env, subject) == ["UP"]


@_NOTHING_COMPARES
@pytest.mark.parametrize("changed, asks", [
    pytest.param(NEW_FACT, [("post", "round:3")], id="a fact that needs a new post"),
    pytest.param(EDIT_FACT, [("edit", "round:3")], id="a fact that needs an edit"),
    pytest.param({**NEW_FACT, **EDIT_FACT}, [("post", "round:3")], id="both"),
    pytest.param({"aside": "by email"}, [], id="a fact that does not count"),
    pytest.param({"words": "rain"}, [], id="nothing"),
])
async def test_what_a_changed_fact_asks_for(posting_env, changed, asks):  # noqa: F811
    """A bulletin is up, and a save changes one thing it shows. Words ask for a new post, a number
    for an edit, both for the new post alone; what does not count, and a save that changes nothing,
    ask for nothing."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await _up(posting_env)

    assert await _save_alone(posting_env, row("round:3", **changed)) == asks


@_NOTHING_COMPARES
async def test_posts_are_compared_one_by_one_and_never_by_their_total(posting_env):  # noqa: F811
    """Round 3's bulletin says rain and round 4's sun. One save swaps them, so as many say each as
    before: both are posted again."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await _up(posting_env, "round:3")
    await _up(posting_env, "round:4", words="sun")

    found = await _save_alone(
        posting_env, row("round:3", words="sun"), row("round:4", words="rain"))

    assert sorted(found) == [("post", "round:3"), ("post", "round:4")]


@_NOTHING_COMPARES
@pytest.mark.parametrize("state, same, edited, new", [
    pytest.param("DISCARDED", [], [], [("post", "round:3")], id="discarded"),
    pytest.param("GONE", [], [], [("post", "round:3")], id="deleted by hand"),
    pytest.param("LEFT", [], [], [], id="left as its season ended"),
    pytest.param("CLOSED", [("post", "round:3")], [("post", "round:3")], [("post", "round:3")],
                 id="closed"),
])
async def test_a_post_no_longer_up_comes_back_only_as_its_state_allows(  # noqa: F811
        posting_env, state, same, edited, new):
    """The last post of a round was discarded, deleted by hand, left as it stood when its season was
    completed, or closed by an amendment. A save then changes nothing on it, its number, or its
    words. One discarded or deleted comes back only for the new words, one left never, and one
    closed at once, whatever it showed."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await _up(posting_env)

    for changed, asks in (({}, same), (EDIT_FACT, edited), (NEW_FACT, new)):
        await set_state(posting_env, state)
        assert await _save_alone(posting_env, row("round:3", **changed)) == asks, changed
        if asks:
            await run_queue(posting_env.bot)


@_NOTHING_COMPARES
@pytest.mark.parametrize("state, asks", [
    pytest.param("UP", [("delete", "round:3")], id="up"),
    pytest.param("DISCARDED", [], id="discarded"),
    pytest.param("GONE", [], id="deleted by hand"),
    pytest.param("LEFT", [], id="left"),
])
async def test_where_nothing_should_be_up_only_what_is_up_comes_down(posting_env, state, asks):  # noqa: F811
    """A round's bulletin is no longer wanted. It is deleted where it is up, and nothing is asked
    where it is not."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await _up(posting_env)
    await set_state(posting_env, state)

    assert await _save_alone(posting_env, row("round:3", state="nothing")) == asks


@_NOTHING_COMPARES
async def test_where_what_is_there_is_to_be_left_nothing_is_asked(posting_env):  # noqa: F811
    """Round 3's bulletin is up and round 4 has none. Both are to be left as they are, with new
    words: neither is posted, edited nor deleted."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await _up(posting_env)

    assert await _save_alone(
        posting_env, row("round:3", state="leave", **NEW_FACT), row("round:4", state="leave"),
    ) == []


@_NOTHING_COMPARES
@pytest.mark.parametrize("touches, asks", [
    pytest.param((PRO,), ["round:3"], id="it names Pro's"),
    pytest.param((), [], id="it names none of them"),
    pytest.param(None, ["round:3", "round:8"], id="it does not say"),
])
async def test_only_the_queues_a_save_says_it_touched_are_compared(posting_env, touches, asks):  # noqa: F811
    """A bulletin of Pro and one of Am are to go up. A save that says it touched Pro's queue has
    Pro's alone asked for, and one that says nothing has every queue compared. Each kind reads once,
    for the queues in hand."""
    world = Bulletins()
    post_queue(posting_env, bulletin_kind(world))

    found = await _save_alone(
        posting_env, row("round:3"), row("round:4", state="nothing"), row("round:8", queue=AM),
        touches=touches)

    assert sorted(found) == [("post", subject) for subject in asks]
    assert world.reads == ([] if touches == () else [None if touches is None else [PRO]])


@_NOTHING_COMPARES
async def test_posts_due_together_go_up_by_when_each_was_due_and_then_by_the_fixed_order(posting_env):  # noqa: F811
    """One save makes four posts due in Pro: two kinds due at noon, whose places in the fixed order
    are 2 and 6, and one of each kind due an hour earlier. The earlier two go up first, and of those
    due together the kind that comes first in the order, whichever was added first."""
    post_queue(posting_env, bulletin_kind(Bulletins(), "forecast", place=6),
               bulletin_kind(Bulletins(), "verdict", place=2))
    earlier = NOW - timedelta(hours=1)

    await save_rows(
        posting_env,
        row("a", kind="forecast", words="forecast at noon", due_at=NOW),
        row("b", kind="verdict", words="verdict at noon", due_at=NOW),
        row("c", kind="forecast", words="forecast at 11", due_at=earlier),
        row("d", kind="verdict", words="verdict at 11", due_at=earlier),
    )
    await run_queue(posting_env.bot)

    assert [each.partition(": ")[2].partition(" (")[0] for each in standing(posting_env.pro)] == [
        "verdict at 11", "forecast at 11", "verdict at noon", "forecast at noon"]


@_NOTHING_COMPARES
async def test_a_bug_in_working_out_one_post_leaves_that_post_alone_and_holds_up_nothing(posting_env):  # noqa: F811
    """Round 3's bulletin is up, and working it out now fails on a bug. A save that changes its words
    and adds round 4's goes through: round 4's goes up, round 3's stays as it was, no queue stops,
    and one line in the log channel names round 3's bulletin."""
    world = Bulletins()
    post_queue(posting_env, bulletin_kind(world))
    await _up(posting_env)
    world.breaks.add("round:3")

    await save_rows(posting_env, row("round:3", **NEW_FACT), row("round:4"))
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["No 1: rain (by hand)", "No 1: rain (by hand)"]
    assert await states(posting_env, "round:3") == ["UP"]
    assert await states(posting_env, "round:4") == ["UP"]
    told = [line for line in await _lines(posting_env) if "the bulletin of round:3" in line]
    assert len(told) == 1
    assert "RuntimeError" not in told[0]


@_NOTHING_COMPARES
@pytest.mark.parametrize("between, lines", [
    pytest.param("nothing", 1, id="it goes on failing"),
    pytest.param("it works", 2, id="it worked in between"),
    pytest.param("a restart", 2, id="the bot restarted in between"),
])
async def test_a_bug_in_working_out_a_post_is_told_once(posting_env, between, lines):  # noqa: F811
    """Working out a bulletin fails at two saves. The log channel is told of it once, and again only
    where it worked in between or the bot restarted."""
    world = Bulletins(breaks={"round:3"})
    post_queue(posting_env, bulletin_kind(world))
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)

    if between == "it works":
        world.breaks.clear()
        await save_bulletin(posting_env, number=2)
        await run_queue(posting_env.bot)
        world.breaks.add("round:3")
    elif between == "a restart":
        await restart_queue(posting_env.bot)
        await posting_env.bot.change_queue.stop()
    await save_bulletin(posting_env, number=3)
    await run_queue(posting_env.bot)

    told = [line for line in await _lines(posting_env) if "the bulletin of round:3" in line]
    assert len(told) == lines


@_NOTHING_COMPARES
async def test_a_bug_in_what_a_whole_kind_reads_leaves_that_kind_alone(posting_env):  # noqa: F811
    """Two kinds are up, and what the first reads fails on a bug. A save that changes both goes
    through: the first kind's post stays as it was, neither posted again nor deleted, the second's
    is posted again, and one line names the first kind."""
    world = Bulletins()
    post_queue(posting_env, bulletin_kind(world, "forecast"), bulletin_kind(Bulletins(), "sheet"))
    await _up(posting_env, "round:3", kind="forecast")
    await _up(posting_env, "round:4", kind="sheet")
    world.read_fails = RuntimeError("a fault in reading them")

    await save_rows(posting_env, row("round:3", kind="forecast", **NEW_FACT),
                    row("round:4", kind="sheet", **NEW_FACT))
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["No 1: rain (by hand)", "No 1: sun (by hand)"]
    assert len([line for line in await _lines(posting_env) if "forecast" in line]) == 1
