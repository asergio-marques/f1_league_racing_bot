"""`/division calendar-sync` on the change queue (#439, slice 6): the command only posts, so it is a
member's change carried out on the queue whole (`calendar.sync`), acknowledged at once and the
acknowledgement updated with the outcome.

The league is `ongoing_league`'s: season 3 being raced, Pro's calendar standing as message 6001 in
its calendar channel (601), images off unless a test turns them on. Admin 77 runs the command, the
queue is run, and the test reads the channel, the database and what the admin was told. A calendar
Discord refuses stops the queue rather than going to the old retry queue, and its next try posts the
text.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from leaguebot.framework.models.change import ChangeOrigin
from leaguebot.core.models.season import SeasonStage, status_of_stage
from tests.support.calendar_drawing import CalendarDrawingStub, draw_calendars_with
from tests.support.change_queue import (
    change_rows,
    discard_job,
    http_error,
    member_interaction,
    refuse_the_job,
    register,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    tier_member,
)
from tests.support.drawn_notices import GROUPED_NOTICE, NOTICE, told_section
from tests.support.season_league import (
    ADMIN_ID,
    CALENDAR_MESSAGE,
    DIVISIONS,
    PRO,
    SEASON_ID,
    ongoing_league,
)
from tests.support.undecorate import undecorate

KIND = "calendar.sync"
PRO_CALENDAR = DIVISIONS[PRO][3].calendar


async def _sync(league: Any, name: str = "Pro") -> Any:
    """Run `/division calendar-sync` for *name* as admin 77; the queue is not run. Gives the
    interaction, its acknowledgement's message able to be edited."""
    from leaguebot.core.cogs.division_cog import DivisionCog

    interaction = member_interaction(
        league.bot, user=tier_member("admin", member_id=ADMIN_ID, display_name="Admin"),
    )
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name="division calendar-sync")
    interaction.followup.send.return_value = MagicMock(edit=AsyncMock())
    await undecorate(DivisionCog.division_calendar_sync)(league.division_cog, interaction, name)
    return interaction


def _content(call: Any) -> str:
    return str(call.args[0]) if call.args else str(call.kwargs.get("content", ""))


def _acknowledged(interaction: Any) -> str:
    """What the deferred command was first answered with: its first follow-up."""
    calls = interaction.followup.send.await_args_list
    return _content(calls[0]) if calls else ""


def _outcome(interaction: Any) -> str:
    """What the acknowledgement was last updated to say."""
    edits = interaction.followup.send.return_value.edit.await_args_list
    return _content(edits[-1]) if edits else ""


async def _calendar_id(league: Any) -> str | None:
    [row] = await league.rows("SELECT calendar_message_ids FROM divisions WHERE id = ?", PRO)
    return row["calendar_message_ids"]


def _calendar_events(league: Any) -> list[tuple[str, int]]:
    """What the calendar channel saw, in order: each send and delete, with its message."""
    return [(kind, mid) for kind, cid, mid in league.events if cid == PRO_CALENDAR]


async def _retried_posts(league: Any) -> list[dict[str, Any]]:
    """What waits on the old retry queue for Pro's calendar channel."""
    return await league.rows("SELECT * FROM pending_messages WHERE channel_id = ?", PRO_CALENDAR)


def _calendar_texts(league: Any) -> list[str]:
    from leaguebot.core.services.rounds.calendar_post_service import calendar_heading

    return [text for text in league.texts(PRO_CALENDAR) if calendar_heading("Pro") in text]


async def _queue_stopped_ahead(league: Any) -> None:
    """A change of the bot's, asked before anything else, whose job Discord refuses: the queue
    stops at it, and whatever is asked after it waits."""
    from leaguebot.framework.models.change import PlannedStep, StepFailedOnDiscord, StepKind, Verdict
    from leaguebot.framework.services.queue.change_types import ChangeType, Step

    async def _refused(_ctx: Any) -> Any:
        raise StepFailedOnDiscord("Missing Access")

    async def _go(_ctx: Any) -> Any:
        return Verdict.go()

    register(league.bot, ChangeType(
        kind="blocker", opening=(PlannedStep("block", {}),),
        steps={"block": Step("block", StepKind.ACT, _refused)}, check=_go,
        key=lambda _payload: "blocker", doing=lambda _payload: "Blocking",
        outcome=lambda _ctx: "",
    ))
    await league.bot.change_queue.ask("blocker", {}, what="the blocker", origin=ChangeOrigin.BOT)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "block"


def _pictures_on(league: Any, monkeypatch: Any, tmp_path: Any) -> list[str]:
    """The league draws its calendar, as a PNG, through the drawing the builder handed the
    calendar job; gives the divisions drawn, one entry per drawing."""
    png = tmp_path / "calendar.png"
    png.write_bytes(b"\x89PNG")
    return draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(picture=png)).drawn


