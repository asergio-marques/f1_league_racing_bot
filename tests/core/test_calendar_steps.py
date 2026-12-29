"""A calendar's post and the deletion of the calendar it replaces, as two jobs (#439, slice 6).

Wherever the bot posts a division's calendar on the change queue (a round's amendment, a round's,
a division's or a season's cancellation, a season's approval, `/division calendar-sync`), the
`post_calendar` job posts the new calendar and saves its id in the save that marks it done, and
plans after itself a `delete_replaced` job for the calendar it replaces, read from the division as
the post runs. A refused post leaves the old calendar standing and plans no deletion; a refused
deletion stops the queue, and once a league admin discards it the reply names the old calendar,
with its link, for deletion by hand.

The league is `ongoing_league`'s (season 3 being raced, Pro's calendar standing as message 6001 in
its calendar channel, 601), or `season_league`'s for an approval (no calendar posted yet). Each test
asks for the change through the real cog, runs the queue and reads the channel, the jobs and the
database.
"""
from __future__ import annotations

import json
import re
from datetime import timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import aiohttp
import discord
import pytest

from tests.support.calendar_drawing import CalendarDrawingStub, draw_calendars_with
from tests.support.drawn_notices import GROUPED_NOTICE, NOTICE, logged_block, told_section
from tests.support.change_queue import (
    MANAGER_ROLE_ID,
    change_rows,
    discard_job,
    http_error,
    refuse_the_job,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    typed_message,
)
from tests.support.review_league import channel
from tests.support.season_league import (
    ADMIN_ID,
    CALENDAR_MESSAGE,
    DIVISIONS,
    PRO,
    ROUND_CANCEL_KIND,
    SEASON_CANCEL_KIND,
    SUBMISSION_CHANNEL,
    accept_session,
    amend_round,
    cancel_division,
    cancel_round,
    cancel_season,
    ongoing_league,
    open_submission,
    press_approve,
    reply,
    round_id,
    season_league,
)

PRO_CALENDAR = DIVISIONS[PRO][3].calendar
#: The channel Pro's calendar moves to: one the league's server holds and no division uses.
MOVED_CALENDAR = 608
#: The link Discord gives Pro's old calendar, which a discarded deletion names.
OLD_LINK = f"https://discord.test/{PRO_CALENDAR}/{CALENDAR_MESSAGE}"
#: The second message of that calendar, where it was too long for one.
SECOND_CALENDAR_MESSAGE = 6011



async def _change(league: Any, kind: str) -> dict[str, Any]:
    rows = [row for row in await change_rows(league.db_path) if row["kind"] == kind]
    assert len(rows) == 1, rows
    return rows[0]


async def _jobs(league: Any, kind: str = ROUND_CANCEL_KIND) -> list[dict[str, Any]]:
    """The change's jobs, in order, each with its payload read back."""
    jobs = await step_rows(league.db_path, (await _change(league, kind))["id"])
    for job in jobs:
        job["payload"] = json.loads(job["payload"] or "{}")
    return jobs


async def _run_through(league: Any, name: str, kind: str = ROUND_CANCEL_KIND) -> None:
    """Run the queue a job at a time until the change's job called *name* is done."""
    for _ in range(100):
        if any(job["name"] == name and job["done_at"] for job in await _jobs(league, kind)):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the job {name} never finished: {await _jobs(league, kind)}")


async def _cancel(league: Any) -> Any:
    """Cancel Pro's round 3, as admin 77; the queue is not run."""
    interaction = await cancel_round(league, "Pro", 3)
    assert not league.errors, league.errors
    return interaction


def _calendar_events(league: Any) -> list[tuple[str, int]]:
    """What the calendar channel saw, in order: each send and delete, with its message."""
    return [(kind, mid) for kind, cid, mid in league.events if cid == PRO_CALENDAR]


async def _calendar_id(league: Any) -> str | None:
    [row] = await league.rows("SELECT calendar_message_ids FROM divisions WHERE id = ?", PRO)
    return row["calendar_message_ids"]


def _undeletable(league: Any, message_id: int) -> None:
    """Discord refuses to delete *message_id* in Pro's calendar channel."""
    league.channel(PRO_CALENDAR).messages[message_id].delete = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )


