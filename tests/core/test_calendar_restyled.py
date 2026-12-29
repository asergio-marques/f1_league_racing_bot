"""A change of the pictures' time zone, clock format or date format, or of the calendar output's
switch, posts the standing calendars again in their new style (#829, slice 1).

The calendar picture draws its rounds' dates and times in the zone and the formats the image module
holds, so a change of any of the three that alters the value posts again the calendar of every
division still racing whose calendar is posted, as a picture, while the calendar picture output is
on [COR-CAL-012]. Switching that output
on or off posts the same calendars again in their new form, picture or text. The setting saves as
it always has and never holds up the queue; the calendars are posted again by a change of the bot's
own asked after it, whose posts stop the queue as every calendar post does, for Retry or Discard.

The league is `ongoing_league`'s: season 3 being raced, Pro's calendar standing as message 6001 in
its calendar channel (601), Am racing with no calendar posted. The image module is on with its
default configuration, the calendar output on unless a test turns it off, the rasteriser taken as
present, and each calendar drawn as a PNG by a stand-in for the drawing. Admin 77 runs the image
command, the queue is run, and the test reads the calendar channels, the database, the log and what
the admin was told.
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest
from discord import app_commands

from tests.support import saves
from tests.support.calendar_drawing import CalendarDrawingStub
from tests.support.change_queue import (
    discard_job,
    queued_log_lines,
    retry_job,
    run_queue,
    stopped_job,
)
from tests.support.drawn_notices import GROUPED_NOTICE, ZARA_FALLBACKS, linked_section
from tests.support.season_league import (
    AM,
    CALENDAR_MESSAGE,
    DIVISIONS,
    PRO,
    ongoing_league,
)
from tests.support.settings_league import interaction, last_said, said
from tests.support.undecorate import undecorate

PRO_CALENDAR = DIVISIONS[PRO][3].calendar
AM_CALENDAR = DIVISIONS[AM][3].calendar
#: Am's calendar, where a test has one standing in its channel.
AM_CALENDAR_MESSAGE = 6002
#: The words of the line the reply adds where calendars are being posted again in the new style.
POSTED_AGAIN = "being posted again"
#: The line the reply adds, beneath today's words, where calendars are being posted again.
POSTED_AGAIN_LINE = "The calendars already up are being posted again."
SYNC = "`/division calendar-sync`"
#: The line the reply adds, beneath today's words, where the calendars to post again could not
#: be found.
NOT_POSTED_AGAIN = (
    "⚠️ The setting is saved, but the calendars already up were not posted again: run "
    f"{SYNC} for each division still racing."
)
#: What `/images config toggle Calendar` says today, switching the output on, and off.
TOGGLED = {
    True: "✅ **Calendar** image output **enabled**.",
    False: "❌ **Calendar** image output **disabled**. Posting stays as text.",
}


# ---------------------------------------------------------------------------
# The league
# ---------------------------------------------------------------------------


async def _league(tmp_path: Any, monkeypatch: Any, *, calendar_on: bool = True,
                  wanted: Any = None) -> tuple[Any, CalendarDrawingStub]:
    """The league of the module docstring, its calendar output *calendar_on*; gives it and the
    stand-in drawing its calendars. The image configuration is read from the database, as the
    bot reads it. With *wanted*, whether the league draws its calendar is answered by the
    stand-in as *wanted* (a value, or the error asking raises) rather than read from the
    switches."""
    import leaguebot.image.services.render.image_render_service as render

    monkeypatch.setattr(render, "converter_available", lambda *, use_cache=True: True)
    league = await ongoing_league(tmp_path, images=True)
    await saves.create_image_defaults(league.db_path)
    if calendar_on:
        await saves.set_aspect(league.db_path, "calendar", True)
    for stubbed in ("get_config", "get_toggles"):
        # The league's builder answers these as an unconfigured module; here they read the
        # database, so that the image commands and the drawing's switches see what they save.
        delattr(league.bot.image_config_service, stubbed)
    png = tmp_path / "calendar.png"
    png.write_bytes(b"\x89PNG")
    stub = CalendarDrawingStub(picture=png, wanted=True if wanted is None else wanted)
    names = ("draw_calendar", "discard_picture") + (("calendar_wanted",) if wanted is not None
                                                    else ())
    for name in names:
        monkeypatch.setattr(league.bot.image_drawing, name, getattr(stub, name))
    return league, stub


async def _ask(league: Any, method: str, command: str, **args: Any) -> Any:
    """Run `/<command>` (`ImageCog.<method>`) as Admin with *args*; the queue is not run."""
    from leaguebot.image.cogs.image_cog import ImageCog

    asked = interaction(league.bot, command)
    asked.response.send_modal = AsyncMock()
    await undecorate(getattr(ImageCog, method))(ImageCog(league.bot), asked, **args)
    return asked


#: Each restyle, by route: the command's method, its name, its argument, and the column and value
#: it saves.
RESTYLES = {
    "time-zone": ("config_time_zone", "images config time-zone",
                  {"zone": "Europe/Lisbon"}, "time_zone", "Europe/Lisbon"),
    "time-format": ("config_time_format", "images config time-format",
                    {"clock": app_commands.Choice(name="12-hour (2:30 PM)", value="12H")},
                    "time_format", "12H"),
    "date-format": ("config_date_format", "images config date-format",
                    {"style": app_commands.Choice(name="14 Jun 2026", value="DD_MON_YYYY")},
                    "date_format", "DD_MON_YYYY"),
}
#: What each restyle's reply says today, where nothing is posted again.
TODAY = {
    "time-zone": "✅ Time zone set to `Europe/Lisbon`.\nTimes are shown in the offset that zone "
                 "carries **on the date displayed**, so a season spanning a daylight-saving "
                 "change stays correct.",
    "time-format": "✅ Clock format set to **12-hour (2:30 PM)**.",
    "date-format": "✅ Date format set to **14 Jun 2026**.",
}


async def _restyle(league: Any, route: str = "time-zone") -> Any:
    method, command, args, _column, _value = RESTYLES[route]
    return await _ask(league, method, command, **args)


async def _toggle(league: Any, aspect: str = "calendar", label: str = "Calendar") -> Any:
    return await _ask(league, "config_toggle", "images config toggle",
                      aspect=app_commands.Choice(name=label, value=aspect))


async def _saved(league: Any, route: str) -> Any:
    _method, _command, _args, column, _value = RESTYLES[route]
    [row] = await league.rows(f"SELECT {column} AS value FROM image_config")
    return row["value"]


def _events(league: Any, channel_id: int) -> list[tuple[str, int]]:
    """What *channel_id* saw, in order: each send and delete, with its message."""
    return [(kind, mid) for kind, cid, mid in league.events if cid == channel_id]


def _as_picture(league: Any, channel_id: int) -> list[bool]:
    """For each message sent to *channel_id*, in order, whether it carried a file."""
    return [bool(files) for files in league.channel(channel_id).files]


async def _calendar_id(league: Any, division: int = PRO) -> str | None:
    [row] = await league.rows("SELECT calendar_message_ids FROM divisions WHERE id = ?", division)
    return row["calendar_message_ids"]


async def _logged(league: Any) -> list[str]:
    return [*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)]


def _reposted(league: Any) -> int:
    """The one message now standing in Pro's calendar channel, the old one deleted after it was
    posted."""
    [new] = list(league.channel(PRO_CALENDAR).messages)
    assert new != CALENDAR_MESSAGE
    assert _events(league, PRO_CALENDAR) == [("send", new), ("delete", CALENDAR_MESSAGE)]
    return new


# ---------------------------------------------------------------------------
# A restyle posts the standing calendars again
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("am", [
    pytest.param(None, id="Am racing, no calendar posted"),
    pytest.param("CANCELLED", id="Am cancelled, its calendar posted"),
    pytest.param("FINISHED", id="Am finished, its calendar posted"),
])
@pytest.mark.parametrize("route", sorted(RESTYLES))
async def test_a_restyled_date_reposts_only_calendars_already_posted_as_pictures(
    tmp_path, monkeypatch, route, am
):
    """The time zone set to Europe/Lisbon, the clock to 12-hour, or the date format to "14 Jun
    2026", the calendar output on, Pro's calendar standing as message 6001, and Am either racing
    with no calendar posted, or cancelled or finished with its calendar standing as message 6002.
    Once run, the setting is saved and the reply gives today's words and, beneath them, "The
    calendars already up are being posted again."; Pro's calendar is posted again as a picture, the old one
    deleted after it and the new one's id saved; Am's channel sees nothing, its calendar, where
    it has one, left standing; and the queue is not stopped."""
    league, stub = await _league(tmp_path, monkeypatch)
    if am is not None:
        await league.write("UPDATE divisions SET status = ?, calendar_message_ids = ? WHERE id = ?",
                           am, json.dumps([AM_CALENDAR_MESSAGE]), AM)
        league.channel(AM_CALENDAR).seed(AM_CALENDAR_MESSAGE, "Am's calendar")

    asked = await _restyle(league, route)
    await run_queue(league.bot)

    assert await _saved(league, route) == RESTYLES[route][4]
    assert last_said(asked) == f"{TODAY[route]}\n{POSTED_AGAIN_LINE}"
    new = _reposted(league)
    assert _as_picture(league, PRO_CALENDAR) == [True]
    assert await _calendar_id(league) == json.dumps([new])
    assert stub.drawn == ["Pro"]
    assert _events(league, AM_CALENDAR) == []
    assert await _calendar_id(league, AM) == (
        None if am is None else json.dumps([AM_CALENDAR_MESSAGE]))
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("held", [
    pytest.param("off", id="calendar output off"),
    pytest.param("held", id="value already held"),
])
async def test_a_restyle_that_changes_no_picture_reposts_nothing(tmp_path, monkeypatch, held):
    """Pro's calendar standing as message 6001, and either the calendar output off while the
    time zone is set to Europe/Lisbon, or the output on while the time zone is set to UTC, which
    the league holds already. Once run, the reply says today's words alone, nothing is drawn,
    Pro's calendar channel sees nothing and its calendar still stands."""
    league, stub = await _league(tmp_path, monkeypatch, calendar_on=held == "held")
    zone = "UTC" if held == "held" else "Europe/Lisbon"

    asked = await _ask(league, "config_time_zone", "images config time-zone", zone=zone)
    await run_queue(league.bot)

    reply = last_said(asked)
    assert POSTED_AGAIN not in reply, reply
    if held == "off":
        assert reply == TODAY["time-zone"]
    assert stub.drawn == []
    assert _events(league, PRO_CALENDAR) == []
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])