async def test_a_calendar_sync_is_acknowledged_and_updated_with_its_outcome(tmp_path):
    """End to end: the new calendar is posted, then the old one deleted by the job after it,
    leaving one calendar in the channel, the new one, with its id saved."""
    league = await ongoing_league(tmp_path)

    interaction = await _sync(league)
    acknowledged = _acknowledged(interaction)
    await run_queue(league.bot)

    assert acknowledged.startswith("⏳ Posting the calendar of **Pro** again.")
    assert _outcome(interaction) == "✅ Calendar for **Pro** reposted as text."
    assert len(_calendar_texts(league)) == 1
    [line] = [line for line in league.bot.log_channel.sent
              if "| /division calendar-sync | Success" in line]
    assert "division: Pro" in line
    assert "posted as: text" in line

    [change] = [row for row in await change_rows(league.db_path) if row["kind"] == KIND]
    names = [job["name"] for job in await step_rows(league.db_path, change["id"])]
    assert names[:2] == ["post_calendar", "delete_replaced"]
    [new] = list(league.channel(PRO_CALENDAR).messages)
    assert new != CALENDAR_MESSAGE
    assert _calendar_events(league) == [("send", new), ("delete", CALENDAR_MESSAGE)]
    assert await _calendar_id(league) == json.dumps([new])


@pytest.mark.parametrize("failure", [
    pytest.param("send refused", id="send refused"),
    pytest.param("id not saved", id="its id cannot be saved"),
])
async def test_a_calendar_sync_that_cannot_post_stops_the_queue_and_queues_nothing_on_the_old_retry_queue(
    tmp_path, failure,
):
    """Discord refuses the calendar, or the new calendar's id cannot be saved once it is sent:
    the queue stops at the post, and no textual calendar waits on the old retry queue to land
    later, untracked, beside the old one."""
    league = await ongoing_league(tmp_path)
    if failure == "send refused":
        league.channel(PRO_CALENDAR).send_fails = http_error(
            discord.Forbidden, status=403, text="Missing Access"
        )
    else:
        await league.write(
            "CREATE TRIGGER refuse_calendar_id BEFORE UPDATE OF calendar_message_ids ON divisions "
            "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
        )

    await _sync(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "post_calendar"
    assert await _retried_posts(league) == []


async def test_a_retried_calendar_sync_posts_the_text(tmp_path, monkeypatch):
    """Images on: Discord refuses the picture, drawn with one notice (round 12 not fitting), and
    the queue stops; Retry posts the textual calendar, drawing nothing again, and the log channel
    holds the notice once, in one line naming the calendar and Pro and carrying the notice grouped
    as the drawing handed it back, never lost with the refused try. The reply still lists it,
    grouped, linked to that message (#550)."""
    from tests.support.change_queue import queued_log_lines
    from tests.support.drawn_notices import logged_block

    league = await ongoing_league(tmp_path, images=True)
    png = tmp_path / "calendar.png"
    png.write_bytes(b"\x89PNG")
    drawn = draw_calendars_with(league.bot, monkeypatch,
                                CalendarDrawingStub(picture=png, notices=GROUPED_NOTICE)).drawn
    league.channel(PRO_CALENDAR).fail_when = lambda _content, kwargs: bool(
        kwargs.get("file") or kwargs.get("files")
    )

    interaction = await _sync(league)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_calendar"

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert drawn == ["Pro"]
    assert len(_calendar_texts(league)) == 1
    assert _outcome(interaction).startswith("✅ Calendar for **Pro** reposted as text.")
    logged = [*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)]
    named = [line for line in logged if NOTICE in line]
    assert len(named) == 1, logged
    assert f"| {logged_block('calendar — Season 3 Pro')}" in named[0], named[0]
    held = league.bot.log_channel.sent.index(named[0]) + 1
    assert told_section(
        "calendar — Season 3 Pro", f"https://discord.test/{held}"
    ) in _outcome(interaction)


@pytest.mark.parametrize(("answers", "words"), [
    pytest.param(dict(problem="the template has no rows"), "the template has no rows",
                 id="a template problem"),
    pytest.param(dict(fault=RuntimeError("KeyError: 7")), "the bot hit an internal fault",
                 id="the drawing raising"),
])
async def test_a_calendar_sync_whose_render_fails_posts_nothing_and_says_the_old_calendar_stands(
    tmp_path, monkeypatch, answers, words,
):
    """A commanded posting: the render failing posts nothing and deletes nothing [COR-CAL-017,
    IMG-PST-008]. Pro's calendar synced while its drawing comes back with a template problem, or
    raises "KeyError: 7": the reply and the refusal's line give the template problem in its words,
    and a raised fault by its kind alone, never its own words."""
    league = await ongoing_league(tmp_path, images=True)
    draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(**answers))

    interaction = await _sync(league)
    await run_queue(league.bot)

    assert league.texts(PRO_CALENDAR) == []
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])
    assert _outcome(interaction) == (
        f"\u274c The calendar for **Pro** was not posted \u2014 {words}\n"
        "Nothing was deleted; the previous calendar still stands."
    )
    refusals = [line for line in league.bot.log_channel.sent
                if "`/division calendar-sync` refused for" in line]
    assert len(refusals) == 1
    assert words in refusals[0]
    assert "KeyError" not in refusals[0]