async def test_the_new_calendar_is_posted_before_the_old_one_is_deleted_by_a_job_of_its_own(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await _cancel(league)

    await _run_through(league, "post_calendar")
    new = _calendar_events(league)[0][1]
    assert _calendar_events(league) == [("send", new)]
    assert await _calendar_id(league) == json.dumps([new])
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages

    await run_queue(league.bot)

    assert _calendar_events(league) == [("send", new), ("delete", CALENDAR_MESSAGE)]
    names = [job["name"] for job in await _jobs(league)]
    assert names.index("delete_replaced") == names.index("post_calendar") + 1
    [delete] = [job for job in await _jobs(league) if job["name"] == "delete_replaced"]
    assert delete["payload"]["message_id"] == CALENDAR_MESSAGE


async def test_a_calendar_is_deleted_from_the_channel_it_was_posted_in_after_the_channel_moves(
    tmp_path,
):
    """Pro's calendar (6001) was posted in 601, and its calendar channel then moved to 608. When
    round 3 is cancelled the new calendar goes to 608 and the old one is deleted from 601, where
    it stands; the channel recorded beside the calendar's id is now 608."""
    league = await ongoing_league(tmp_path)
    moved = league._recording(channel(MOVED_CALENDAR, league.events))
    moved.guild = league.guild
    league.channels[MOVED_CALENDAR] = moved
    await league.write(
        "UPDATE divisions SET calendar_channel_id = ?, calendar_message_channel_id = ? "
        "WHERE id = ?", MOVED_CALENDAR, PRO_CALENDAR, PRO,
    )
    await _cancel(league)

    await run_queue(league.bot)

    [new] = [mid for kind, cid, mid in league.events if kind == "send" and cid == MOVED_CALENDAR]
    assert ("delete", PRO_CALENDAR, CALENDAR_MESSAGE) in league.events
    assert CALENDAR_MESSAGE not in league.channel(PRO_CALENDAR).messages
    [delete] = [job for job in await _jobs(league) if job["name"] == "delete_replaced"]
    assert delete["payload"]["channel_id"] == PRO_CALENDAR
    [row] = await league.rows(
        "SELECT calendar_message_ids, calendar_message_channel_id FROM divisions WHERE id = ?", PRO)
    assert (row["calendar_message_ids"], int(row["calendar_message_channel_id"])) == (
        json.dumps([new]), MOVED_CALENDAR)


async def test_a_calendar_post_refused_leaves_the_old_calendar_and_plans_no_delete(tmp_path):
    league = await ongoing_league(tmp_path)
    league.channel(PRO_CALENDAR).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )
    await _cancel(league)

    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_calendar"
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])

    await discard_job(league.bot)

    assert "delete_replaced" not in [job["name"] for job in await _jobs(league)]
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])


@pytest.mark.parametrize("in_two", [
    pytest.param(False, id="one message"),
    pytest.param(True, id="two messages"),
])
@pytest.mark.parametrize("occasion", [
    pytest.param("round cancel", id="round cancel"),
    pytest.param("season approval", id="season approval"),
])
async def test_an_old_calendar_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named(
    tmp_path, monkeypatch, occasion, in_two,
):
    """The new calendar is posted; Discord refuses to delete the old one, which stands in one
    message or in two: the queue stops at the deletion, and once a league admin discards it the
    reply names the old calendar with the link of each of its messages, for deletion by hand. Both
    calendars stand."""
    old = [CALENDAR_MESSAGE, SECOND_CALENDAR_MESSAGE] if in_two else [CALENDAR_MESSAGE]
    if occasion == "round cancel":
        league = await ongoing_league(tmp_path)
        said = "the earlier calendar could not be deleted"
        whole = f"{said} ({OLD_LINK}); delete it by hand"
    else:
        league = await season_league(tmp_path, monkeypatch=monkeypatch)
        await league.write("UPDATE divisions SET calendar_message_ids = ? WHERE id = ?",
                           json.dumps([CALENDAR_MESSAGE]), PRO)
        league.channel(PRO_CALENDAR).seed(CALENDAR_MESSAGE, "Pro's calendar")
        said = "**Pro** — its earlier calendar could not be deleted"
        whole = f"{said} ({OLD_LINK}): delete it by hand."
    if in_two:
        league.channel(PRO_CALENDAR).seed(SECOND_CALENDAR_MESSAGE, "the rest of Pro's calendar")
        await league.write("UPDATE divisions SET calendar_message_ids = ? WHERE id = ?",
                           json.dumps(old), PRO)
    for message_id in old:
        _undeletable(league, message_id)
    if occasion == "round cancel":
        asked = await _cancel(league)
    else:
        asked = await press_approve(league)
        assert not league.errors, league.errors

    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "delete_replaced"

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    if in_two:
        [named] = [line for line in reply(asked).splitlines() if said in line]
        assert "by hand" in named
        assert all(f"https://discord.test/{PRO_CALENDAR}/{each}" in named for each in old), named
    else:
        assert whole in reply(asked)
    assert set(old) <= set(league.channel(PRO_CALENDAR).messages)
    assert len(league.texts(PRO_CALENDAR)) == 1


