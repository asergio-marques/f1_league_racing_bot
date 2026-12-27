"""The change queue when Discord fails a job: the queue stops, and the job is tried again (#439).

The owner's rule (2026-10-02): the queue is a list of jobs carried out in order, and any job that
fails stops it until the job is cleared, by the bot's own tries 1, 5, 10, 15, 30 and 60 minutes
after its first failure, by Retry, or by an admin's Discard. `docs/design/architecture.md`, "How a
change is carried out", designs it. A message already gone still completes a removal or an edit.
Retry and Discard themselves are in `test_change_queue_controls.py`; the dummy change types and the
league are `test_change_queue.py`'s.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import discord
import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    NOW,
    _act,
    _api,
    _ask,
    _lines,
    _queue,
    _states,
    _type,
    env,
)
from tests.support.change_queue import (
    http_error,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.review_league import channel as fake_channel

HOUR_LINE = "still fails after an hour. The bot has stopped trying on its own"


def _flaky(name: str, holder: dict, *, kind=None, ran: list | None = None, **step) -> Any:
    """A step that is not a `SAVE`, failing with `holder["fail"]` while it is set and succeeding
    once it is cleared."""
    api = _api()

    async def _run(*args):
        if ran is not None:
            ran.append(name)
        if holder.get("fail") is not None:
            raise holder["fail"]
        return api.StepResult()

    return api.Step(name, kind or api.StepKind.ACT, _run, **step)


def _missing_access() -> Any:
    return _api().StepFailedOnDiscord("Missing Access")


async def _stopped(env) -> dict:
    step = await stopped_job(env.db_path)
    assert step is not None, "the queue is not stopped"
    return step


async def _try_when_due(env) -> None:
    """Move the clock to the stopped job's next try, and run the queue."""
    step = await _stopped(env)
    env.clock.now = datetime.fromisoformat(step["next_try_at"])
    await run_queue(env.bot)


# ---------------------------------------------------------------------------
# The tries
# ---------------------------------------------------------------------------


async def test_a_discord_failure_stops_the_queue_and_holds_a_later_change_through_every_try(env):
    """A job Discord fails stops the queue: it is tried again 1, 5, 10, 15, 30 and 60 minutes
    after its first failure, and a change asked after it waits the whole time."""
    holder = {"fail": _missing_access()}
    ran: list[str] = []
    _queue(env, _type(steps=[_flaky("post", holder)]), _type("later", steps=[_act("b", ran)]))

    await _ask(env)
    await _ask(env, "later")
    await run_queue(env.bot)

    step = await _stopped(env)
    assert step["tries"] == 1
    assert step["failing_since"] == NOW.isoformat()
    assert "Missing Access" in step["last_failure"]
    marks = [datetime.fromisoformat(step["next_try_at"]) - NOW]
    for _ in range(5):
        await _try_when_due(env)
        step = await _stopped(env)
        marks.append(datetime.fromisoformat(step["next_try_at"]) - NOW)

    assert [mark.total_seconds() / 60 for mark in marks] == [1, 5, 10, 15, 30, 60]
    assert step["tries"] == 6
    assert step["failing_since"] == NOW.isoformat()
    assert ran == []
    assert await _states(env) == ["RUNNING", "QUEUED"]


async def test_a_job_still_failing_at_the_sixty_minute_try_is_reported_once_and_tried_no_more(env):
    """The 60-minute try that fails writes one ❌ line naming the job, and the bot tries it no
    more on its own: from then on only Retry, or Discard, moves the queue."""
    holder = {"fail": _missing_access()}
    ran: list[str] = []

    async def _describe(_ctx):
        return "posting the dummy"

    _queue(env, _type(steps=[_flaky("post", holder, ran=ran, describe=_describe)]))

    await _ask(env)
    await run_queue(env.bot)
    for _ in range(5):
        assert [line for line in await _lines(env) if HOUR_LINE in line] == []
        await _try_when_due(env)
    step = await _stopped(env)
    assert datetime.fromisoformat(step["next_try_at"]) == NOW + timedelta(hours=1)
    await _try_when_due(env)

    step = await _stopped(env)
    [line] = [line for line in await _lines(env) if HOUR_LINE in line]
    assert line.startswith(f"❌ Job #{step['id']} (posting the dummy) still fails after an hour.")
    assert "press Retry on its notice, or Discard" in line
    assert step["next_try_at"] is None
    assert len(ran) == 7

    env.clock.advance(days=1)
    await run_queue(env.bot)

    assert len(ran) == 7
    assert len([line for line in await _lines(env) if HOUR_LINE in line]) == 1
    assert await _states(env) == ["RUNNING"]