async def test_a_calendar_sync_asked_before_the_season_is_done_is_refused_when_it_runs(tmp_path):
    """The queue stopped ahead of the sync, and every division finished meanwhile: once the
    queue moves, the sync is refused in the command's own words, and nothing is posted."""
    from leaguebot.core.utils.season_gate import stage_refusal

    league = await ongoing_league(tmp_path)
    await _queue_stopped_ahead(league)
    interaction = await _sync(league)
    await league.write(
        "UPDATE seasons SET stage = ?, status = ? WHERE id = ?",
        SeasonStage.PENDING_COMPLETION.value,
        status_of_stage(SeasonStage.PENDING_COMPLETION).value, SEASON_ID,
    )

    await discard_job(league.bot)

    refusal = stage_refusal(SeasonStage.PENDING_COMPLETION, "division calendar-sync")
    assert refusal is not None
    assert refusal in _outcome(interaction)
    assert _calendar_texts(league) == []
    assert [row["state"] for row in await change_rows(league.db_path)
            if row["kind"] == KIND] == ["REFUSED"]


#: The command's refusal where the season's placements are not yet confirmed (#754), by the
#: name a league knows the stage by.
_NOT_YET = (
    "❌ A division's calendar is first posted when the season's placements are confirmed, so "
    "`/division calendar-sync` is not available until then. The season stands at **{}**."
)


@pytest.mark.parametrize(("stage", "refusal"), [
    pytest.param(None,
                 "❌ `/division calendar-sync` acts on the season this server is building or "
                 "racing, and there is none. A completed or cancelled season is an archive and "
                 "is never changed.",
                 id="no season"),
    pytest.param(SeasonStage.CONFIGURATION, _NOT_YET.format("Configuration"),
                 id="configuration"),
    pytest.param(SeasonStage.WAITING, _NOT_YET.format("Waiting"), id="waiting"),
    pytest.param(SeasonStage.SIGNUPS, _NOT_YET.format("Signups"), id="signups"),
    pytest.param(SeasonStage.PLACEMENTS, _NOT_YET.format("Placements"), id="placements"),
    pytest.param(SeasonStage.ONGOING, None, id="ongoing"),
    pytest.param(SeasonStage.ONGOING_SIGNUPS, None, id="ongoing, signups open"),
    pytest.param(SeasonStage.ONGOING_PLACEMENTS, None, id="ongoing, placements"),
    pytest.param(SeasonStage.PENDING_COMPLETION,
                 "❌ Every division of this season is done, so `/division calendar-sync` no "
                 "longer has anything to act on. What is left is repairing a division's "
                 "channels, amending the results of a round already final, arming a "
                 "finished round's next-day clean-ups again with `/round rearm`, and "
                 "`/season complete`.",
                 id="pending completion"),
    pytest.param(SeasonStage.COMPLETED,
                 "❌ `/division calendar-sync` is not available while the season stands at "
                 "**Completed**.",
                 id="completed"),
    pytest.param(SeasonStage.CANCELLED,
                 "❌ `/division calendar-sync` is not available while the season stands at "
                 "**Cancelled**.",
                 id="cancelled"),
])
def test_the_sync_is_refused_until_placements_are_confirmed(stage, refusal):
    """The one statement of the stages the sync runs in, which the command and the change's
    check both answer by (#754). A season standing at Configuration, Waiting, Signups or
    Placements has had no calendar posted yet, so the sync is refused, saying why and naming the
    stage. Once placements are confirmed — Ongoing, with or without a signup window or its
    placements — the sync runs. A season pending completion, and a server with no live season,
    keep the refusals they had; a completed or cancelled one gets the shared refusal naming its
    stage."""
    from leaguebot.core.services.rounds.calendar_post_service import sync_refusal

    assert sync_refusal(stage) == refusal


