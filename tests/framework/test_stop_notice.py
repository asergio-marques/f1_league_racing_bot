"""The notice of a job that is stuck (#1206): one for each problem, saying what is wrong, what fixes
it, what waits and what the bot does next, and mentioning the league admins once.

The jobs are the made-up ones of `tests/support/queue_jobs.py`, on a database built by the
migrations. When each kind of failure is told and mentioned is `test_tries.py`'s, and the notices of
today's kinds of change are in `test_change_queue_controls.py` and `test_change_queue_lanes.py`.
"""
from __future__ import annotations

import json
from typing import Any

import discord
import pytest

from tests.framework.test_change_queue import (  # noqa: F401 — `env` is the fixture
    NAMED,
    _lines,
    _queue,
    _try_at,
    env,
)
from tests.framework.test_change_queue_controls import _buttons
from tests.framework.test_change_queue_lanes import _notices, _pings_the_admins, _sends
from tests.support.change_queue import (
    change_rows,
    http_error,
    restart_queue,
    run_queue,
    step_rows,
)
from tests.support.queue_jobs import (
    NEEDS,
    WHAT,
    World,
    ask_job,
    missing_access,
    post_channel,
    post_kind,
    save_kind,
    unfinished,
    until,
    work_kind,
)

PRO = "division:1"
AM = "division:2"
CALENDAR = 601
CHECK_IN = 602
BOTH = {"queue:retry", "queue:discard"}
RETRY_ALONE = {"queue:retry"}


def _discord_down() -> discord.HTTPException:
    """A temporary fault: Discord answering that it is down."""
    return http_error(discord.DiscordServerError, status=503, text="Unavailable")


def _standing(env) -> list[Any]:
    """The notices that stand in the log channel with their buttons, oldest first."""
    return [message for message in env.bot.log_channel.posted if _buttons(message)]


async def _number(env, name: str) -> str:
    """The number of the job *name*, as the log channel writes it."""
    [asked] = [row["id"] for row in await change_rows(env.db_path)
               if json.loads(row["payload"])["name"] == name]
    [job] = await step_rows(env.db_path, asked)
    return f"#{job['id']}"


def _rewritten(message: Any) -> int:
    """How many times the text of *message* was edited."""
    return sum("content" in call.kwargs for call in message.edit.await_args_list)


# ---------------------------------------------------------------------------
# One notice for each problem
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("by_bot, request_named, asker", [
    pytest.param(True, "the start of the season", "the bot", id="posts the bot asked for"),
    pytest.param(False, WHAT, NAMED, id="posts that follow a member's save"),
])
async def test_a_stuck_post_s_notice_says_what_is_wrong_what_fixes_it_what_waits_and_what_is_next(
    env, by_bot, request_named, asker,
):
    """The bot may not send messages in Pro's calendar channel, and a sheet and a lineup wait behind
    the calendar; the bot asked for the three, or they follow a member's save. Pro's queue has one
    notice: it names the calendar by its job's number, the request and who asked, the channel and
    the permission, the two that wait, and that the bot goes on trying every five minutes; it has
    both buttons [COR-QUE-072]."""
    world = World(fails={"calendar": missing_access()})
    post_channel(env, CALENDAR, view_channel=True)
    _queue(env, save_kind(world), post_kind(world))
    names = ("calendar", "sheet", "lineup")
    if by_bot:
        for name in names:
            await ask_job(env, "post", name, queue=PRO, by_bot=True, what=request_named,
                          channel=CALENDAR)
    else:
        await ask_job(env, "save", "move", queue=PRO, posts=names, channel=CALENDAR)

    await run_queue(env.bot)

    [notice] = _standing(env)
    for said in (await _number(env, "calendar"), f"calendar for {request_named} ({asker})",
                 f"<#{CALENDAR}>", "Send Messages", "sheet", "lineup", "every five minutes",
                 "Retry", "Discard"):
        assert said in notice.content
    assert _buttons(notice) == BOTH