async def test_a_stop_between_the_calendar_post_and_its_delete_deletes_the_old_one_on_restart(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await _cancel(league)
    await _run_through(league, "post_calendar")
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages

    await league.restart()
    await run_queue(league.bot)

    assert CALENDAR_MESSAGE not in league.channel(PRO_CALENDAR).messages
    assert len(league.texts(PRO_CALENDAR)) == 1
    [new] = list(league.channel(PRO_CALENDAR).messages)
    assert await _calendar_id(league) == json.dumps([new])
    assert [job["name"] for job in await _jobs(league) if job["done_at"]].count(
        "delete_replaced") == 1


async def test_a_calendar_whose_id_could_not_be_saved_removes_the_copy_before_it_posts_again(
    tmp_path,
):
    """The new calendar is sent, and saving its id fails: the queue stops at the post, keeping
    the copy it sent; Retry deletes that copy first, posts once more and saves the new id."""
    league = await ongoing_league(tmp_path)
    await league.write(
        "CREATE TRIGGER refuse_calendar_id BEFORE UPDATE OF calendar_message_ids ON divisions "
        "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
    )
    await _cancel(league)

    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "post_calendar"
    copy = _calendar_events(league)[0][1]
    assert _calendar_events(league) == [("send", copy)]
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages

    await league.write("DROP TRIGGER refuse_calendar_id")
    await retry_job(league.bot)

    events = _calendar_events(league)
    assert events[:2] == [("send", copy), ("delete", copy)]
    [new] = [mid for kind, mid in events[2:] if kind == "send"]
    assert events[2:] == [("send", new), ("delete", CALENDAR_MESSAGE)]
    assert list(league.channel(PRO_CALENDAR).messages) == [new]
    assert await _calendar_id(league) == json.dumps([new])


async def test_the_calendar_replaced_is_read_when_the_job_runs(tmp_path):
    """The division's calendar was posted again (6005) while the cancellation waited: its post
    deletes 6005, the calendar standing as it ran, and not the 6001 it held when asked."""
    league = await ongoing_league(tmp_path)
    await _cancel(league)
    await _run_through(league, "apply")
    await league.write("UPDATE divisions SET calendar_message_ids = '[6005]' WHERE id = ?", PRO)
    league.channel(PRO_CALENDAR).seed(6005, "Pro's calendar, posted again")

    await run_queue(league.bot)

    [delete] = [job for job in await _jobs(league) if job["name"] == "delete_replaced"]
    assert delete["payload"]["message_id"] == 6005
    assert 6005 not in league.channel(PRO_CALENDAR).messages


async def test_a_first_calendar_plans_no_delete(tmp_path, monkeypatch):
    """A season approved with no calendar posted before: its calendar is posted and its id saved,
    and nothing is planned to delete."""
    from leaguebot.core.services.seasons.season_approval_change import KIND

    league = await season_league(tmp_path, monkeypatch=monkeypatch)
    await press_approve(league)
    assert not league.errors, league.errors

    await run_queue(league.bot)

    names = [job["name"] for job in await _jobs(league, KIND)]
    assert "post_calendar" in names
    assert "delete_replaced" not in names
    [new] = list(league.channel(PRO_CALENDAR).messages)
    assert await _calendar_id(league) == json.dumps([new])


async def _calendar_ids(league: Any) -> list[int]:
    """Every message Pro's calendar is recorded as standing in, in order."""
    [row] = await league.rows("SELECT calendar_message_ids FROM divisions WHERE id = ?", PRO)
    return json.loads(row["calendar_message_ids"])


async def test_a_text_calendar_too_long_for_one_message_is_posted_as_several_and_replaced_whole(
    tmp_path,
):
    """Pro's season has 40 rounds, some 2,300 characters of calendar. Round 3 is cancelled: the
    calendar is posted as two messages, every round's line whole and in order, and the division
    keeps both. Round 4 is then cancelled: the new calendar is up, in two messages again, before
    either of the last one is deleted, one job then deletes both, and the new ones alone stand."""
    league = await ongoing_league(tmp_path)
    for number in range(5, 41):
        await league.write(
            "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
            "scheduled_at, status) VALUES (?, ?, ?, 'NORMAL', ?, ?, 'NOT_RUN')",
            5000 + number, PRO, number, "Circuit de Barcelona-Catalunya",
            (league.clock.now + timedelta(days=30 * number)).astimezone(timezone.utc).isoformat(),
        )

    await _cancel(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    calendar = league.channel(PRO_CALENDAR)
    first = list(calendar.messages)
    assert len(first) == 2
    assert await _calendar_ids(league) == first
    texts = [message.content for message in calendar.messages.values()]
    assert all(len(text) <= 2000 for text in texts)
    heading, *lines = "\n".join(texts).split("\n")
    assert "Pro" in heading
    assert len(lines) == 40
    for number, line in enumerate(lines, start=1):
        assert re.fullmatch(rf"(~~)?Round {number}: .+ — <t:\d+:F>(~~ — Cancelled)?", line), line

    league.events.clear()
    await cancel_round(league, "Pro", 4)
    assert not league.errors, league.errors
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    second = list(calendar.messages)
    assert len(second) == 2 and not set(second) & set(first)
    assert await _calendar_ids(league) == second
    assert [kind for kind, _ in _calendar_events(league)] == ["send", "send", "delete", "delete"]
    last = [row for row in await change_rows(league.db_path) if row["kind"] == ROUND_CANCEL_KIND][-1]
    assert [job["name"] for job in await step_rows(league.db_path, last["id"])].count(
        "delete_replaced") == 1


# ── A calendar fallen back to text, recorded by its own job (#283, S12) ──────────────────────

#: What the drawing of every calendar meets in the tests below.
PROBLEM = "the template has no rows"
#: The `post_calendar` job's own line where its calendar fell back to text, after the member and
#: the change it ran for [COR-CAL-018]: the
#: division, the problem, and what puts it right (the owner's decision on #283).
POSTED_AS_TEXT = (
    " | Calendar posted as text\n"
    "  division: {division}\n"
    "  problem: {problem}\n"
    "  to put it right: fix the calendar template, then run `/division calendar-sync` while the "
    "season is still being raced"
)
#: The same line where a season's cancellation posted the calendar: no command posts it again
#: once the season is cancelled, so nothing puts it right (the owner's decision on #283).
POSTED_AS_TEXT_IN_A_CANCELLED_SEASON = (
    " | Calendar posted as text\n"
    "  division: {division}\n"
    "  problem: {problem}\n"
    "  to put it right: nothing does; no command posts the picture again now the season is "
    "cancelled, and the text calendar stands"
)


def _drawing_fails(league: Any, monkeypatch: Any) -> CalendarDrawingStub:
    """The league conveys its calendar as a picture, and every drawing of one, through the drawing
    the builder handed the calendar job, comes back with `PROBLEM`, a template problem the league
    puts right; gives the drawing."""
    return draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(problem=PROBLEM))


async def _approved(tmp_path: Any, monkeypatch: Any) -> tuple[Any, Any]:
    """Season 3's placements approved by the admin: Pro's and Am's calendars are posted. Returns
    the league and the press."""
    league = await season_league(tmp_path, monkeypatch=monkeypatch, images=True)
    _drawing_fails(league, monkeypatch)
    return league, await press_approve(league)


async def _round_cancelled(tmp_path: Any, monkeypatch: Any) -> tuple[Any, Any]:
    """Pro's round 3 cancelled with `/round cancel`: Pro's calendar is posted again. Returns the
    league and the command's interaction."""
    league = await ongoing_league(tmp_path, images=True)
    _drawing_fails(league, monkeypatch)
    return league, await _cancel(league)


async def _round_amended(tmp_path: Any, monkeypatch: Any) -> tuple[Any, Any]:
    """Pro's round 3 given the Hungaroring with `/round amend`: Pro's calendar is posted again.
    Returns the league and the press on its confirmation."""
    league = await ongoing_league(tmp_path, images=True)
    _drawing_fails(league, monkeypatch)
    return league, await amend_round(league, "Pro", 3, track="Hungaroring")


async def _season_cancelled(tmp_path: Any, monkeypatch: Any) -> tuple[Any, Any]:
    """Season 3 cancelled with `/season cancel`: Pro's calendar is posted again. Returns the
    league and the command's interaction."""
    league = await ongoing_league(tmp_path, images=True)
    _drawing_fails(league, monkeypatch)
    return league, await cancel_season(league)


async def _round_not_held(tmp_path: Any, monkeypatch: Any) -> tuple[Any, None]:
    """Pro's round 3 awaiting results, its Feature Qualifying entered as cancelled; the admin types
    CANCELLED for its Feature Race, so the round ends not held and Pro's calendar is posted again
    (results' `results.submission.all_cancelled`). Returns the league, and no reply, the ending
    having none."""
    from leaguebot.results.cogs.results_cog import ResultsCog

    league = await ongoing_league(tmp_path, images=True)
    _drawing_fails(league, monkeypatch)
    league.roles_held[ADMIN_ID] = {MANAGER_ROLE_ID}
    round_3 = round_id(PRO, 3)
    await league.write("UPDATE rounds SET status = 'AWAITING_RESULTS' WHERE id = ?", round_3)
    await open_submission(league, round_3)
    sub = league.channel(SUBMISSION_CHANNEL)
    if not isinstance(getattr(sub, "posted", None), list):
        sub.posted = []
    await accept_session(league, round_3, session="FEATURE_QUALIFYING", status="CANCELLED")
    await ResultsCog(league.bot).on_message(typed_message(
        sub, league._member(ADMIN_ID), "CANCELLED", created_at=league.clock.now,
    ))
    return league, None


@pytest.mark.parametrize(("start", "change", "divisions", "posted"), [
    pytest.param(_approved, "the ✅ Approve button of `/season placements-review`",
                 ("Pro", "Am"), POSTED_AS_TEXT, id="the approval"),
    pytest.param(_round_cancelled, "`/round cancel`", ("Pro",), POSTED_AS_TEXT,
                 id="a round's cancellation"),
    pytest.param(_round_amended, "`/round amend` of round 3", ("Pro",), POSTED_AS_TEXT,
                 id="a round's amendment"),
    pytest.param(_round_not_held, "posting round 3's cancelled sessions", ("Pro",),
                 POSTED_AS_TEXT, id="results' round not held"),
    pytest.param(_season_cancelled, "`/season cancel`", ("Pro",),
                 POSTED_AS_TEXT_IN_A_CANCELLED_SEASON,
                 id="a season's cancellation"),
])
async def test_a_calendar_fallen_back_to_text_is_recorded_by_every_change_that_posts_it(
    tmp_path, monkeypatch, start, change, divisions, posted,
):
    """Each change that posts a calendar, where the drawing fails and the text stands in: the log
    channel names the problem once for each calendar, in the `post_calendar` job's own line,
    opening with the member and the change it ran for as every line does, and in no line of the
    change's own [IMG-PST-021]. No line
    names a calendar as not notified, and the member's reply names neither the problem nor a
    calendar posted as text: no "Not notified" for a cancellation, and no "Image notices"
    section, where the fallback was all it would have held. Where the season is
    being cancelled, the line says nothing puts it right, as no command posts the calendar
    again."""
    league, asked = await start(tmp_path, monkeypatch)
    assert not league.errors, league.errors

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    logged = list(league.bot.log_channel.sent)
    named = [line for line in logged if PROBLEM in line]
    assert len(named) == len(divisions), named
    opening = f"`Admin` (`<@{ADMIN_ID}>`) | {change}"
    for division in divisions:
        line = opening + posted.format(division=division, problem=PROBLEM)
        assert sum(each.startswith(line) for each in named) == 1, named
    assert not [line for line in logged if "not notified:" in line], logged
    if asked is not None:
        told = reply(asked)
        for words in (PROBLEM, "posted as text", "Not notified", "Image notices"):
            assert words not in told, told


#: The `post_calendar` job's line where the calendar fell back to text for a fault that is not
#: the league's: the problem in the words given, and the remedy by where the fault lies.
POSTED_AS_TEXT_BY_SOURCE = (
    " | Calendar posted as text\n"
    "  division: {division}\n"
    "  problem: {problem}\n"
    "  to put it right: {remedy}; once {once}, run `/division calendar-sync` while the season is "
    "still being raced"
)
#: The remedy's opening for a fault in the bot, and for the converter's absence.
BOT_REMEDY = "the fault is in the bot, and its detail is in the host's log"
HOST_REMEDY = ("Inkscape is not installed on the machine running the bot, and the host must "
               "install it")


@pytest.mark.parametrize(("cancelled", "answers", "problem", "remedy", "once"), [
    pytest.param(False, dict(fault=RuntimeError("KeyError: 7")), "the bot hit an internal fault",
                 BOT_REMEDY, "it is cleared", id="the drawing raising"),
    pytest.param(False, dict(problem="the bot hit an internal fault", fault_source="bot"),
                 "the bot hit an internal fault", BOT_REMEDY, "it is cleared",
                 id="a fault in the bot"),
    pytest.param(False, dict(problem="Inkscape is not installed on this host",
                             fault_source="host"),
                 "Inkscape is not installed on this host", HOST_REMEDY, "it has",
                 id="the converter absent"),
    pytest.param(True, dict(fault=RuntimeError("KeyError: 7")), "the bot hit an internal fault",
                 None, None,
                 id="the drawing raising in a cancelled season"),
    pytest.param(True, dict(problem="Inkscape is not installed on this host",
                            fault_source="host"),
                 "Inkscape is not installed on this host", None, None,
                 id="the converter absent in a cancelled season"),
])
async def test_a_calendar_whose_drawing_fails_says_what_puts_it_right_by_where_the_fault_lies(
    tmp_path, monkeypatch, cancelled, answers, problem, remedy, once,
):
    """Season 3's placements approved by the admin, Pro's and Am's calendars drawn by a drawing
    that raises "KeyError: 7", that comes back with a fault in the bot, or that comes back with
    the converter absent. Each calendar is posted as text and the queue does not stop; the
    `post_calendar` job's line names the problem by its kind, never the raised words, and says
    what puts it right by where the fault lies: that the fault is the bot's and its detail in the
    host's log, or that the host must install Inkscape, then the command that posts it again,
    and never to fix the template. Where season 3 is instead cancelled with `/season cancel` and
    Pro's calendar is drawn by a drawing that raises, or that comes back with the converter
    absent, the line names the problem the same way and still says nothing puts it right, as no
    command posts the calendar again once the season is cancelled."""
    if cancelled:
        league = await ongoing_league(tmp_path, images=True)
    else:
        league = await season_league(tmp_path, monkeypatch=monkeypatch, images=True)
    if "fault_source" in answers:
        from leaguebot.core.models.fault_source import FaultSource

        answers = dict(answers, fault_source=FaultSource(answers["fault_source"]))
    draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(**answers))
    if cancelled:
        await cancel_season(league)
    else:
        await press_approve(league)
    assert not league.errors, league.errors

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    logged = list(league.bot.log_channel.sent)
    assert not [line for line in logged if "KeyError" in line], logged
    assert not [line for line in logged if "fix the calendar template" in line], logged
    if cancelled:
        opening = f"`Admin` (`<@{ADMIN_ID}>`) | `/season cancel`"
        lines = [opening + POSTED_AS_TEXT_IN_A_CANCELLED_SEASON.format(
            division="Pro", problem=problem)]
    else:
        opening = (f"`Admin` (`<@{ADMIN_ID}>`) | the \u2705 Approve button of "
                   "`/season placements-review`")
        lines = [opening + POSTED_AS_TEXT_BY_SOURCE.format(
            division=division, problem=problem, remedy=remedy, once=once)
            for division in ("Pro", "Am")]
    for line in lines:
        assert sum(each.startswith(line) for each in logged) == 1, logged