async def test_a_stopped_job_no_longer_due_at_its_next_try_is_dropped_and_the_rest_go_ahead(env):
    """A stopped job found no longer due at its next try is dropped, and the queue runs on: the
    change's later jobs, then the change asked after it."""
    holder = {"fail": _missing_access()}
    due = {"post": True}
    ran: list[str] = []

    async def _still_due(_ctx):
        return due["post"]

    _queue(
        env,
        _type(steps=[_flaky("post", holder, ran=ran, still_due=_still_due), _act("after", ran)]),
        _type("later", steps=[_act("b", ran)]),
    )

    await _ask(env)
    await _ask(env, "later")
    await run_queue(env.bot)
    assert ran == ["post"]

    due["post"] = False
    await _try_when_due(env)

    steps = await step_rows(env.db_path)
    assert steps[0]["result"] == {"dropped": True}
    assert ran == ["post", "after", "b"]
    assert await _states(env) == ["DONE", "DONE"]


# ---------------------------------------------------------------------------
# What is already gone
# ---------------------------------------------------------------------------


QUEUE_LOGGER = "leaguebot.framework.services.queue.change_queue"


def _assert_gone_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    """A message already gone is expected, not a fault: the host's log carries one info line
    for it, with no traceback, and nothing at warning or above."""
    queue = [r for r in caplog.records if r.name == QUEUE_LOGGER]
    assert [r for r in queue if r.levelno >= logging.WARNING] == []
    assert all(r.exc_info is None for r in queue)
    gone = [r for r in queue if "already gone" in r.getMessage()]
    assert len(gone) == 1
    assert gone[0].levelno == logging.INFO


async def test_a_message_already_gone_completes_a_delete_without_a_line(env, caplog):
    api = _api()
    holder = {"fail": http_error(discord.NotFound, status=404, text="Unknown Message")}
    _queue(env, _type(steps=[_flaky("remove", holder, kind=api.StepKind.DELETE)]))

    await _ask(env)
    caplog.set_level(logging.INFO, logger=QUEUE_LOGGER)
    await run_queue(env.bot)

    [step] = await step_rows(env.db_path)
    assert step["result"] == {"gone": True}
    assert step["tries"] == 0
    assert await _lines(env) == []
    assert await _states(env) == ["DONE"]
    _assert_gone_logged_once(caplog)


async def test_a_message_already_gone_completes_an_edit_with_a_line(env, caplog):
    api = _api()
    gone = "ℹ️ The dummy message was gone, so it was not edited."
    holder = {"fail": http_error(discord.NotFound, status=404, text="Unknown Message")}
    _queue(env, _type(steps=[_flaky("edit", holder, kind=api.StepKind.EDIT, gone_line=gone)]))

    await _ask(env)
    caplog.set_level(logging.INFO, logger=QUEUE_LOGGER)
    await run_queue(env.bot)

    [step] = await step_rows(env.db_path)
    assert step["done_at"] is not None
    assert step["tries"] == 0
    assert any(gone in line for line in await _lines(env))
    assert await _states(env) == ["DONE"]
    _assert_gone_logged_once(caplog)


# ---------------------------------------------------------------------------
# What a post that failed part-way left standing
# ---------------------------------------------------------------------------

#: A channel, and the two messages of a post in it that could not be taken down.
POST_CHANNEL, LEFT, LEFT_TOO = 601, 7001, 7002
DRAWN = "The calendar's picture used the fallback flag"


def _left_standing(error: Exception, *message_ids: int) -> Exception:
    """*error*, noted as the posting handlers note it: *message_ids* still stand in the channel."""
    from leaguebot.framework.models.change import note_left_standing

    note_left_standing(error, POST_CHANNEL, list(message_ids))
    return error