async def test_a_calendar_that_cannot_be_drawn_is_posted_again_as_text(tmp_path, monkeypatch):
    """The time zone set to Europe/Lisbon, the calendar output on, Pro's calendar standing as
    message 6001, and drawing Pro's calendar raising "KeyError: 7". No member asked for this
    posting, so once run Pro's calendar is posted again as text, 6001 deleted after it and the
    new one's id saved; one log line says the calendar was posted as text, naming Pro, the
    problem ("the bot hit an internal fault") and `/division calendar-sync`; and the queue is not
    stopped."""
    league, stub = await _league(tmp_path, monkeypatch)
    stub.fault = RuntimeError("KeyError: 7")

    await _restyle(league)
    await run_queue(league.bot)

    assert stub.drawn == ["Pro"]
    assert await stopped_job(league.db_path) is None
    new = _reposted(league)
    assert _as_picture(league, PRO_CALENDAR) == [False]
    assert await _calendar_id(league) == json.dumps([new])
    logged = await _logged(league)
    named = [line for line in logged
             if "Calendar posted as text" in line and "division: Pro" in line
             and "problem: the bot hit an internal fault" in line and SYNC in line]
    assert len(named) == 1, logged


# ---------------------------------------------------------------------------
# A repost Discord refuses, or one that cannot be planned
# ---------------------------------------------------------------------------