def _notices_told(league: Any) -> str:
    """The "Image notices" section a reply ends in for Pro's calendar drawn with `NOTICE`, grouped
    as the drawing hands it back: Pro's calendar labelled as its log line names it, linked to the
    log channel's one message holding the notice, then the grouped notice."""
    [held] = [n for n, line in enumerate(league.bot.log_channel.sent, 1) if NOTICE in line]
    return "\n\n" + told_section("calendar — Season 3 Pro", f"https://discord.test/{held}")


def _stop_notice(league: Any) -> str:
    """The one stop notice in the log channel."""
    [notice] = [line for line in league.bot.log_channel.sent
                if line.startswith("❌ The queue is stopped at job #")]
    return notice


async def _cancel_division(league: Any) -> Any:
    """Cancel Pro, as admin 77; the queue is not run."""
    return await cancel_division(league, "Pro")


@pytest.mark.parametrize(("cancel", "change"), [
    pytest.param(_cancel, "`/round cancel`", id="/round cancel"),
    pytest.param(_cancel_division, "`/division cancel`", id="/division cancel"),
    pytest.param(cancel_season, "`/season cancel`", id="/season cancel"),
])
async def test_a_drawn_calendar_s_notices_reach_the_log_once_in_its_posting_job(
    tmp_path, monkeypatch, cancel, change,
):
    """Season 3 being raced with the images module on; the drawing the builder handed the calendar
    job draws Pro's calendar as a PNG with one notice, round 12 not fitting. Pro's round 3, Pro, or
    season 3 is cancelled, and Pro's calendar is posted again as a picture. The queue does not
    stop; the log channel holds the notice once, in one line opening with the admin and the
    command, naming the calendar, season 3 and Pro and carrying the notice grouped as the drawing
    handed it back, never bulleted again, which the posting job carries among its own lines
    ([IMG-PST-021]; the owner's decision on #288: code inside a job never calls `post_log`). The
    admin's reply ends in one "Image notices" section listing the grouped notice under `calendar —
    Season 3 Pro`, linked to that message [IMG-PST-025]."""
    from tests.support.change_queue import queued_log_lines

    league = await ongoing_league(tmp_path, images=True)
    png = tmp_path / "calendar.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    draw_calendars_with(league.bot, monkeypatch,
                        CalendarDrawingStub(picture=png, notices=GROUPED_NOTICE))
    interaction = await cancel(league)
    assert not league.errors, league.errors

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    logged = [*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)]
    named = [line for line in logged if NOTICE in line]
    assert len(named) == 1, logged
    assert named[0].startswith(f"`Admin` (`<@{ADMIN_ID}>`) | {change} |"), named[0]
    assert f"| {logged_block('calendar — Season 3 Pro')}" in named[0], named[0]
    told = reply(interaction)
    assert told.count("⚠️ **Image notices**") == 1, told
    assert _notices_told(league) in told, told


