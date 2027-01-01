"""The bot compares inside the save (#1206): what a save changes and the posts it then asks for are
one write, whoever asked for the save and whatever kind it is.

The posts are the made-up bulletins of `tests/support/posts.py`. What a comparison finds is in
`test_comparer.py`.
"""
from __future__ import annotations

from typing import Any

import pytest

from leaguebot.framework.db.database import get_connection
from tests.support.change_queue import (
    member_interaction,
    restart_queue,
    run_queue,
    updated_reply,
)
from tests.support.posts import (  # noqa: F401 — `posting_env` is the fixture
    WHAT,
    Bulletins,
    asked,
    bulletin_kind,
    post_queue,
    posting_env,
    row,
    save_bulletin,
    save_rows,
    standing,
    states,
)
from tests.support.queue_jobs import until

_NOTHING_COMPARES = pytest.mark.xfail(
    strict=True, reason="#1206: no save compares the posts before it is committed yet")


async def _bulletins(env: Any) -> list[str]:
    async with get_connection(env.db_path) as db:
        cursor = await db.execute("SELECT subject FROM bulletins ORDER BY subject")
        return [row["subject"] for row in await cursor.fetchall()]


@_NOTHING_COMPARES
@pytest.mark.parametrize("fault", ["in the save", "as a post is asked for"])
async def test_a_change_and_the_posts_it_asks_for_are_saved_together_or_not_at_all(posting_env, fault):  # noqa: F811
    """A member's save adds a bulletin, and a fault meets it in the save itself, or in the database
    as the post is asked for. Neither the bulletin nor its post is saved, the member is told that
    nothing was, and the next save, with the fault gone, brings both."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    interaction = member_interaction(posting_env.bot)
    if fault == "as a post is asked for":
        async with get_connection(posting_env.db_path) as db:
            await db.execute(
                "CREATE TRIGGER no_post BEFORE INSERT ON queued_changes WHEN NEW.work = 'POST' "
                "BEGIN SELECT RAISE(ABORT, 'disk fault'); END")
            await db.commit()

    await save_rows(posting_env, row("round:3"), interaction=interaction,
                    fails=fault == "in the save")
    await run_queue(posting_env.bot)

    assert await _bulletins(posting_env) == []
    assert await asked(posting_env) == []
    assert await states(posting_env) == []
    assert "Nothing was saved" in updated_reply(interaction)

    if fault == "as a post is asked for":
        async with get_connection(posting_env.db_path) as db:
            await db.execute("DROP TRIGGER no_post")
            await db.commit()
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot)
    assert await states(posting_env) == ["UP"]


@_NOTHING_COMPARES
async def test_a_stop_straight_after_the_save_loses_no_post(posting_env):  # noqa: F811
    """The bot stops as soon as a save is committed, before anything is posted. It starts again, and
    the bulletin goes up, once."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env)
    await run_queue(posting_env.bot, steps=1)
    assert standing(posting_env.pro) == []

    await restart_queue(posting_env.bot)
    await until(lambda: bool(posting_env.pro.posted))
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["No 1: rain (by hand)"]


@_NOTHING_COMPARES
async def test_two_saves_close_together_make_one_post(posting_env):  # noqa: F811
    """Two saves change a bulletin's words before the first has been posted. It goes up once, with
    the later words."""
    post_queue(posting_env, bulletin_kind(Bulletins()))
    await save_bulletin(posting_env, words="rain")
    await save_bulletin(posting_env, words="sun")

    await run_queue(posting_env.bot)

    assert [this.content for this in posting_env.pro.tries] == ["No 1: sun (by hand)"]
    assert await states(posting_env) == ["UP"]


def _old_command(step: str, writes: frozenset[str] | None) -> Any:
    """One of today's commands, its one job adding a bulletin: in a save of its own, or as the
    record of work done outside one. *writes* are the tables its kind declares, None for none."""
    from leaguebot.framework.models.change import PlannedStep, StepKind, StepResult, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step

    async def _go(_ctx: Any) -> Any:
        return Verdict.go()

    async def _write(db: Any, *_ctx: Any) -> Any:
        await db.execute(*row("round:3"))
        return StepResult()

    async def _act(_ctx: Any) -> Any:
        return StepResult()

    async def _record(db: Any, _ctx: Any, _result: Any) -> None:
        await _write(db)

    saving = (Step("write", StepKind.SAVE, _write) if step == "a save"
              else Step("write", StepKind.ACT, _act, record=_record))
    return ChangeType(
        kind="old", opening=(PlannedStep("write"),), steps={"write": saving}, check=_go,
        key=lambda _payload: "old", doing=lambda _payload: "Doing the old thing",
        outcome=lambda _ctx: "✅ Done.", writes=writes,
    )


@_NOTHING_COMPARES
@pytest.mark.parametrize("step, writes", [
    pytest.param("a save", None, id="a saving step"),
    pytest.param("a record", None, id="a record"),
    pytest.param("a save", frozenset({"bulletins"}), id="a kind that declares its tables"),
])
async def test_a_saving_step_of_today_s_commands_compares_too(posting_env, step, writes):  # noqa: F811
    """One of today's commands, made of steps, adds a bulletin: in a saving step, in the record of a
    step, or under a kind that declares the one table it writes. The bulletin goes up, and the
    queue does not stop."""
    post_queue(posting_env, bulletin_kind(Bulletins()), types=[_old_command(step, writes)])

    await posting_env.bot.change_queue.ask(
        "old", {}, what=WHAT, interaction=member_interaction(posting_env.bot))
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["No 1: rain (by hand)"]


@_NOTHING_COMPARES
async def test_what_a_post_records_as_it_goes_up_is_compared_too(posting_env):  # noqa: F811
    """A second bulletin is wanted only once the first is up. One save adds both: the second goes up
    after the first, with no further save."""
    post_queue(posting_env, bulletin_kind(Bulletins()))

    await save_rows(posting_env, row("round:3", words="first"),
                    row("round:4", words="second", after="round:3"))
    await run_queue(posting_env.bot)

    assert standing(posting_env.pro) == ["No 1: first (by hand)", "No 1: second (by hand)"]
