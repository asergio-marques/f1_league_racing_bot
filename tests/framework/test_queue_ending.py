"""What the queue knows of a round, a division or a season by its name (#1206): whether a post of it
is still to go up, and that it is being ended, so that nothing may change it.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations. The names mean nothing to the queue: a module gives each job the name of what it is
about, and ends that name itself.
"""
from __future__ import annotations

from typing import Any

import pytest

from leaguebot.framework.db.database import get_connection
from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    _queue,
    _scratch,
    env,
)
from tests.support.change_queue import (
    acknowledgement,
    discard_job,
    member_interaction,
    restart_queue,
    run_queue,
    step_rows,
    updated_reply,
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

_NO_WAITING = "#1206: nothing says yet whether a post is still to go up for a round or a season"
_NO_ENDING = "#1206: nothing can be marked yet as being ended"

PRO = "division:1"
ROUND = "round:3"
SEASON = "season:1"
ENDING = "⛔ The season is being ended: nothing of it can be changed."


async def _waiting(env, name: str) -> list[Any]:
    from leaguebot.framework.services.queue.queue_records import still_waiting

    async with get_connection(env.db_path) as db:
        return list(await still_waiting(db, name))


async def _mark(env, name: str) -> None:
    from leaguebot.framework.services.queue.queue_records import mark_ending

    async with get_connection(env.db_path) as db:
        await mark_ending(db, name, ENDING)
        await db.commit()


# ---------------------------------------------------------------------------
# Is anything still waiting to go up for this?
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_NO_WAITING)
async def test_each_post_of_a_round_not_up_yet_is_given_with_its_job_and_its_notice(env):
    """The results of round 3 are stuck in Pro's queue, its standings wait behind them, and round
    4's results behind those. Asked about round 3, the queue gives the first two, each with its job
    number, and the stuck one with a link to its notice."""
    world = World(fails={"results": missing_access()})
    _queue(env, post_kind(world))
    for name, about in [("results", ROUND), ("standings", ROUND), ("later results", "round:4")]:
        await ask_job(env, "post", name, queue=PRO, by_bot=True, about=about)
    await run_queue(env.bot)

    waiting = await _waiting(env, ROUND)

    jobs = [row["id"] for row in await step_rows(env.db_path)]
    assert [(each.called, each.job_id) for each in waiting] == [
        ("results", jobs[0]), ("standings", jobs[1])]
    [notice] = [message for message in env.bot.log_channel.posted if message.view is not None]
    assert waiting[0].notice_link.endswith(f"/{notice.id}")


@pytest.mark.xfail(strict=True, reason=_NO_WAITING)
@pytest.mark.parametrize("kind, fails, discarded", [
    pytest.param("post", False, False, id="a post that is up"),
    pytest.param("post", True, True, id="a post that was discarded"),
    pytest.param("edit", True, False, id="a failed edit"),
    pytest.param("work", True, False, id="a role Discord refuses"),
    pytest.param("save", True, False, id="a save of the bot's own that failed"),
])
async def test_nothing_else_of_a_round_counts_as_still_waiting_to_go_up(
    env, kind, fails, discarded,
):
    """A post of round 3 is up, or was discarded; or an edit, a role or a save of the bot's own for
    it has failed and is to be tried again. Asked about round 3, the queue gives nothing."""
    world = World(fails={"job": missing_access()} if fails else {})
    _queue(env, post_kind(world), post_kind(world, "edit", holds_up=False), work_kind(world),
           save_kind(world))
    await ask_job(env, kind, "job", queue=PRO, by_bot=True, about=ROUND)
    await run_queue(env.bot)
    if discarded:
        await discard_job(env.bot, lane=PRO)
    assert await unfinished(env) == (["job"] if fails and not discarded else [])

    assert await _waiting(env, ROUND) == []


# ---------------------------------------------------------------------------
# Nothing changes what is being ended
# ---------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason=_NO_ENDING)
@pytest.mark.parametrize("asked_first", [
    pytest.param(False, id="asked once it is ending"),
    pytest.param(True, id="asked before, and not run yet"),
])
async def test_a_member_s_save_about_what_is_ending_is_refused_with_its_words(env, asked_first):
    """A season is marked as being ended. A member's save about it is refused with the words of the
    mark, whether asked after the mark or still waiting then. A save about another season goes
    through, and so does one about this season of a kind that still works while it ends."""
    world = World()
    _queue(env, save_kind(world), save_kind(world, "setting", works_while_ending=True))
    interaction = member_interaction(env.bot)

    async def _ask() -> None:
        await ask_job(env, "save", "amendment", about=SEASON, interaction=interaction)

    if asked_first:
        await _ask()
    await _mark(env, SEASON)
    if not asked_first:
        await _ask()
    await ask_job(env, "save", "other season", about="season:2")
    await ask_job(env, "setting", "channel", about=SEASON)
    await run_queue(env.bot)

    assert await _scratch(env) == ["other season", "channel"]
    assert await unfinished(env) == []
    told = updated_reply(interaction) if asked_first else acknowledgement(interaction)
    assert ENDING.removeprefix("⛔ ") in told


@pytest.mark.xfail(strict=True, reason=_NO_ENDING)
async def test_a_save_of_the_bot_s_own_about_what_is_ending_is_dropped(env):
    """The bot asks for a save about a season, which is then marked as being ended. The save is
    dropped: nothing is saved, and the log channel has no notice of it."""
    world = World()
    _queue(env, save_kind(world))
    await ask_job(env, "save", "lineup", by_bot=True, about=SEASON)

    await _mark(env, SEASON)
    await run_queue(env.bot)

    assert await _scratch(env) == []
    assert await unfinished(env) == []
    assert [message for message in env.bot.log_channel.posted if message.view is not None] == []


@pytest.mark.xfail(strict=True, reason=_NO_ENDING)
async def test_the_mark_of_what_is_ending_survives_a_restart_and_is_lifted(env):
    """A season is marked as being ended and the bot restarts: a save about it is still refused.
    Once the mark is lifted, such a save goes through."""
    from leaguebot.framework.services.queue.queue_records import clear_ending

    world = World()
    _queue(env, save_kind(world))
    await _mark(env, SEASON)
    await restart_queue(env.bot)
    await ask_job(env, "save", "too early", about=SEASON)
    await run_queue(env.bot)
    assert await _scratch(env) == []

    async with get_connection(env.db_path) as db:
        await clear_ending(db, SEASON)
        await db.commit()
    await ask_job(env, "save", "in time", about=SEASON)
    await run_queue(env.bot)

    assert await _scratch(env) == ["in time"]