async def test_the_failed_edits_of_a_channel_share_one_notice_and_every_other_job_has_its_own(env):
    """Two edits fail in the check-in channel, one of them in another division's queue, and one in
    the calendar's; two roles are refused. There is one notice for the first two edits, naming each
    with its job's number, one for the third, and one for each role. Those of the edits have Retry
    alone."""
    world = World(fails={name: missing_access() for name in (
        "check-in of round 3", "check-in of round 4", "calendar", "team role", "driver role")})
    _queue(env, post_kind(world, "edit", holds_up=False), work_kind(world))
    for name, queue, channel in [("check-in of round 3", PRO, CHECK_IN),
                                 ("calendar", PRO, CALENDAR),
                                 ("check-in of round 4", AM, CHECK_IN)]:
        await ask_job(env, "edit", name, queue=queue, by_bot=True, channel=channel)
    for name in ("team role", "driver role"):
        await ask_job(env, "work", name, queue=PRO, by_bot=True)

    await run_queue(env.bot)

    def _naming(name: str) -> Any:
        [notice] = [message for message in _standing(env) if name in message.content]
        return notice

    assert len(_standing(env)) == 4
    shared = _naming("check-in of round 3")
    assert shared is _naming("check-in of round 4")
    for name in ("check-in of round 3", "check-in of round 4"):
        assert await _number(env, name) in shared.content
    assert _buttons(shared) == RETRY_ALONE
    assert _buttons(_naming("calendar")) == RETRY_ALONE
    assert _buttons(_naming("team role")) == _buttons(_naming("driver role")) == BOTH


# ---------------------------------------------------------------------------
# What is said after it, and when
# ---------------------------------------------------------------------------