#: The kinds of fault a stop names in the tests below.
REFUSED = "Discord refused or failed a request from the bot"
NOT_RECORDED = "the bot could not read or write its database"
UNREACHED = "Discord could not be reached or did not answer"


_UNKEPT = pytest.mark.xfail(
    strict=True,
    reason="#1178: a stop says nothing of its picture, whose notices only a refusal keeps")


@pytest.mark.parametrize(("stopped", "failed"), [
    pytest.param("refused", f"({REFUSED}; it was posting the picture, and a further try posts "
                 "the text instead)", marks=_UNKEPT, id="refused by Discord"),
    pytest.param("dropped", f"({UNREACHED}; it was posting the picture, and a further try posts "
                 "the text instead)", marks=_UNKEPT, id="connection dropped"),
    pytest.param("not recorded", f"({NOT_RECORDED})", id="could not be recorded"),
])
async def test_a_stopped_calendar_s_notices_reach_the_log_once_when_it_is_retried(
    tmp_path, monkeypatch, stopped, failed,
):
    """Season 3 being raced with the images module on; the drawing the builder handed the calendar
    job draws Pro's calendar as a PNG with one notice, round 12 not fitting. Pro's round 3 is
    cancelled, and Pro's calendar channel refuses the picture, or the connection drops as it is
    sent, or it is sent and the bot cannot record it, so the queue stops at the calendar's posting
    job. The stop notice names the kind of fault, and says that a further try posts the text only
    where the picture did not go out. The fault is lifted, and a Retry posts the calendar as text:
    the queue runs to the end, one new calendar stands, and the log channel holds the notice once,
    in one line naming the calendar, season 3 and Pro and carrying the notice grouped as the
    drawing handed it back, never lost with the stopped try. The admin's reply,
    after the Retry, still lists the notice under `calendar — Season 3 Pro`, linked to that
    message [IMG-PST-025]."""
    from tests.support.change_queue import queued_log_lines

    league = await ongoing_league(tmp_path, images=True)
    png = tmp_path / "calendar.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    draw_calendars_with(league.bot, monkeypatch,
                        CalendarDrawingStub(picture=png, notices=GROUPED_NOTICE))
    channel = league.channel(PRO_CALENDAR)
    if stopped == "refused":
        channel.fail_when = lambda _content, _kwargs: True
    elif stopped == "dropped":
        channel.send_fails = aiohttp.ServerDisconnectedError()
    else:
        await refuse_the_job(league.db_path, ROUND_CANCEL_KIND, "post_calendar", True)
    interaction = await _cancel(league)

    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_calendar"
    assert f" failed {failed}. The bot tries again" in _stop_notice(league)
    channel.fail_when = channel.send_fails = None
    if stopped == "not recorded":
        await refuse_the_job(league.db_path, ROUND_CANCEL_KIND, "post_calendar", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [stands] = channel.messages.values()
    assert "Round 3" in stands.content
    logged = [*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)]
    named = [line for line in logged if NOTICE in line]
    assert len(named) == 1, logged
    assert f"| {logged_block('calendar — Season 3 Pro')}" in named[0], named[0]
    told = reply(interaction)
    assert told.count("⚠️ **Image notices**") == 1, told
    assert _notices_told(league) in told, told