def _pictures_refused(league: Any) -> None:
    """Discord refuses every picture sent to Pro's calendar channel, and takes its text."""
    league.channel(PRO_CALENDAR).fail_when = lambda _content, kwargs: bool(
        kwargs.get("file") or kwargs.get("files")
    )


async def test_a_refused_repost_stops_the_lane_and_retries_as_text(tmp_path, monkeypatch):
    """The time zone set to Europe/Lisbon, the calendar output on, Pro's calendar standing as
    message 6001, and Discord refusing the picture in Pro's calendar channel. Once run, the
    setting is saved, the reply saying the calendars are being posted again, and the queue stops at the calendar's post with 6001
    still standing; Retry posts Pro's calendar as text, and 6001 is deleted after it."""
    league, _stub = await _league(tmp_path, monkeypatch)
    _pictures_refused(league)

    asked = await _restyle(league)
    await run_queue(league.bot)

    assert await _saved(league, "time-zone") == "Europe/Lisbon"
    assert last_said(asked) == f"{TODAY['time-zone']}\n{POSTED_AGAIN_LINE}"
    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "post_calendar"
    assert CALENDAR_MESSAGE in league.channel(PRO_CALENDAR).messages

    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    new = _reposted(league)
    assert _as_picture(league, PRO_CALENDAR) == [False]
    assert await _calendar_id(league) == json.dumps([new])