@pytest.mark.parametrize("stage", [
    pytest.param(SeasonStage.ONGOING_SIGNUPS, id="a signup window open"),
    pytest.param(SeasonStage.ONGOING_PLACEMENTS, id="its drivers being placed"),
])
async def test_a_season_being_raced_with_a_signup_window_or_placements_is_synced(
    tmp_path, stage,
):
    """Season 3 is being raced and has a mid-season signup window open, or is placing the drivers
    of one. Admin 77 syncs Pro's calendar and the queue runs: the calendar is posted, once, and the
    admin is told so. The sync stays open for the whole of a season being raced (#754)."""
    league = await ongoing_league(tmp_path)
    await league.write(
        "UPDATE seasons SET stage = ?, status = ? WHERE id = ?",
        stage.value, status_of_stage(stage).value, SEASON_ID,
    )

    interaction = await _sync(league)
    await run_queue(league.bot)

    assert _outcome(interaction) == "✅ Calendar for **Pro** reposted as text."
    assert len(_calendar_texts(league)) == 1


async def test_a_second_calendar_sync_is_not_refused_as_a_repeat(tmp_path):
    """Two syncs asked while the queue is stopped: a repost reads what it posts when it runs,
    so the second is queued too."""
    league = await ongoing_league(tmp_path)
    await _queue_stopped_ahead(league)

    await _sync(league)
    await _sync(league)

    assert [row["state"] for row in await change_rows(league.db_path)
            if row["kind"] == KIND] == ["QUEUED", "QUEUED"]


async def test_a_discarded_calendar_sync_says_the_previous_calendar_still_stands(tmp_path):
    league = await ongoing_league(tmp_path)
    league.channel(PRO_CALENDAR).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )

    interaction = await _sync(league)
    await run_queue(league.bot)
    await discard_job(league.bot)

    assert _outcome(interaction).startswith(
        "⛔ The calendar for **Pro** was not posted: a league admin discarded it. The previous "
        "calendar still stands; run `/division calendar-sync` again."
    )
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])


@pytest.mark.xfail(
    strict=True, reason="#1178: a discarded calendar sync lists no notices in its reply")
async def test_a_discarded_calendar_sync_lists_its_picture_s_notices(tmp_path, monkeypatch):
    """Images on: Discord refuses Pro's calendar, drawn with one notice (round 12 not fitting), and
    a league admin discards the stopped job. The reply says that the calendar was discarded and
    ends in the "Image notices" section, linked to the one log message holding the notice
    ([IMG-PST-025], [IMG-PST-028])."""
    league = await ongoing_league(tmp_path, images=True)
    png = tmp_path / "calendar.png"
    png.write_bytes(b"\x89PNG")
    draw_calendars_with(league.bot, monkeypatch,
                        CalendarDrawingStub(picture=png, notices=GROUPED_NOTICE))
    league.channel(PRO_CALENDAR).fail_when = lambda _content, _kwargs: True

    interaction = await _sync(league)
    await run_queue(league.bot)
    await discard_job(league.bot)

    [held] = [n for n, line in enumerate(league.bot.log_channel.sent, 1) if NOTICE in line]
    told = _outcome(interaction)
    assert told.startswith("⛔ The calendar for **Pro** was not posted: a league admin discarded it.")
    assert told.endswith(told_section("calendar — Season 3 Pro", f"https://discord.test/{held}"))
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])


@pytest.mark.xfail(
    strict=True, reason="#1178: the retry posts the calendar as text, replacing the picture")
async def test_a_calendar_sync_whose_refusal_was_not_saved_posts_nothing_on_the_retry(
    tmp_path, monkeypatch,
):
    """Images on: Pro's calendar cannot be drawn, its picture coming back with one notice, so
    `/division calendar-sync` posts nothing, and the bot cannot save that: the queue stops. The
    stop notice says why there is no picture and speaks of no text. A first Retry cannot be saved
    either, and a second goes through. Nothing is posted by any try, Pro's calendar still stands,
    and the reply gives the refusal and lists the notice ([COR-CAL-017], [IMG-PST-008],
    [IMG-PST-028])."""
    league = await ongoing_league(tmp_path, images=True)
    draw_calendars_with(league.bot, monkeypatch, CalendarDrawingStub(
        problem="the template has no rows", notices=GROUPED_NOTICE))
    await refuse_the_job(league.db_path, KIND, "post_calendar", True)
    failed = (
        "failed (the bot could not read or write its database; the picture could not be drawn "
        "(the template has no rows; correct the calendar template)). "
    )

    interaction = await _sync(league)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_calendar"
    await retry_job(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_calendar"
    await refuse_the_job(league.db_path, KIND, "post_calendar", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    logged = league.bot.log_channel.sent
    [stop] = [line for line in logged if line.startswith("❌ The queue is stopped at job #")]
    [retried] = [line for line in logged if line.startswith("❌ Retry of job #")]
    assert failed in stop and failed in retried
    assert _calendar_events(league) == []
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])
    [held] = [n for n, line in enumerate(logged, 1) if NOTICE in line]
    assert _outcome(interaction) == (
        "❌ The calendar for **Pro** was not posted — the template has no rows\n"
        "Nothing was deleted; the previous calendar still stands.\n\n"
        + told_section("calendar — Season 3 Pro", f"https://discord.test/{held}")
    )