def _drawn_stop() -> Any:
    """A post job's stop keeping what its picture was drawn with."""
    return _api().StepFailedOnDiscord("the calendar could not be posted").carrying((DRAWN,))


@pytest.mark.xfail(strict=True,
                   reason="#1117: the queue does not keep what a failed post left standing")
@pytest.mark.parametrize("earlier_try", [
    pytest.param(False, id="kept by the same failure"),
    pytest.param(True, id="kept by an earlier try"),
])
async def test_messages_a_failed_post_left_standing_are_kept_beside_what_the_job_already_kept(
    env, earlier_try,
):
    """A post job fails with two of its messages still standing (7001 and 7002 in channel 601),
    noted on the error Discord raised. What its picture was drawn with is kept too, by the same
    stop, which the job raised from Discord's error, or by the try before, which posted nothing.
    The stopped job keeps the picture's lines, both messages and their channel."""
    api = _api()
    tries: list[int] = []

    async def _post(_ctx):
        tries.append(1)
        if earlier_try and len(tries) == 1:
            raise _drawn_stop()
        error = _left_standing(http_error(), LEFT, LEFT_TOO)
        if earlier_try:
            raise error
        raise _drawn_stop() from error

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    await run_queue(env.bot)
    if earlier_try:
        await _try_when_due(env)

    job = await _stopped(env)
    assert job["result"] == {
        "drawn_lines": [DRAWN], "new": [LEFT, LEFT_TOO], "channel_id": POST_CHANNEL,
    }


@pytest.mark.xfail(strict=True,
                   reason="#1117: the queue does not keep what a failed post left standing")
async def test_a_try_that_removed_the_earlier_messages_and_failed_again_keeps_none_of_them(env):
    """A post job's first try leaves 7001 standing, and keeps its picture's lines. Its next try
    takes 7001 down, as every posting job begins by doing, and Discord then refuses the post, with
    nothing left standing. The job no longer keeps 7001, so nothing names a message already gone,
    and it keeps the picture's lines still."""
    from leaguebot.framework.services.posting.standing_posts import remove_kept

    api = _api()
    channel = fake_channel(POST_CHANNEL, [])
    channel.seed(LEFT, "a message the first try sent")
    guild = MagicMock(spec=discord.Guild)
    guild.get_channel = MagicMock(side_effect={POST_CHANNEL: channel}.get)
    env.bot.get_guild = MagicMock(return_value=guild)

    async def _post(ctx):
        if ctx.kept is None:
            raise _drawn_stop() from _left_standing(http_error(), LEFT)
        await remove_kept(ctx.bot, ctx.kept)
        raise http_error()

    _queue(env, _type(steps=[api.Step("post", api.StepKind.ACT, _post)]))

    await _ask(env)
    await run_queue(env.bot)
    assert (await _stopped(env))["result"]["new"] == [LEFT]
    await _try_when_due(env)

    job = await _stopped(env)
    assert job["tries"] == 2
    assert channel.messages == {}
    assert not job["result"].get("new")
    assert job["result"]["drawn_lines"] == [DRAWN]


@pytest.mark.xfail(strict=True,
                   reason="#1117: an edit whose message is gone completes, its extra message lost")
async def test_an_edit_whose_message_is_gone_still_stops_where_an_extra_message_is_left_standing(
    env,
):
    """An edit posts an extra message (7001), finds the message it edits gone, and cannot take the
    extra down. A message gone completes an edit, but here the queue stops at the job, which keeps
    7001 and its channel; the line saying the message was gone is not written."""
    api = _api()
    gone = "ℹ️ The dummy message was gone, so it was not edited."
    error = _left_standing(
        http_error(discord.NotFound, status=404, text="Unknown Message"), LEFT
    )
    _queue(env, _type(steps=[
        _flaky("edit", {"fail": error}, kind=api.StepKind.EDIT, gone_line=gone),
    ]))

    await _ask(env)
    await run_queue(env.bot)

    job = await _stopped(env)
    assert job["result"] == {"new": [LEFT], "channel_id": POST_CHANNEL}
    assert not any(gone in line for line in await _lines(env))