@pytest.mark.parametrize(("cancel", "answers", "stopped", "why", "posted"), [
    pytest.param(_cancel, dict(problem=PROBLEM), "refused",
                 (f"({PROBLEM}; correct the calendar template)",), POSTED_AS_TEXT,
                 id="the league's fault, the text refused"),
    pytest.param(_cancel, dict(problem=PROBLEM), "not recorded",
                 (f"({PROBLEM}; correct the calendar template)",), POSTED_AS_TEXT,
                 id="the league's fault, the text not recorded"),
    pytest.param(_cancel, dict(problem=PROBLEM), "dropped",
                 (f"({PROBLEM}; correct the calendar template)",), POSTED_AS_TEXT,
                 id="the league's fault, the connection dropped on the text"),
    pytest.param(_cancel, dict(fault=RuntimeError("KeyError: 7")), "refused",
                 ("(the bot hit an internal fault", BOT_REMEDY), None,
                 id="the bot's fault, the text refused"),
    pytest.param(_cancel, dict(problem="Inkscape is not installed on this host",
                               fault_source="host"), "refused",
                 ("(Inkscape is not installed on this host", "the host must install it"), None,
                 id="Inkscape missing, the text refused"),
    pytest.param(cancel_season, dict(problem=PROBLEM), "refused", (f"({PROBLEM})",),
                 POSTED_AS_TEXT_IN_A_CANCELLED_SEASON, id="the season cancelled"),
])
@pytest.mark.xfail(
    strict=True, reason="#1178: a stop does not say why the calendar could not be drawn")