async def test_a_discarded_repost_names_the_division_and_the_sync_in_the_log(
    tmp_path, monkeypatch
):
    """As above, Discord refusing the picture and the queue stopped at Pro's calendar's post;
    a league admin presses Discard. The queue goes on, message 6001 still stands as Pro's
    calendar, and one log line names Pro, says its old calendar still stands, and says to run
    `/division calendar-sync`."""
    league, _stub = await _league(tmp_path, monkeypatch)
    _pictures_refused(league)
    await _restyle(league)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_calendar"

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert list(league.channel(PRO_CALENDAR).messages) == [CALENDAR_MESSAGE]
    assert await _calendar_id(league) == json.dumps([CALENDAR_MESSAGE])
    named = [line for line in await _logged(league)
             if "Pro" in line and "still stands" in line and SYNC in line]
    assert len(named) == 1, await _logged(league)


async def test_a_fault_finding_the_calendars_leaves_the_setting_saved_and_says_so(
    tmp_path, monkeypatch
):
    """The time zone set to Europe/Lisbon, Pro's calendar standing as message 6001, and asking
    whether the league draws its calendar failing with "disk I/O error" as the calendars to post
    again are found. Once run, the time zone is saved, its audit entry and Success line written;
    the reply gives today's words and, beneath them, that the setting is saved but the calendars
    already up were not posted again, to run `/division calendar-sync` for each division still
    racing; nothing is posted or deleted, and the queue is not stopped."""
    league, stub = await _league(tmp_path, monkeypatch, wanted=RuntimeError("disk I/O error"))

    asked = await _restyle(league)
    await run_queue(league.bot)

    assert await _saved(league, "time-zone") == "Europe/Lisbon"
    assert last_said(asked) == f"{TODAY['time-zone']}\n{NOT_POSTED_AGAIN}"
    assert stub.wanted_asked >= 1
    assert stub.drawn == []
    assert _events(league, PRO_CALENDAR) == []
    assert await stopped_job(league.db_path) is None
    assert any("/images config time-zone | Success" in line for line in await _logged(league))