async def test_later_tries_add_no_message_and_change_no_notice(env, caplog):
    """The calendar fails for the same reason at every try of an hour and more. The log channel has
    the one notice, never edited, and the host's log the full detail of the first failure alone."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)

    for minutes in (0, 1, *range(6, 72, 5)):
        await _try_at(env, minutes)

    assert len(world.tried) == 16
    assert len(_sends(env)) == 1
    assert _rewritten(_standing(env)[0]) == 0
    assert len([record for record in caplog.records if record.exc_info]) == 1


@pytest.mark.parametrize("changes", ["reason", "waiting list"])
async def test_the_notice_is_edited_where_the_reason_or_what_waits_changes(env, changes):
    """The calendar is stuck on a missing permission. Then it fails because its channel is no longer
    set, or a sheet is asked for behind it. The same notice says so now, nothing more is sent, and
    the admins are not mentioned again."""
    from leaguebot.framework.models.fault import LeagueToFix

    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await run_queue(env.bot)
    [notice] = _standing(env)

    if changes == "reason":
        said = "no calendar channel is set"
        world.fails["calendar"] = LeagueToFix(said, fix="set one")
    else:
        said = "sheet"
        await ask_job(env, "post", "sheet", queue=PRO, by_bot=True)
    assert said not in notice.content
    await _try_at(env, 1)

    assert _standing(env) == [notice]
    assert said in notice.content
    assert _buttons(notice) == BOTH
    assert len(_sends(env)) == 1


async def test_a_post_asked_for_behind_one_no_longer_tried_is_named_on_its_notice(env):
    """A calendar post hits a bug in the bot and has had its one further try. The bot then asks for a
    sheet in the same queue, whose own workers are running. The standing notice is edited to name
    the sheet as waiting, with no new message and no new mention."""
    world = World(fails={"calendar": RuntimeError("boom")})
    _queue(env, post_kind(world))
    await restart_queue(env.bot)
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await until(lambda: bool(_standing(env)))
    await _try_at(env, 1)
    assert world.tried == ["calendar"] * 2
    [notice] = _standing(env)
    assert "sheet" not in notice.content

    await ask_job(env, "post", "sheet", queue=PRO, by_bot=True)
    await until(lambda: "sheet" in notice.content)

    assert _standing(env) == [notice]
    assert [_pings_the_admins(call) for call in _sends(env)] == [True]
    assert world.tried == ["calendar"] * 2


async def test_a_notice_that_lands_after_its_save_went_through_offers_no_buttons(env):
    """A save of the bot's own is stuck and the log channel does not take its notice. At the next
    try the notice is still being sent when the save goes through. The notice that then lands
    offers no button."""
    import asyncio

    world = World(fails={"lineup": missing_access()})
    _queue(env, save_kind(world))
    env.bot.log_channel.fails = missing_access()
    await ask_job(env, "save", "lineup", by_bot=True)
    await run_queue(env.bot)

    env.bot.log_channel.fails = None
    world.fails.clear()
    saving = world.hold("lineup")
    sending, sent = asyncio.Event(), asyncio.Event()
    send = env.bot.log_channel.send.side_effect

    async def _slow(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("view") is not None:
            sending.set()
            await sent.wait()
        return await send(*args, **kwargs)

    env.bot.log_channel.send.side_effect = _slow
    env.clock.advance(minutes=1)
    # The save is tried by the save worker, and its missing notice posted by its queue's.
    saves = asyncio.create_task(env.bot.change_queue.run_until_idle(lane="saves"))
    await asyncio.wait_for(saving.entered.wait(), 5)
    queue = asyncio.create_task(env.bot.change_queue.run_until_idle(lane="league"))
    await asyncio.wait_for(sending.wait(), 5)
    saving.release.set()
    await until(lambda: "lineup" in world.done)
    sent.set()
    await asyncio.wait_for(asyncio.gather(saves, queue), 5)

    assert await unfinished(env) == []
    assert _standing(env) == []


async def test_a_short_network_fault_says_nothing(env):
    """Discord is down as the calendar is posted, and back a minute later. The calendar goes up, and
    the log channel never hears of it, nor that it is over [COR-QUE-077]."""
    world = World(fails={"calendar": _discord_down()})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await run_queue(env.bot)

    world.fails.clear()
    await _try_at(env, 1)

    assert world.done == ["calendar"]
    assert await _lines(env) == []


@pytest.mark.parametrize("quiet_until, error", [
    pytest.param(56, None, id="an hour on"),
    pytest.param(6, missing_access(), id="once it is the league's to fix"),
])
async def test_a_temporary_fault_is_mentioned_later_on_a_new_notice_and_the_old_one_goes(
    env, quiet_until, error,
):
    """Discord is down. The notice comes with the second failure and mentions nobody. An hour after
    the first failure, or as soon as the fault turns out to be the league's to fix, a new notice
    mentions the admins and the old one is deleted. No third one comes."""
    world = World(fails={"calendar": _discord_down()})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    for minutes in (0, 1, *range(6, quiet_until + 1, 5)):
        await _try_at(env, minutes)
    [first] = _standing(env)
    assert not any(_pings_the_admins(call) for call in _sends(env))

    if error is not None:
        world.fails["calendar"] = error
    for minutes in range(quiet_until + 5, quiet_until + 21, 5):
        await _try_at(env, minutes)

    [second] = _standing(env)
    assert second is not first
    assert first not in env.bot.log_channel.posted
    assert [_pings_the_admins(call) for call in _notices(env)] == [False, True]
    assert len(_sends(env)) == 2


async def test_a_restart_repeats_no_notice_and_no_mention_and_keeps_the_mention_still_due(env):
    """Discord is down, and the bot restarts half an hour into it: the notice that stands is kept as
    it is. The admins are still mentioned an hour after the first failure, on a new notice. Another
    restart after that sends nothing."""
    world = World(fails={"calendar": _discord_down()})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    for minutes in (0, 1, 6):
        await _try_at(env, minutes)
    before = _standing(env)

    env.clock.advance(minutes=24)
    await restart_queue(env.bot)
    await run_queue(env.bot)
    assert world.tried == ["calendar"] * 4
    assert _standing(env) == before
    assert len(_sends(env)) == 1

    await _try_at(env, 61)
    assert [_pings_the_admins(call) for call in _sends(env)] == [False, True]
    standing = _standing(env)
    await restart_queue(env.bot)
    await run_queue(env.bot)
    assert _standing(env) == standing
    assert len(_sends(env)) == 2


async def test_nothing_is_sent_while_discord_says_the_permission_is_still_missing(env):
    """The bot may not send messages in the calendar's channel. Discord is not asked again while the
    bot can see that it still may not; once the permission is given, the next try posts it."""
    world = World(fails={"calendar": missing_access()})
    channel = post_channel(env, CALENDAR, view_channel=True)
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True, channel=CALENDAR)
    for minutes in (0, 1, 6, 11):
        await _try_at(env, minutes)
    assert world.tried == ["calendar"]
    assert await unfinished(env) == ["calendar"]

    channel.permissions_for.return_value = discord.Permissions(**dict.fromkeys(NEEDS, True))
    world.fails.clear()
    await _try_at(env, 16)
    assert world.done == ["calendar"]


# ---------------------------------------------------------------------------
# When it is over
# ---------------------------------------------------------------------------


async def test_a_shared_notice_is_over_once_its_last_edit_is_done(env):
    """Two edits of the check-in channel are stuck on one notice. One goes through: the notice
    stays, naming the other alone. The other goes through: one line says it is over, and the button
    comes off."""
    world = World(fails={name: missing_access() for name in ("round 3", "round 4")})
    _queue(env, post_kind(world, "edit", holds_up=False))
    for name in ("round 3", "round 4"):
        await ask_job(env, "edit", name, queue=PRO, by_bot=True, channel=CHECK_IN)
    await run_queue(env.bot)
    [notice] = _standing(env)

    del world.fails["round 3"]
    await _try_at(env, 1)
    assert _standing(env) == [notice]
    assert "round 3" not in notice.content and "round 4" in notice.content
    assert len(_sends(env)) == 1

    world.fails.clear()
    await _try_at(env, 6)
    assert _buttons(notice) == set()
    [_, over] = await _lines(env)
    assert over.startswith("✅")


async def test_the_post_that_gets_stuck_next_has_a_notice_and_a_mention_of_its_own(env):
    """The calendar is stuck and then goes up, and the sheet behind it fails in its turn. One line
    says that the calendar is over, and the sheet, another problem, has a new notice, which mentions
    the admins."""
    world = World(fails={name: missing_access() for name in ("calendar", "sheet")})
    _queue(env, post_kind(world))
    for name in ("calendar", "sheet"):
        await ask_job(env, "post", name, queue=PRO, by_bot=True)
    await run_queue(env.bot)
    [first] = _standing(env)

    del world.fails["calendar"]
    await _try_at(env, 1)

    [second] = _standing(env)
    assert _buttons(first) == set()
    assert "sheet" in second.content and "calendar" not in second.content
    assert len([line for line in await _lines(env) if line.startswith("✅")]) == 1
    assert [_pings_the_admins(call) for call in _notices(env)] == [True, True]


# ---------------------------------------------------------------------------
# What it promises
# ---------------------------------------------------------------------------


async def test_the_notice_of_a_job_that_cannot_be_discarded_says_so_and_offers_retry_alone(env):
    """A review's message is stuck, and the round could not go on without it. Its notice says that it
    can't be discarded and why, and its words offer Retry alone, though it keeps both buttons
    [COR-QUE-087]."""
    world = World(fails={"review message": missing_access()})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "review message", queue=PRO, by_bot=True,
                  undiscardable="the round could never be approved")

    await run_queue(env.bot)

    [notice] = _standing(env)
    assert "can't be discarded" in notice.content
    assert "the round could never be approved" in notice.content
    assert "press Retry" in notice.content
    assert "press Discard" not in notice.content
    assert _buttons(notice) == BOTH


async def test_the_notice_of_a_bug_promises_only_the_tries_the_bot_will_make(env):
    """A post hits a bug in the bot. Its notice says the bot tries once more and then waits for Retry
    or the next restart. Where the log channel takes the notice only after that second try, it
    promises no try at all [COR-QUE-088]."""
    world = World(fails={"calendar": RuntimeError("boom"), "sheet": RuntimeError("boom")})
    _queue(env, post_kind(world))
    await ask_job(env, "post", "calendar", queue=PRO, by_bot=True)
    await run_queue(env.bot)
    [told_at_once] = _standing(env)
    assert "once more" in told_at_once.content

    env.bot.log_channel.fails = missing_access()
    await ask_job(env, "post", "sheet", queue=AM, by_bot=True)
    await run_queue(env.bot)
    await _try_at(env, 1)
    env.bot.log_channel.fails = None
    for minutes in (6, 11):
        await _try_at(env, minutes)

    [told_late] = [message for message in _standing(env) if "sheet" in message.content]
    assert "once more" not in told_late.content
    for notice in (told_at_once, told_late):
        assert "Retry" in notice.content and "restart" in notice.content
        assert "every five minutes" not in notice.content
    assert world.tried.count("sheet") == 2


async def test_a_notice_too_long_for_one_message_counts_the_rest_and_can_still_be_edited(env):
    """Ten edits with long names fail in the check-in channel, and one then goes through. Their one
    notice stays within a message, so that it is brought up to date by an edit: it names as many
    as fit and counts the rest, and no longer names the one that went through."""
    names = [f"check-in of round {number} of the Pro division, restyled for the new template"
             for number in range(10, 20)]
    world = World(fails={name: missing_access() for name in names})
    _queue(env, post_kind(world, "edit", holds_up=False))
    for name in names:
        await ask_job(env, "edit", name, queue=PRO, by_bot=True, channel=CHECK_IN)
    await run_queue(env.bot)

    del world.fails[names[0]]
    await _try_at(env, 1)

    [notice] = _standing(env)
    assert world.done == [names[0]]
    assert len(notice.content) <= 2000
    assert names[0] not in notice.content
    assert names[1] in notice.content
    assert " more" in notice.content


async def test_a_shared_notice_the_log_channel_refused_waits_for_its_next_time(env):
    """Two edits of one channel fail two minutes apart while the log channel takes no notice. The
    one notice is posted again at the times of the edit that stands first, and the queue sleeps
    until then, whatever the later edit's own times are."""
    world = World(fails={name: missing_access() for name in ("round 3", "round 4")})
    _queue(env, post_kind(world, "edit", holds_up=False))
    env.bot.log_channel.fails = missing_access()
    await ask_job(env, "edit", "round 3", queue=PRO, by_bot=True, channel=CHECK_IN)
    await run_queue(env.bot)
    await _try_at(env, 1)
    env.clock.advance(minutes=1)
    await ask_job(env, "edit", "round 4", queue=PRO, by_bot=True, channel=CHECK_IN)
    await run_queue(env.bot)
    await _try_at(env, 3)
    env.clock.advance(minutes=1)

    wait = await env.bot.change_queue._seconds_to_next_try()

    assert wait == 120


@pytest.mark.parametrize(("kind", "ending"), [
    ("edit", ""), ("work", ""), ("post", " Its queue runs on."),
])
async def test_the_line_that_ends_a_stop_names_a_queue_only_where_the_job_held_one(
    env, kind, ending,
):
    """In Pro's queue an edit, a role or a calendar post is stuck, and goes through at its next
    try. The edit and the role held nothing, so no queue is named; the post held its queue."""
    world = World(fails={"calendar": missing_access()})
    _queue(env, post_kind(world), post_kind(world, "edit", holds_up=False), work_kind(world))
    await ask_job(env, kind, "calendar", queue=PRO, by_bot=True)
    await run_queue(env.bot)
    number = await _number(env, "calendar")

    del world.fails["calendar"]
    await _try_at(env, 1)

    [line] = [line for line in await _lines(env) if line.startswith("✅")]
    assert line.split("\n")[0] == f"✅ Job {number} (calendar) went through.{ending}"