async def test_a_calendar_neither_drawn_nor_posted_as_text_stops_saying_why(
    tmp_path, monkeypatch, cancel, answers, stopped, why, posted,
):
    """Season 3 being raced with the images module on; Pro's round 3, or season 3, is cancelled.
    Pro's calendar cannot be drawn, and its text is refused, or sent and not recorded, or the
    connection drops as it is sent: the queue stops. The stop notice says why there is no picture, with what puts it right by where the
    fault lies and nothing where the season is cancelled, and what became of the text; it shows
    no raw error and names no command that posts the picture. Once the fault is lifted and Retry
    pressed, the calendar is posted as text and the line saying so is in the log channel once."""
    league = await ongoing_league(tmp_path, images=True)
    if "fault_source" in answers:
        from leaguebot.core.models.fault_source import FaultSource

        answers = dict(answers, fault_source=FaultSource(answers["fault_source"]))
    draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(**answers))
    channel = league.channel(PRO_CALENDAR)
    kind = ROUND_CANCEL_KIND if cancel is _cancel else SEASON_CANCEL_KIND
    if stopped == "refused":
        channel.fail_when = lambda _content, _kwargs: True
        fault, became = REFUSED, "the text sent in its place was refused too"
    elif stopped == "dropped":
        channel.send_fails = aiohttp.ServerDisconnectedError()
        fault, became = UNREACHED, "Discord did not confirm the text sent in its place"
    else:
        await refuse_the_job(league.db_path, kind, "post_calendar", True)
        fault, became = NOT_RECORDED, "the text sent in its place could not be recorded"
    await cancel(league)

    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_calendar"
    notice = _stop_notice(league)
    assert f" failed ({fault}; the picture could not be drawn {why[0]}" in notice
    assert all(words in notice for words in why)
    assert f"), and {became}). The bot tries again" in notice
    assert "KeyError" not in notice and "calendar-sync" not in notice

    channel.fail_when = channel.send_fails = None
    if stopped == "not recorded":
        await refuse_the_job(league.db_path, kind, "post_calendar", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    told = [line for line in league.bot.log_channel.sent if "Calendar posted as text" in line]
    assert len(told) == 1, told
    if posted is not None:
        assert posted.format(division="Pro", problem=PROBLEM) in told[0]


async def test_a_calendar_job_that_finds_no_calendar_channel_claims_no_text_posted(
    tmp_path, monkeypatch,
):
    """Pro's calendar stands as posted, but Pro has no calendar channel set, a state no command
    leaves; Pro's round 3 is cancelled. The calendar job posts nothing, and neither the reply nor
    the log channel says a calendar was posted as text."""
    league = await ongoing_league(tmp_path, images=True)
    _drawing_fails(league, monkeypatch)
    await league.write("UPDATE divisions SET calendar_channel_id = NULL WHERE id = ?", PRO)
    interaction = await _cancel(league)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.texts(PRO_CALENDAR) == []
    assert "posted as text" not in reply(interaction)
    assert not any("posted as text" in line for line in league.bot.log_channel.sent)


async def test_a_calendar_the_league_does_not_draw_is_posted_as_text_with_no_line(
    tmp_path, monkeypatch,
):
    """Season 3 being raced with the images module on, the drawing answering that the league does
    not draw its calendar; Pro's round 3 is cancelled. The calendar job draws nothing and posts
    Pro's textual calendar, and neither the reply nor the log channel says a calendar was posted
    as text: the text is what the league asked for, not a fallback."""
    from leaguebot.core.services.rounds.calendar_post_service import calendar_heading

    league = await ongoing_league(tmp_path, images=True)
    drawing = draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(wanted=False))
    interaction = await _cancel(league)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert drawing.drawn == []
    [posted] = league.texts(PRO_CALENDAR)
    assert posted.startswith(calendar_heading("Pro")), posted
    assert "posted as text" not in reply(interaction)
    assert not any("posted as text" in line for line in league.bot.log_channel.sent)


@pytest.mark.parametrize("season_number,drawn", [
    (3, "calendar — Season 3 Pro"),
    (None, "calendar — Pro"),
], ids=["season known", "season unknown"])
def test_the_calendar_is_named_by_its_season_and_division(season_number, drawn):
    """Pro's calendar of season 3 is named, in its notices' log line and the reply listing them,
    by its season and its division [IMG-PST-022]; where the season's number is
    unknown, it is left out."""
    from leaguebot.core.services.rounds.calendar_post_service import _drawn_as

    assert _drawn_as("Pro", season_number) == drawn