# ---------------------------------------------------------------------------
# Switching the calendar output posts the standing calendars again in their new form
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("on_before", "as_picture"), [
    pytest.param(False, True, id="switched on: posted again as a picture"),
    pytest.param(True, False, id="switched off: posted again as text"),
])
async def test_switching_the_calendar_output_reposts_the_standing_calendars_in_their_new_form(
    tmp_path, monkeypatch, on_before, as_picture
):
    """Pro's calendar standing as message 6001, Am racing with no calendar posted, and
    `/images config toggle Calendar` switching the calendar output on from off, or off from on.
    Once run, the switch is saved and the reply gives today's words and, beneath them, "The
    calendars already up are being posted again."; Pro's
    calendar is posted again, as a picture where the output is now on and as text where it is
    now off, the old one deleted after it; Am's channel sees nothing."""
    league, _stub = await _league(tmp_path, monkeypatch, calendar_on=on_before)

    asked = await _toggle(league)
    await run_queue(league.bot)

    [row] = await league.rows(
        "SELECT enabled FROM image_aspect_toggles WHERE aspect = 'calendar'"
    )
    assert bool(row["enabled"]) is not on_before
    assert last_said(asked) == f"{TOGGLED[not on_before]}\n{POSTED_AGAIN_LINE}", said(asked)
    _reposted(league)
    assert _as_picture(league, PRO_CALENDAR) == [as_picture]
    assert _events(league, AM_CALENDAR) == []


async def test_switching_another_output_reposts_no_calendar(tmp_path, monkeypatch):
    """The calendar output on, Pro's calendar standing as message 6001, and `/images config
    toggle Lineup` switching the lineup output on: once run, nothing is drawn and Pro's calendar
    channel sees nothing."""
    league, stub = await _league(tmp_path, monkeypatch)

    asked = await _toggle(league, "lineup", "Lineup")
    await run_queue(league.bot)

    assert POSTED_AGAIN not in last_said(asked)
    assert stub.drawn == []
    assert _events(league, PRO_CALENDAR) == []


# ---------------------------------------------------------------------------
# The notices of the calendars posted again
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("setting", ["time zone changed", "calendar output switched on"])
@pytest.mark.xfail(strict=True, reason="#572: the calendars posted again tell no reply of notices")
async def test_a_restyle_s_reply_gains_the_notices_of_the_calendars_posted_again(
    tmp_path, monkeypatch, setting,
):
    """Pro's and Am's calendars both stand, and each picture is drawn with notices of its own.
    Admin changes the time zone to Europe/Lisbon with the calendar output on, or switches that
    output on. The reply says at first what it says today, that the calendars are being posted
    again; once the queue has posted them it gains, after a blank line, one "Image notices"
    section naming both calendars, each linked to the log message holding its notices and with
    them beneath ([IMG-PST-025, IMG-PST-040])."""
    switched_on = setting == "calendar output switched on"
    league, stub = await _league(tmp_path, monkeypatch, calendar_on=not switched_on)
    await league.write("UPDATE divisions SET calendar_message_ids = ? WHERE id = ?",
                       json.dumps([AM_CALENDAR_MESSAGE]), AM)
    league.channel(AM_CALENDAR).seed(AM_CALENDAR_MESSAGE, "Am's calendar")
    notices = {"Pro": GROUPED_NOTICE, "Am": ZARA_FALLBACKS}

    async def _drawn(division: Any, *args: Any, **kwargs: Any) -> Any:
        stub.notices = notices[division.name]
        return await stub.draw_calendar(division, *args, **kwargs)

    monkeypatch.setattr(league.bot.image_drawing, "draw_calendar", _drawn)

    asked = await (_toggle(league) if switched_on else _restyle(league))
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    section = linked_section(league.bot.log_channel, {
        f"calendar — Season 3 {name}": told for name, told in notices.items()
    })
    words = f"{TOGGLED[True] if switched_on else TODAY['time-zone']}\n{POSTED_AGAIN_LINE}"
    _on_the_queue, *told = said(asked)
    assert told == [words, f"{words}\n\n{section}"]
