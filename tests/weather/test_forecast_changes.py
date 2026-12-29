"""A weather forecast on the change queue: its draw, its post and the deletion of the phase it
supersedes, each a job of its own (#439, slice 6).

A phase is drawn, recorded and its calculation written to the log channel in one save
[WTH-LOG-001]; its forecast is posted by a job after it, which saves the message's id; and the
forecast of the phase it supersedes is deleted by a job after that. A forecast Discord refuses, or
whose forecast channel is unset, stops the queue, and is tried again as text; a deletion Discord
refuses stops it too, the earlier forecast's record kept. A mystery round's phase 1 is its notice,
and its phases 2 and 3 nothing. A forecast whose turn comes after its round's race is dropped
(A25).

The league is `ongoing_league`'s with weather on: season 3 being raced, Pro's round 3 (id 213) at
Silverstone Circuit, 90 days ahead, with a short qualifying and a long race; Pro's forecast channel
is 605 and its role 801. Each test asks for a phase through weather's `ask_forecast`, as the timers
do, runs the queue and reads the forecast channel, the log channel and the database. Images are
off, so a forecast is posted as text, unless a test hands the job a picture by patching
the image drawing's `attach_forecast`, which the post job is handed.
"""
from __future__ import annotations

import io
import json
import re
from datetime import timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import aiohttp
import discord
import pytest

from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    in_a_job,
    refuse_the_job,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    updated_reply,
)
from tests.support.season_league import (
    DIVISIONS,
    PRO,
    PRO_ROLE,
    ongoing_league,
    posted_forecast,
    round_id,
    run_division_channel_command,
)
from tests.support.settings_league import unruled
from tests.support.switches import answer_switch

#: The kind of a forecast's change.
KIND = "weather.forecast"
ROUND = round_id(PRO, 3)
FORECAST = DIVISIONS[PRO][3].forecast
TRACK = "Silverstone Circuit"


async def _league(tmp_path: Any, *, mystery: bool = False) -> Any:
    """The league of the module docstring; round 3 a mystery round where *mystery* is set."""
    league = await ongoing_league(tmp_path, weather=True)
    await league.write("UPDATE rounds SET track_name = ? WHERE division_id = ?", TRACK, PRO)
    if mystery:
        await league.write("UPDATE rounds SET format = 'MYSTERY' WHERE id = ?", ROUND)
    for session in ("SHORT_QUALIFYING", "LONG_RACE"):
        await league.write("INSERT INTO sessions (round_id, session_type) VALUES (?, ?)",
                           ROUND, session)
    return league


async def _ask(league: Any, phase: int, round_: int = ROUND) -> None:
    """Ask the queue for *phase* of *round_*, as its timer does; the queue is not run."""
    from leaguebot.weather.services.forecast_changes import ask_forecast

    await ask_forecast(league.bot.change_queue, league.db_path, round_, phase)


async def _posted(league: Any, *phases: int) -> None:
    """Each of *phases*, in turn, asked and run through the queue to its end."""
    for phase in phases:
        await _ask(league, phase)
        await run_queue(league.bot)
    assert await stopped_job(league.db_path) is None


async def _jobs(league: Any) -> list[dict[str, Any]]:
    """Every job of every forecast change, in order, each with its payload read back and laid
    over its change's payload, so a job that carries no phase of its own (the opening draw)
    reads as its change's phase."""
    changes = {row["id"]: json.loads(row["payload"] or "{}")
               for row in await change_rows(league.db_path) if row["kind"] == KIND}
    jobs = [job for job in await step_rows(league.db_path) if job["change_id"] in changes]
    for job in jobs:
        job["payload"] = {**changes[job["change_id"]], **json.loads(job["payload"] or "{}")}
    return jobs


async def _run_through(league: Any, name: str, phase: int) -> None:
    """Run the queue a job at a time until the job *name* of *phase* is done."""
    for _ in range(100):
        if any(job["name"] == name and job["payload"].get("phase") == phase and job["done_at"]
               for job in await _jobs(league)):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"{name} of phase {phase} never finished: {await _jobs(league)}")


def _events(league: Any) -> list[tuple[str, int]]:
    """What the forecast channel saw, in order: each send and delete, with its message."""
    return [(kind, mid) for kind, cid, mid in league.events if cid == FORECAST]


def _ids(events: list[tuple[str, int]], *kinds: str) -> list[int]:
    """The messages of *events*, which are *kinds* in that order."""
    assert [kind for kind, _ in events] == list(kinds), events
    return [mid for _, mid in events]


async def _said(league: Any) -> str:
    """Every log line, sent or still waiting on the old retry queue."""
    from tests.support.change_queue import queued_log_lines

    return "\n".join([league.log(), *await queued_log_lines(league.db_path)])


async def _forecasts(league: Any, round_: int = ROUND) -> dict[int, int]:
    """The forecasts recorded for *round_*: each phase's message id."""
    return {row["phase_number"]: int(row["message_id"]) for row in await league.rows(
        "SELECT phase_number, message_id FROM forecast_messages WHERE round_id = ?", round_)}


async def _draws(league: Any, phase: int, round_: int = ROUND) -> int:
    """How many active draws of *phase* are recorded for *round_*."""
    [row] = await league.rows(
        "SELECT COUNT(*) AS n FROM phase_results WHERE round_id = ? AND phase_number = ? "
        "AND status = 'ACTIVE'", round_, phase)
    return row["n"]


async def _done(league: Any, phase: int, round_: int = ROUND) -> int:
    [row] = await league.rows(f"SELECT phase{phase}_done AS done FROM rounds WHERE id = ?", round_)
    return row["done"]


def _refusing(league: Any) -> None:
    league.channel(FORECAST).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Access")


def _accepting(league: Any) -> None:
    league.channel(FORECAST).send_fails = None


@pytest.mark.parametrize("phase", [1, 2, 3])
async def test_a_phase_s_draw_and_its_calculation_line_are_saved_together_before_its_forecast_is_posted(
    tmp_path, phase,
):
    """The draw's save holds the draw, the phase's flag and its calculation line, and nothing is
    sent until the post job after it (folded defect 6). The line's header names the round as a
    league reads it, "Round 3 in **Pro**", never by its database id (B7)."""
    league = await _league(tmp_path)
    await _posted(league, *range(1, phase))
    before = len(_events(league))

    await _ask(league, phase)
    await _run_through(league, "draw_forecast", phase)

    assert await _draws(league, phase) == 1
    assert await _done(league, phase) == 1
    assert f"Phase {phase} Calculation Log** | Round 3 in **Pro** | {TRACK}" in await _said(league)
    assert _events(league)[before:] == []

    await run_queue(league.bot)

    [(kind, new)] = [event for event in _events(league)[before:] if event[0] == "send"]
    assert (await _forecasts(league))[phase] == new


@pytest.mark.parametrize("refused", ["picture refused", "text refused"])
async def test_a_forecast_discord_refuses_stops_the_queue_and_is_tried_again_as_text(
    tmp_path, monkeypatch, refused,
):
    """The forecast refused stops the queue at its post, and nothing is put on the old retry
    queue; Retry posts it as text, with no picture drawn, and records its id. The forecast that
    finally stands notifies Pro's role 801, and no member, as the first would have."""

    league = await _league(tmp_path)
    drawn = AsyncMock(side_effect=lambda *_a, **_k: (
        discord.File(io.BytesIO(b"png"), filename="forecast.png"), (),
    ))
    if refused == "picture refused":
        monkeypatch.setattr(league.bot.image_drawing, "attach_forecast", drawn)
        league.channel(FORECAST).fail_when = lambda _content, kwargs: kwargs.get("file") is not None
    else:
        _refusing(league)

    await _ask(league, 1)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_forecast"
    assert _events(league) == []
    assert await league.rows("SELECT * FROM pending_messages WHERE channel_id = ?", FORECAST) == []

    _accepting(league)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [new] = _ids(_events(league), "send")
    assert league.channel(FORECAST).files == [None]
    assert "Silverstone" in league.texts(FORECAST)[0]
    assert await _forecasts(league) == {1: new}
    if refused == "picture refused":
        assert drawn.await_count == 1
    retried = _sends(league)[-1]
    assert _notified_roles(retried) == {PRO_ROLE}
    assert _notifies_no_member(retried)


def _pictures_due(league: Any, *, valid: bool = True) -> None:
    """Images on, the weather aspect on, and every weather template answering *valid*, with the
    reason "the template file is too small" where it is not."""
    from types import SimpleNamespace

    answer_switch(league.bot.module_service, "images", True)
    league.bot.image_config_service.get_toggles = AsyncMock(return_value={"weather": True})
    report = SimpleNamespace(valid=valid, reason=None if valid else "the template file is too small")
    league.bot.image_validity_service.template_reports = AsyncMock(return_value={
        key: report for key in ("weather_p1_template", "weather_p2_template",
                                "weather_p2_sprint_template", "weather_p3_template",
                                "weather_p3_sprint_template", "weather_mystery_template")
    })


#: What every line of Phase 1's job opens with: the bot, then the change it ran for.
PHASE_1_OPENING = "the bot | drawing the Phase 1 forecast of round 3 in **Pro** | "
#: What every line of a mystery round notice's job opens with, in Phase 1's place.
MYSTERY_OPENING = "the bot | posting the mystery round notice of round 3 in **Pro** | "
#: How a fault in the bot met in drawing a forecast's picture is named in its line: by its kind.
FAULT_IN_THE_BOT = "the bot hit an internal fault"
#: The words the render gives where Inkscape is not installed, which the line keeps.
CONVERTER_ABSENT_WORDS = "Inkscape is not installed on this host."
#: What a forecast's line says puts its picture right where Inkscape is not installed.
CONVERTER_ABSENT_REMEDY = (
    "Inkscape is not installed on the machine running the bot, and the host must install it; "
    "once it has, the next forecast is posted with its picture"
)


@pytest.mark.parametrize("cause, reason, raised", [
    pytest.param(
        "invalid drawing file", "the template file is too small", None, id="invalid drawing file",
    ),
    pytest.param(
        "unreadable switch", FAULT_IN_THE_BOT, "the images switch could not be read",
        id="unreadable switch",
    ),
    pytest.param(
        "unreadable round", FAULT_IN_THE_BOT, "the round could not be read",
        id="unreadable round",
    ),
    pytest.param(
        "drawing fault", FAULT_IN_THE_BOT, "the drawing broke", id="drawing fault",
    ),
    pytest.param(
        "converter absent", CONVERTER_ABSENT_WORDS, None, id="converter absent",
    ),
    pytest.param("round not found", "the round could not be found", None, id="round not found"),
    pytest.param("images off", None, None, id="images off"),
    pytest.param("weather pictures off", None, None, id="weather pictures off"),
    pytest.param(
        "images off, round unreadable", None, None, id="images off, round unreadable",
    ),
    pytest.param(
        "weather pictures off, round unreadable", None, None,
        id="weather pictures off, round unreadable",
    ),
    pytest.param(
        "mystery notice, round not found",
        "⚠️ Weather image — the mystery round notice: the round could not be found", None,
        id="mystery notice, round not found",
    ),
])
async def test_a_forecast_posted_as_text_where_a_picture_was_due_logs_why(
    tmp_path, monkeypatch, cause, reason, raised,
):
    """Phase 1 asked with pictures due, but its picture not drawn: the template file is invalid,
    the images switch cannot be read, the round cannot be read for the picture, the round cannot
    be found for it, or the drawing raises. The text forecast is posted and recorded, and the
    reason is written to the log channel, on a line opening with the bot and the change it ran
    for, then "⚠️ Weather image". With the images module off, or its weather pictures
    off, no picture was due: the text is posted and nothing about a picture is written, even
    where the round could not have been read for one (weather spec [WTH-PST-023];
    criterion 4). Where round 3 is a mystery round, its notice is posted in place of Phase 1
    (weather spec [WTH-MYS-002]), and a picture that cannot find its round names it the
    mystery round notice, never a phase ([WTH-PST-022]; criterion 13).
    A switch or a round that cannot be read, or a drawing that raises,
    is a fault in the bot, and its line names it by its kind alone, never in the exception's
    words. Where Inkscape is not installed, the line keeps the render's words and says that the
    host must install it, and that the next forecast is posted with its picture once it has."""
    from leaguebot.image.models.image_module import Problem, RenderOutcome
    from leaguebot.image.services.aspects import image_weather_post

    mystery = cause.startswith("mystery")
    league = await _league(tmp_path, mystery=mystery)
    _pictures_due(league, valid=cause != "invalid drawing file")
    if cause == "unreadable switch":
        answer_switch(league.bot.module_service, "images", RuntimeError(raised))
    elif cause == "drawing fault":
        monkeypatch.setattr(image_weather_post, "render_forecast",
                            AsyncMock(side_effect=RuntimeError(raised)))
    elif cause == "converter absent":
        league.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
            problem=Problem(kind="CONVERTER_ABSENT", detail=CONVERTER_ABSENT_WORDS),
        ))
    elif cause.endswith("round not found"):
        monkeypatch.setattr(image_weather_post, "build_drawing_for_round",
                            AsyncMock(return_value=None))
    if "round unreadable" in cause or cause == "unreadable round":
        monkeypatch.setattr(image_weather_post, "build_drawing_for_round",
                            AsyncMock(side_effect=RuntimeError("the round could not be read")))
    if cause.startswith("images off"):
        answer_switch(league.bot.module_service, "images", False)
    elif cause.startswith("weather pictures off"):
        league.bot.image_config_service.get_toggles = AsyncMock(return_value={"weather": False})
    before = league.log()

    await _ask(league, 1)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [new] = _ids(_events(league), "send")
    assert league.channel(FORECAST).files == [None]
    assert await _forecasts(league) == {0 if mystery else 1: new}
    written = league.log()[len(before):]
    if reason is None:
        assert "image" not in written.lower() and "picture" not in written.lower()
        assert "could not be read" not in written
    else:
        opening = MYSTERY_OPENING if mystery else PHASE_1_OPENING
        [line] = [line for line in written.splitlines() if reason in line]
        assert line.startswith(f"{opening}⚠️ Weather image — "), line
    if raised is not None:
        assert raised not in written
    if cause == "converter absent":
        assert CONVERTER_ABSENT_REMEDY in written
    if mystery:
        assert [line for line in written.splitlines() if "Weather image" in line] == [
            MYSTERY_OPENING + reason
        ]


#: The detail of the one render notice a drawn forecast comes back with.
FORECAST_NOTICE = "no `weather_icon` image for “Heavy rain”"
#: The detail of the fault a forecast's render fails on.
FORECAST_FAULT = "the template declares no `phase` field"


#: The kinds of fault a stop names in the test below.
REFUSED = "Discord refused or failed a request from the bot"
NOT_RECORDED = "the bot could not read or write its database"
UNREACHED = "Discord could not be reached or did not answer"


async def _stop_the_forecast(league: Any, stopped: str, stopping: bool = True) -> None:
    """While *stopping*, Discord refuses every send in Pro's forecast channel (*stopped*
    "refused"), or the connection drops at each ("dropped"), or each lands and the bot cannot save
    the job that posted it ("not recorded"); otherwise the fault is lifted."""
    if stopped == "not recorded":
        await refuse_the_job(league.db_path, KIND, "post_forecast", stopping)
    elif not stopping:
        _accepting(league)
    elif stopped == "refused":
        _refusing(league)
    else:
        league.channel(FORECAST).send_fails = aiohttp.ServerDisconnectedError()


#: What a case below fails for until a stop speaks of its picture.
_UNKEPT = pytest.mark.xfail(
    strict=True,
    reason="#1178: a stop says nothing of its picture, whose line only a refusal keeps")


@pytest.mark.parametrize("stopped", [
    pytest.param("refused", id="refused by Discord", marks=_UNKEPT),
    pytest.param("dropped", id="connection dropped", marks=_UNKEPT),
    pytest.param("not recorded", id="could not be recorded"),
])
@pytest.mark.parametrize(("outcome", "mystery"), [
    pytest.param("notice", False, id="notice"),
    pytest.param("notice", True, id="notice, a mystery round's"),
    pytest.param("league's fault", False, id="the league's fault", marks=_UNKEPT),
    pytest.param("bot's fault", False, id="the bot's fault", marks=_UNKEPT),
])
async def test_a_stopped_forecast_s_picture_line_reaches_the_log_once_when_it_is_retried(
    tmp_path, monkeypatch, outcome, mystery, stopped,
):
    """Phase 1 of Pro's round 3 is asked with pictures due, round 3 being a mystery round where
    *mystery*, whose notice is then posted in its place. Its picture is drawn with one
    render notice (*outcome* "notice"), or its render fails on a template fault or inside the bot.
    Discord refuses the forecast's post, or the connection drops at it, or it is sent and cannot
    be recorded, and the queue stops at it. The stop notice names the kind of fault; of a picture
    that did not go out it says that a further try posts the text, and nothing of one that did;
    of one that could not be drawn it says why, with what puts it right, and what became of its
    text, in no raw words. The fault is lifted, Retry is pressed
    and the forecast stands once, as text. The notice, or the picture's fault line, opening with the
    bot and the change, then "⚠️ Weather image", reaches the log channel once beside the stop's,
    as it does when the forecast posts at the first try: never lost with the stopped post, and
    never twice. The
    notice's block opens with the bot and the change ("drawing the Phase 1 forecast of round 3 in
    **Pro**"), then "Image render notices — round 3 in **Pro**, phase 1:", and the notice grouped
    beneath "Artwork not supplied by the league", naming its field, with no kind code and no
    template name (issue #635; [IMG-PST-022]); a mystery round's names it the mystery round
    notice, never a phase."""
    from leaguebot.image.models.image_module import Problem, RenderNotice, RenderOutcome
    from leaguebot.image.services.aspects import image_weather_post

    league = await _league(tmp_path, mystery=mystery)
    _pictures_due(league)
    picture = tmp_path / "forecast.png"
    picture.write_bytes(b"\x89PNG")
    template = "weather_mystery_template" if mystery else "weather_p1_template"
    if outcome == "notice":
        league.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
            png_paths=[picture], notices=[RenderNotice(
                image_type=template, notice_kind="ASSET_FALLBACK_USED",
                detail=FORECAST_NOTICE, field_id="weather_icon",
            )]))
    elif outcome == "league's fault":
        league.bot.image_render_service.render = AsyncMock(return_value=RenderOutcome(
            problem=Problem(kind="TEMPLATE_INVALID", detail=FORECAST_FAULT, template_key=template)))
    else:
        monkeypatch.setattr(image_weather_post, "render_forecast",
                            AsyncMock(side_effect=RuntimeError("the drawing broke")))
    await _stop_the_forecast(league, stopped)

    await _ask(league, 1)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_forecast"
    [notice] = [line for line in league.bot.log_channel.sent
                if line.startswith("❌ The queue is stopped at job #")]
    kind, became = {
        "refused": (REFUSED, "the text sent in its place was refused too"),
        "dropped": (UNREACHED, "Discord did not confirm the text sent in its place"),
        "not recorded": (NOT_RECORDED, "the text sent in its place could not be recorded"),
    }[stopped]
    detail, added = {
        "notice": (FORECAST_NOTICE, "" if stopped == "not recorded" else
                   "; it was posting the picture, and a further try posts the text instead"),
        "league's fault": (
            FORECAST_FAULT, rf"; the picture could not be drawn \({re.escape(FORECAST_FAULT)}; "
            rf"correct the [^()`]*template\), and {became}"),
        "bot's fault": (
            FAULT_IN_THE_BOT, rf"; the picture could not be drawn \({FAULT_IN_THE_BOT}; the fault "
            rf"is in the bot, and its detail is in the host's log\), and {became}"),
    }[outcome]
    assert re.search(rf" failed \({kind}{added}\)\. The bot tries again", notice), notice
    assert "the drawing broke" not in notice

    await _stop_the_forecast(league, stopped, False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.channel(FORECAST).files[-1] is None
    assert len(league.channel(FORECAST).messages) == 1
    opening = MYSTERY_OPENING if mystery else PHASE_1_OPENING
    told = [each for each in (await _said(league)).splitlines()
            if detail in each and not each.startswith("❌")]
    assert len(told) == 1, told
    if outcome != "notice":
        assert told[0].startswith(f"{opening}⚠️ Weather image — "), told
    else:
        [block] = [each for each in league.bot.log_channel.sent if FORECAST_NOTICE in each]
        drawn_as = "round 3 in **Pro**, " + ("the mystery round notice" if mystery else "phase 1")
        assert unruled(block).splitlines() == [
            f"{opening}Image render notices — {drawn_as}:",
            "Artwork not supplied by the league",
            f"- `weather_icon` — {FORECAST_NOTICE}",
        ], block
        assert "ASSET_FALLBACK_USED" not in block and template not in block, block


@pytest.mark.parametrize("phase", [1, 2, 3])
async def test_a_forecast_s_picture_is_handed_the_values_composed_from_its_draws(
    tmp_path, monkeypatch, phase,
):
    """Pro's round 3, at Silverstone with a short qualifying then a long race, has its earlier
    phases posted; *phase* is then asked and run through the queue with the picture's drawing
    stood in for. The picture is handed, as values, what the forecast's text is composed from:
    the phase's description, the likelihood of rain Phase 1 drew as text, and from Phase 2 on each
    session's label and drawn weather type in run order, with Phase 3's slots and their summary
    (#287, W288)."""
    from leaguebot.weather.utils.message_builder import (
        format_rain_probability,
        format_session_weather_type,
        format_slot_sequence,
    )

    league = await _league(tmp_path)
    await _posted(league, *range(1, phase))
    drawn = AsyncMock(return_value=(None, ()))
    monkeypatch.setattr(league.bot.image_drawing, "attach_forecast", drawn)

    await _ask(league, phase)
    await run_queue(league.bot)

    values = drawn.await_args.kwargs["values"]
    [first] = await league.rows("SELECT payload FROM phase_results WHERE round_id = ? "
                                "AND phase_number = 1 AND status = 'ACTIVE'", ROUND)
    [own] = await league.rows("SELECT payload FROM phase_results WHERE round_id = ? "
                              "AND phase_number = ? AND status = 'ACTIVE'", ROUND, phase)
    draws = json.loads(own["payload"]).get("session_draws", [])
    assert values.description == {1: "Initial chance of rain", 2: "Initial session forecast",
                                   3: "Final session forecast"}[phase]
    assert values.rain_probability == format_rain_probability(json.loads(first["payload"])["rpc"])
    kinds = {2: "slot", 3: "slot_type"}
    assert [(s.label, s.weather_type, tuple(s.slots), s.summary) for s in values.sessions] == [
        (label, format_session_weather_type(draw[kinds[phase]]),
         tuple(draw.get("slots", ())), format_slot_sequence(draw["slots"]) if phase == 3 else None)
        for label, draw in zip(("Qualifying", "Race"), draws)
    ]
    assert len(values.sessions) == (0 if phase == 1 else 2)


@pytest.mark.parametrize("phase", [2, 3])
async def test_a_phase_posts_before_the_superseded_forecast_is_deleted_by_a_job(tmp_path, phase):
    league = await _league(tmp_path)
    await _posted(league, *range(1, phase))
    earlier = (await _forecasts(league))[phase - 1]
    before = len(_events(league))

    await _ask(league, phase)
    await run_queue(league.bot)

    new, deleted = _ids(_events(league)[before:], "send", "delete")
    assert deleted == earlier
    assert await _forecasts(league) == {phase: new}
    names = [job["name"] for job in await _jobs(league)][-3:]
    assert names == ["draw_forecast", "post_forecast", "delete_forecast"]


async def test_a_superseded_forecast_discord_will_not_delete_stops_the_queue_keeping_its_record(
    tmp_path,
):
    """Phase 1's forecast refuses its deletion when phase 2 supersedes it: the queue stops at the
    delete, phase 1's record kept beside phase 2's; Retry deletes it and drops its record (folded
    defect 7)."""
    league = await _league(tmp_path)
    await _posted(league, 1)
    earlier = (await _forecasts(league))[1]
    message = league.channel(FORECAST).messages[earlier]
    own = message.delete
    message.delete = AsyncMock(side_effect=http_error(discord.Forbidden, status=403,
                                                      text="Missing Permissions"))

    await _ask(league, 2)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "delete_forecast"
    assert earlier in league.channel(FORECAST).messages
    recorded = await _forecasts(league)
    assert recorded[1] == earlier and 2 in recorded

    message.delete = own
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert earlier not in league.channel(FORECAST).messages
    assert list(await _forecasts(league)) == [2]


@pytest.mark.parametrize("before, phase, mystery", [
    pytest.param((), 1, False, id="phase 1"),
    pytest.param((1, 2), 3, False, id="phase 3, superseding phase 2"),
    pytest.param((), 0, True, id="a mystery round's notice"),
])
async def test_an_invalidation_notice_is_deleted_by_a_job_once_the_updated_forecast_is_up(
    tmp_path, before, phase, mystery,
):
    """Round 3 has the notice that its forecasts no longer stand (message 9304) up, from an
    amendment. Its phase 1 is then posted; or, phases 1 and 2 having been posted since with the
    notice left up, its phase 3; or, the round now a mystery round, its mystery round notice. The
    new post goes up first, then the forecast it supersedes is deleted, where there is one, then
    the invalidation notice, each by a `delete_forecast` job of its own, and the new post is all
    that is recorded."""
    league = await _league(tmp_path, mystery=mystery)
    await _posted(league, *before)
    superseded = list((await _forecasts(league)).values())
    await posted_forecast(league, ROUND, 4, 9304)
    seen = len(_events(league))

    await _posted(league, phase or 1)

    new, *deleted = _ids(_events(league)[seen:], "send", *["delete"] * (len(superseded) + 1))
    assert deleted == [*superseded, 9304]
    assert await _forecasts(league) == {phase: new}
    names = [job["name"] for job in await _jobs(league)]
    assert names[-len(deleted) - 1:] == ["post_forecast", *["delete_forecast"] * len(deleted)]


async def test_an_updated_forecast_discord_refuses_leaves_the_invalidation_notice_up(tmp_path):
    """Round 3 has its invalidation notice (message 9304) up, and Discord refuses its phase 1
    forecast: the queue stops at the post, the notice still up with its record. Retried once
    Discord accepts, the forecast is posted and the notice then deleted."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 4, 9304)
    _refusing(league)

    await _ask(league, 1)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_forecast"
    assert _events(league) == []
    assert 9304 in league.channel(FORECAST).messages
    assert await _forecasts(league) == {4: 9304}

    _accepting(league)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    new, deleted = _ids(_events(league), "send", "delete")
    assert deleted == 9304
    assert await _forecasts(league) == {1: new}


async def test_an_invalidation_notice_discord_will_not_delete_stops_the_queue_keeping_its_record(
    tmp_path,
):
    """Round 3 has its invalidation notice (message 9304) up, which Discord refuses to delete once
    its phase 1 forecast is posted: the queue stops at the deletion, the notice and its record
    kept beside the forecast's, and the log channel names the job "deleting the invalidation
    notice of round 3", never a phase. Retried once Discord allows it, the notice and its record
    go."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 4, 9304)
    league.undeletable.add(9304)

    await _ask(league, 1)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "delete_forecast"
    assert 9304 in league.channel(FORECAST).messages
    recorded = await _forecasts(league)
    assert set(recorded) == {1, 4} and recorded[4] == 9304
    assert f"deleting the invalidation notice of round 3 in <#{FORECAST}>" in league.log()
    assert "Phase 4" not in league.log()

    league.undeletable.clear()
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert 9304 not in league.channel(FORECAST).messages
    assert list(await _forecasts(league)) == [1]


async def test_a_stop_after_the_draw_posts_the_forecast_when_the_bot_starts(tmp_path):
    """The bot stops once phase 1 is drawn: started again, the queue posts the forecast, and the
    phase is not drawn twice."""
    league = await _league(tmp_path)
    await _ask(league, 1)
    await _run_through(league, "draw_forecast", 1)
    assert _events(league) == []

    await league.restart()
    await run_queue(league.bot)

    [new] = _ids(_events(league), "send")
    assert await _forecasts(league) == {1: new}
    assert await _draws(league, 1) == 1


async def test_a_forecast_whose_id_could_not_be_saved_removes_the_copy_before_it_posts_again(
    tmp_path,
):
    """The forecast is sent and recording it fails: the queue stops at the post, keeping the copy
    it sent; Retry deletes that copy first, posts once more and records the new id."""
    league = await _league(tmp_path)
    await league.write(
        "CREATE TRIGGER refuse_forecast_row BEFORE INSERT ON forecast_messages "
        "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
    )
    await _ask(league, 1)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_forecast"
    [copy] = _ids(_events(league), "send")

    await league.write("DROP TRIGGER refuse_forecast_row")
    await retry_job(league.bot)

    events = _events(league)
    assert events[:2] == [("send", copy), ("delete", copy)]
    [new] = _ids(events[2:], "send")
    assert list(league.channel(FORECAST).messages) == [new]
    assert await _forecasts(league) == {1: new}


async def test_the_mystery_notice_s_flag_is_saved_with_its_record_and_a_refused_notice_stops_the_queue(
    tmp_path,
):
    """Round 3 is a mystery round, and its phase 1 asked: the notice's record sets its own flag,
    `mystery_notice_given`, and leaves `phase1_done` unset, no forecast having been drawn;
    Discord refusing the notice stops the queue, and Retry posts it, mentioning no role and
    deleting nothing (folded defect 5)."""
    league = await _league(tmp_path, mystery=True)
    _refusing(league)

    await _ask(league, 1)
    await run_queue(league.bot)

    [row] = await league.rows("SELECT mystery_notice_given FROM rounds WHERE id = ?", ROUND)
    assert row["mystery_notice_given"] == 1
    assert await _done(league, 1) == 0
    assert await _draws(league, 1) == 0
    assert (await stopped_job(league.db_path))["name"] == "post_forecast"

    _accepting(league)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [new] = _ids(_events(league), "send")
    assert "<@&" not in league.texts(FORECAST)[0]
    assert await _forecasts(league) == {0: new}


async def test_a_phase_whose_earlier_phase_is_undone_draws_and_posts_the_earlier_first(tmp_path):
    """Phase 3 asked while phase 2 is undone: phase 2 is drawn, posted and supersedes phase 1,
    and only then is phase 3 drawn, posted and supersedes phase 2."""
    league = await _league(tmp_path)
    await _posted(league, 1)
    first = (await _forecasts(league))[1]
    before = len(_events(league))

    await _ask(league, 3)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    second, gone_first, third, gone_second = _ids(_events(league)[before:], "send", "delete",
                                                  "send", "delete")
    assert (gone_first, gone_second) == (first, second)
    assert await _forecasts(league) == {3: third}
    names = [job["name"] for job in await _jobs(league) if job["done_at"]][-7:]
    assert names == ["draw_forecast", "draw_forecast", "post_forecast", "delete_forecast",
                     "draw_forecast", "post_forecast", "delete_forecast"]


@pytest.mark.parametrize("blocking, line", [
    pytest.param("UPDATE rounds SET track_name = 'Nowhere Circuit' WHERE id = ?",
                 "Phase 1 BLOCKED for round 3 in **Pro** (Nowhere Circuit)", id="unknown circuit"),
    pytest.param("UPDATE tracks SET sigma = 0.9 WHERE name = ?",
                 f"Phase 1 BLOCKED for round 3 in **Pro** ({TRACK})", id="impossible distribution"),
    pytest.param("UPDATE rounds SET track_name = NULL WHERE id = ?",
                 "Phase 1 BLOCKED for round 3 in **Pro**: the round names no circuit.",
                 id="no circuit"),
])
async def test_a_blocked_phase_writes_its_line_and_nothing_else(tmp_path, blocking, line):
    """Round 3's circuit is one the bot has no row for, or one whose σ makes the draw impossible,
    or round 3 names no circuit at all: the phase's ⚠️ BLOCKED line, naming the round as a league
    reads it ("round 3 in **Pro**", never its database id) and giving its reason, is written to
    the log channel, nothing is drawn or posted, and the queue goes on (weather spec
    [WTH-DRW-016])."""
    league = await _league(tmp_path)
    await league.write(blocking, TRACK if "tracks" in blocking else ROUND)

    await _ask(league, 1)
    await run_queue(league.bot)

    assert line in await _said(league)
    assert await _draws(league, 1) == 0
    assert await _done(league, 1) == 0
    assert _events(league) == []
    assert await stopped_job(league.db_path) is None


async def test_a_phase_asked_twice_is_drawn_once(tmp_path):
    """Phase 1 asked twice before the queue runs, and again once it has: drawn and posted once."""
    league = await _league(tmp_path)

    await _ask(league, 1)
    await _ask(league, 1)
    await run_queue(league.bot)
    await _ask(league, 1)
    await run_queue(league.bot)

    assert await _draws(league, 1) == 1
    assert len(_events(league)) == 1
    assert await stopped_job(league.db_path) is None


async def test_a_forecast_for_a_division_with_no_forecast_channel_is_drawn_and_its_post_stops_the_queue(
    tmp_path,
):
    """Pro has no forecast channel: phase 1 is drawn and its calculation logged, and the post
    stops the queue naming the command that sets one (A11); set it, Retry: the forecast posted."""
    league = await _league(tmp_path)
    await league.write("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)

    await _ask(league, 1)
    await run_queue(league.bot)

    assert await _draws(league, 1) == 1
    assert "Phase 1 Calculation Log**" in await _said(league)
    assert (await stopped_job(league.db_path))["name"] == "post_forecast"
    assert ("**Pro** has no forecast channel set: set one with `/weather channel`, then press "
            "Retry.") in await _said(league)

    await league.write("UPDATE divisions SET forecast_channel_id = ? WHERE id = ?", FORECAST, PRO)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [new] = _ids(_events(league), "send")
    assert await _forecasts(league) == {1: new}


async def test_a_stopped_forecast_lands_once_the_forecast_channel_is_set_and_retried(tmp_path):
    """Set the channel, then Retry: the remedy the stop notice leads a manager to, end to end.

    Pro's forecast channel is unset, and round 3's phase 1 is drawn and stops the queue at its
    post, its notice naming `/weather channel`. Alex runs `/weather channel` for Pro with channel
    605 and is acknowledged; the queue runs. The setting does not wait behind the stopped
    forecast: it runs past it, saves 605 as Pro's forecast channel and tells Alex the channel was
    set, while the forecast still stops the league's lane. Alex presses Retry: the forecast lands
    once in 605 and is recorded as phase 1's, its draw made once, and nothing stops the queue."""
    from leaguebot.weather.cogs.weather_cog import WeatherCog

    league = await _league(tmp_path)
    await league.write("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)
    await _ask(league, 1)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_forecast"
    assert "`/weather channel`" in await _said(league)

    manager = await run_division_channel_command(
        league, WeatherCog, WeatherCog.channel, "weather channel", FORECAST,
    )
    assert acknowledgement(manager).startswith("⏳ ")
    await run_queue(league.bot)

    assert updated_reply(manager) == (
        f"✅ Weather forecast channel for **Pro** set to <#{FORECAST}>."
    )
    [row] = await league.rows("SELECT forecast_channel_id FROM divisions WHERE id = ?", PRO)
    assert int(row["forecast_channel_id"]) == FORECAST
    assert (await stopped_job(league.db_path))["name"] == "post_forecast", (
        "setting the channel ran the job"
    )
    await retry_job(league.bot)

    [new] = _ids(_events(league), "send")
    assert await _forecasts(league) == {1: new}
    assert await _draws(league, 1) == 1
    assert await stopped_job(league.db_path) is None


async def test_a_phase_whose_race_passed_while_it_waited_is_dropped_at_its_draw(tmp_path):
    """Phase 1 asked, and its turn comes only after round 3's race: nothing drawn or posted (A25)."""
    league = await _league(tmp_path)
    await _ask(league, 1)
    league.clock.advance(days=91)

    await run_queue(league.bot)

    assert await _draws(league, 1) == 0
    assert await _done(league, 1) == 0
    assert _events(league) == []
    assert await stopped_job(league.db_path) is None


async def test_a_forecast_whose_race_passed_while_its_post_stood_stopped_is_dropped(tmp_path):
    """Phase 2 is drawn and its post refused; the queue stays stopped past round 3's race. Retry:
    nothing posted, phase 1's forecast still standing, and phase 2's draw kept (A25)."""
    league = await _league(tmp_path)
    await _posted(league, 1)
    earlier = (await _forecasts(league))[1]
    before = len(_events(league))
    _refusing(league)

    await _ask(league, 2)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_forecast"

    league.clock.advance(days=91)
    _accepting(league)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _events(league)[before:] == []
    assert earlier in league.channel(FORECAST).messages
    assert await _forecasts(league) == {1: earlier}
    assert await _draws(league, 2) == 1
    assert await _done(league, 2) == 1


async def test_a_draw_that_stood_stopped_until_its_race_passed_is_dropped_when_retried(tmp_path):
    """Phase 1 asked, and its draw's save fails, stopping the queue at the draw; the queue stays
    stopped past round 3's race. The fault mended, Retry: nothing drawn or recorded, no
    calculation line written, nothing posted, and the queue goes on (weather spec
    [WTH-DRW-006])."""
    league = await _league(tmp_path)
    await league.write(
        "CREATE TRIGGER refuse_draw BEFORE INSERT ON phase_results "
        "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
    )
    await _ask(league, 1)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "draw_forecast"

    await league.write("DROP TRIGGER refuse_draw")
    league.clock.advance(days=91)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _draws(league, 1) == 0
    assert await _done(league, 1) == 0
    assert "Phase 1 Calculation Log" not in await _said(league)
    assert _events(league) == []


async def test_a_mystery_round_s_phase_1_is_asked_as_its_notice_and_its_later_phases_not_at_all(
    tmp_path,
):
    """Phases 1, 2 and 3 of a mystery round asked: one forecast change, of its notice (phase 0).
    Round 4's phase 2 asked, and the round amended to a mystery round before it runs: dropped,
    nothing drawn or posted."""
    league = await _league(tmp_path, mystery=True)

    for phase in (1, 2, 3):
        await _ask(league, phase)

    asked = [json.loads(row["payload"]) for row in await change_rows(league.db_path)
             if row["kind"] == KIND]
    assert [(each["round_id"], each["phase"]) for each in asked] == [(ROUND, 0)]

    later = round_id(PRO, 4)
    await _ask(league, 2, later)
    await league.write("UPDATE rounds SET format = 'MYSTERY' WHERE id = ?", later)
    await run_queue(league.bot)

    assert await _draws(league, 2, later) == 0
    assert await _forecasts(league, later) == {}
    assert await stopped_job(league.db_path) is None


# ---------------------------------------------------------------------------
# Whom a forecast notifies (#439, slice 6b, folded fault 2)
#
# A forecast names its division's role, and notifies it whether posted as a picture or as text;
# the mystery round's notice names and notifies nobody.
# ---------------------------------------------------------------------------


def _sends(league: Any) -> list[Any]:
    """Every send the forecast channel was asked to make, refused ones included, in order."""
    return list(league.channel(FORECAST).send.await_args_list)


def _notified_roles(send: Any) -> set[int]:
    """The roles a send lets notify: none where it allows no role, every one named in its text
    where it allows them all."""
    mentions = send.kwargs.get("allowed_mentions")
    roles = getattr(mentions, "roles", False)
    if roles is True:
        text = str(send.args[0]) if send.args else str(send.kwargs.get("content", ""))
        return {PRO_ROLE} if f"<@&{PRO_ROLE}>" in text else set()
    return {getattr(role, "id", role) for role in roles} if isinstance(roles, list) else set()


def _notifies_no_member(send: Any) -> bool:
    mentions = send.kwargs.get("allowed_mentions")
    return not getattr(mentions, "users", False) and not getattr(mentions, "everyone", False)


@pytest.mark.parametrize("manner", ["text", "picture"])
@pytest.mark.parametrize("phase", [1, 2, 3])
async def test_a_forecast_notifies_the_division_s_role_as_text_or_as_a_picture(
    tmp_path, monkeypatch, phase, manner,
):
    """Pro's round 3 has its earlier phases posted, and its *phase* forecast is asked and the
    queue run, posted as text with images off, or as a picture where the drawing hands one back.
    As text it names Pro's role 801; as a picture its message says `<@&801>` and nothing else.
    Either way it is sent letting that role notify, and no member and not everyone."""
    league = await _league(tmp_path)
    await _posted(league, *range(1, phase))
    if manner == "picture":
        monkeypatch.setattr(league.bot.image_drawing, "attach_forecast", AsyncMock(
            side_effect=lambda *_a, **_k: (
                discord.File(io.BytesIO(b"png"), filename="forecast.png"), (),
            )))

    await _ask(league, phase)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    send = _sends(league)[-1]
    content = str(send.args[0]) if send.args else str(send.kwargs.get("content", ""))
    if manner == "picture":
        assert send.kwargs.get("file") is not None
        assert content == f"<@&{PRO_ROLE}>"
    else:
        assert send.kwargs.get("file") is None
        assert f"<@&{PRO_ROLE}>" in content
    assert _notified_roles(send) == {PRO_ROLE}
    assert _notifies_no_member(send)


async def test_the_mystery_notice_notifies_nobody(tmp_path):
    """Round 3 is a mystery round and its phase 1 asked: the notice posted in Pro's forecast
    channel names no role and is sent letting no role, no member and not everyone notify."""
    league = await _league(tmp_path, mystery=True)

    await _ask(league, 1)
    await run_queue(league.bot)

    [send] = _sends(league)
    assert "<@&" not in str(send.args[0])
    assert _notified_roles(send) == set()
    assert _notifies_no_member(send)


@pytest.mark.parametrize("phase, payload", [
    (1, {"track": TRACK, "rpc": 40}),
    (2, {"track": TRACK, "session_draws": [{"session_type": "LONG_RACE", "slot": "rain"}]}),
    (3, {"track": TRACK, "session_draws": [{"session_type": "LONG_RACE",
                                            "slots": ["rain", "sunny"]}]}),
])
def test_a_forecast_with_no_division_role_writes_no_mention(phase, payload):
    """A phase's forecast text is composed for a division with no role set: it names the track and
    mentions no role at all, rather than the role `<@&0>`."""
    from leaguebot.weather.utils.message_builder import forecast_text

    text = forecast_text(phase, None, payload)

    assert TRACK in text
    assert "<@&" not in text


# ---------------------------------------------------------------------------
# A forecast too long for one message (#439, slice 6b, folded fault 4)
#
# Every part a forecast is posted in is recorded with it, so a forecast superseded is deleted
# whole, and a part sent before a later part was refused is removed before the next try.
# ---------------------------------------------------------------------------

#: A track name long enough that Phase 2's forecast takes two messages.
LONG_TRACK = TRACK + " " + "x" * 1850


async def _two_part_phase_2(league: Any) -> None:
    """Phase 1 posted, then round 3's track renamed so long that Phase 2's forecast, which names
    it, takes two messages."""
    await _posted(league, 1)
    await league.write("UPDATE rounds SET track_name = ? WHERE id = ?", LONG_TRACK, ROUND)


async def test_a_superseded_forecast_in_two_parts_is_deleted_whole(tmp_path):
    """Round 3's track has a name of some 1,870 characters, so its Phase 2 forecast is posted in
    two messages, and its record keeps both, in order; Phase 3 is then asked. Once Phase 3 is
    posted, both messages of Phase 2 are deleted from Pro's forecast channel, and no record of
    Phase 2 is left."""
    league = await _league(tmp_path)
    await _two_part_phase_2(league)
    before = len(_events(league))
    await _posted(league, 2)
    parts = [mid for kind, mid in _events(league)[before:] if kind == "send"]
    assert len(parts) == 2
    [row] = await league.rows(
        "SELECT message_ids FROM forecast_messages WHERE round_id = ? AND phase_number = 2", ROUND)
    assert json.loads(row["message_ids"]) == parts

    await _posted(league, 3)

    for part in parts:
        assert ("delete", part) in _events(league)
        assert part not in league.channel(FORECAST).messages
    assert 2 not in await _forecasts(league)


@pytest.mark.parametrize("undeletable", [
    pytest.param(False, id="taken down at once"),
    pytest.param(True, id="Discord will not delete it"),
])
async def test_a_forecast_failing_after_its_first_part_removes_it_before_its_next_try(
    tmp_path, undeletable,
):
    """Round 3's Phase 2 forecast takes two messages; Discord accepts the first and refuses the
    second, so the queue stops at the post. The first part is taken down from Pro's forecast
    channel at once or, where Discord will not delete it, by the Retry before it posts. Discord
    accepting again, Retry posts the forecast whole, and the record holds only the messages of the
    new post."""
    league = await _league(tmp_path)
    await _two_part_phase_2(league)
    before = len(_events(league))
    league.channel(FORECAST).fail_when = (
        lambda content, _kwargs: not str(content).startswith(f"<@&{PRO_ROLE}>")
    )
    if undeletable:
        league.channel(FORECAST).message_delete_fails = http_error(text="Discord is down")

    await _ask(league, 2)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_forecast"
    [stray] = [mid for kind, mid in _events(league)[before:] if kind == "send"]
    assert (stray in league.channel(FORECAST).messages) is undeletable

    league.channel(FORECAST).message_delete_fails = None
    league.channel(FORECAST).fail_when = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    after = _events(league)[before:]
    assert ("delete", stray) in after
    removed = after.index(("delete", stray))
    reposted = [mid for kind, mid in after if kind == "send" and mid != stray]
    assert reposted and after.index(("send", reposted[0])) > removed
    assert stray not in league.channel(FORECAST).messages
    [row] = await league.rows(
        "SELECT message_ids FROM forecast_messages WHERE round_id = ? AND phase_number = 2", ROUND)
    assert json.loads(row["message_ids"]) == reposted


# ---------------------------------------------------------------------------
# The deletion of forecasts a day after the round, as jobs
# ---------------------------------------------------------------------------

#: The kind of the clean-up a day after a round.
CLEAN_UP_KIND = "weather.forecast.clean_up"


async def _deletes_of(league: Any, kind: str) -> list[dict[str, Any]]:
    """The `delete_forecast` jobs of every change of *kind*, in order, payloads read back."""
    ids = [row["id"] for row in await change_rows(league.db_path) if row["kind"] == kind]
    jobs = [job for job in await step_rows(league.db_path)
            if job["change_id"] in ids and job["name"] == "delete_forecast"]
    for job in jobs:
        job["payload"] = json.loads(job["payload"] or "{}")
    return jobs


async def _clean_up(league: Any, round_: int = ROUND) -> None:
    """Ask the queue for *round_*'s clean-up, as its timer does a day after the race."""
    from leaguebot.weather.services.forecast_changes import ask_forecast_clean_up

    await ask_forecast_clean_up(league.bot.change_queue, league.db_path, round_)


async def test_a_clean_up_deletes_the_phase_3_forecast_by_a_job_and_a_refusal_stops_the_queue(
    tmp_path,
):
    """Pro's round 3 has its Phase 3 forecast (9303) standing, which Discord refuses to delete:
    the clean-up stops the queue at its `delete_forecast` job, the forecast and its record kept.
    Discord accepting, Retry deletes it and drops its record."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    league.undeletable.add(9303)

    await _clean_up(league)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "delete_forecast"
    assert 9303 in league.channel(FORECAST).messages
    assert await _forecasts(league) == {3: 9303}

    league.undeletable.discard(9303)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("delete", 9303) in _events(league)
    assert await _forecasts(league) == {}
    [job] = await _deletes_of(league, CLEAN_UP_KIND)
    assert job["payload"]["phase"] == 3


@pytest.mark.parametrize("standing", [
    pytest.param((3,), id="phase 3 posted"),
    pytest.param((2,), id="phase 3 never posted"),
    pytest.param((1,), id="phase 2 never posted"),
    pytest.param((1, 2), id="phases 1 and 2 standing"),
    pytest.param((4,), id="the invalidation notice alone"),
])
async def test_a_clean_up_deletes_whichever_phase_is_still_standing(tmp_path, standing):
    """A day after round 3's race, Pro's forecasts still recorded are the ones standing: Phase 3
    in the normal case; Phase 2 where Phase 3 never posted (discarded, or dropped as the race was
    run), Phase 1 where Phase 2 never did either; Phases 1 and 2 both where Phase 3 never posted
    and Phase 2's deletion of Phase 1 was discarded; or the notice that the round's forecasts no
    longer stand (kind 4), no forecast having followed it. The clean-up deletes each by a
    `delete_forecast` job of its own, and no record of any is left."""
    league = await _league(tmp_path)
    messages = [9300 + phase for phase in standing]
    for phase, message in zip(standing, messages):
        await posted_forecast(league, ROUND, phase, message)

    await _clean_up(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    for message in messages:
        assert ("delete", message) in _events(league)
        assert message not in league.channel(FORECAST).messages
    assert await _forecasts(league) == {}
    jobs = await _deletes_of(league, CLEAN_UP_KIND)
    assert sorted(job["payload"]["phase"] for job in jobs) == list(standing)


@pytest.mark.parametrize("standing, named", [
    pytest.param((3,), "the Phase 3 forecast", id="phase 3 posted"),
    pytest.param((2,), "the Phase 2 forecast", id="phase 3 never posted"),
    pytest.param((1, 2), "the Phase 1 and 2 forecasts", id="phases 1 and 2 standing"),
    pytest.param((0, 3), "the mystery round notice and the Phase 3 forecast",
                 id="mystery notice and phase 3 standing"),
    pytest.param((3, 4), "the invalidation notice and the Phase 3 forecast",
                 id="invalidation notice and phase 3 standing"),
])
async def test_a_clean_up_is_named_by_the_phases_it_deletes(tmp_path, standing, named):
    """A day after round 3's race, Pro's clean-up is asked with Phase 3 standing, or Phase 2 alone
    (Phase 3 never posted), or Phases 1 and 2, or Phase 3 beside the notice of the mystery round
    it was until amended, or beside the notice that its earlier forecasts no longer stand, whose
    deletion a league admin discarded. The change is named by what it really deletes, "deleting
    the Phase 2 forecast of round 3 in **Pro** a day after it", the notices as "the mystery round
    notice" and "the invalidation notice", each before any forecast, never by a phase that is not
    standing."""
    league = await _league(tmp_path)
    for phase in standing:
        await posted_forecast(league, ROUND, phase, 9300 + phase)
    await league.write("UPDATE rounds SET format = 'NORMAL' WHERE id = ?", ROUND)

    await _clean_up(league)

    [row] = [row for row in await change_rows(league.db_path) if row["kind"] == CLEAN_UP_KIND]
    assert row["what"] == f"deleting {named} of round 3 in **Pro** a day after it"


async def test_a_clean_up_deletes_a_mystery_round_s_notice_and_keeps_it_given(tmp_path):
    """Round 3 is a mystery round, whose notice (phase 0) was posted in place of its forecasts:
    a day after its race the clean-up deletes the notice by a `delete_forecast` job of its own,
    and drops its record. The round still reads its notice given, so nothing owes it again."""
    league = await _league(tmp_path, mystery=True)
    await _posted(league, 1)
    [notice] = _ids(_events(league), "send")

    await _clean_up(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("delete", notice) in _events(league)
    assert notice not in league.channel(FORECAST).messages
    assert await _forecasts(league) == {}
    [job] = await _deletes_of(league, CLEAN_UP_KIND)
    assert job["payload"]["phase"] == 0
    [row] = await league.rows("SELECT mystery_notice_given FROM rounds WHERE id = ?", ROUND)
    assert row["mystery_notice_given"] == 1


@pytest.mark.parametrize("gone", ["message gone", "row already gone"])
async def test_a_forecast_gone_by_hand_completes_its_delete_and_drops_its_row(tmp_path, gone):
    """Pro's round 3 Phase 3 forecast (9303) is gone before its clean-up's delete runs: deleted
    by hand from the channel, or its record dropped after the clean-up planned the delete. The
    delete job completes without stopping the queue, and no record of it is left."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)

    await _clean_up(league)
    if gone == "message gone":
        del league.channel(FORECAST).messages[9303]
    else:
        await run_queue(league.bot, steps=1)
        await league.write("DELETE FROM forecast_messages WHERE round_id = ?", ROUND)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [job] = await _deletes_of(league, CLEAN_UP_KIND)
    assert job["done_at"]
    assert await _forecasts(league) == {}
    assert ("delete", 9303) not in _events(league)


# ---------------------------------------------------------------------------
# The weather timers ask the change queue
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "timer, round_format, expected",
    [
        ("phase 1", "NORMAL", (KIND, 1)),
        ("phase 2", "NORMAL", (KIND, 2)),
        ("phase 3", "NORMAL", (KIND, 3)),
        ("phase 1", "SPRINT", (KIND, 1)),
        ("phase 2", "SPRINT", (KIND, 2)),
        ("phase 3", "SPRINT", (KIND, 3)),
        ("phase 1", "ENDURANCE", (KIND, 1)),
        ("phase 2", "ENDURANCE", (KIND, 2)),
        ("phase 3", "ENDURANCE", (KIND, 3)),
        ("phase 1 of a mystery round", "MYSTERY", (KIND, 0)),
        ("phase 1 of a round no longer there", "NORMAL", None),
        ("clean-up", "NORMAL", (CLEAN_UP_KIND, None)),
    ],
)
async def test_each_weather_timer_asks_the_queue(tmp_path, timer, round_format, expected):
    """Each callback `timer_callbacks` gives the scheduler, fired for Pro's round 3, puts one
    change on the queue it was handed, and runs nothing: phases 1 to 3 their own forecast,
    whether round 3 is a normal, a sprint or an endurance round, a mystery round's phase 1 the
    notice (phase 0), and the clean-up, a day after the race with the Phase 3 forecast (9303)
    standing, its deletion. Phase 1 fired for round 3 once it is no longer in the database asks
    nothing."""
    from leaguebot.weather.services.forecast_changes import timer_callbacks

    league = await _league(tmp_path)
    await league.write("UPDATE rounds SET format = ? WHERE id = ?", round_format, ROUND)
    if timer == "clean-up":
        await posted_forecast(league, ROUND, 3, 9303)
    if timer == "phase 1 of a round no longer there":
        await _remove_round(league)
    callbacks = timer_callbacks(league.bot.change_queue, league.db_path)

    fire = {
        "phase 1": callbacks.phases[1],
        "phase 2": callbacks.phases[2],
        "phase 3": callbacks.phases[3],
        "phase 1 of a mystery round": callbacks.phases[1],
        "phase 1 of a round no longer there": callbacks.phases[1],
        "clean-up": callbacks.clean_up,
    }[timer]
    await fire(ROUND)

    if expected is None:
        assert await change_rows(league.db_path) == []
        return
    [row] = await change_rows(league.db_path)
    payload = json.loads(row["payload"])
    kind, phase = expected
    assert (row["kind"], payload["round_id"]) == (kind, ROUND)
    if phase is not None:
        assert payload["phase"] == phase
    assert all(not job["done_at"] for job in await step_rows(league.db_path))



async def test_a_mystery_round_s_phases_are_weather_s_to_decide(tmp_path, monkeypatch):
    """Round 3 is a mystery round, and every kind is signed up as the builder signs it up. The
    scheduler's runner fired for `weather_p1`, `weather_p2` and `weather_p3` of round 3, as its
    jobs fire, the scheduler opening no connection of its own: one forecast change is asked, of
    the round's notice (phase 0), and nothing for phases 2 and 3."""
    from types import SimpleNamespace

    from leaguebot.__main__ import register_scheduler_callbacks
    from leaguebot.framework.services.jobs import scheduler as scheduler_service
    from leaguebot.core.services.rounds import round_jobs
    from leaguebot.core.services.test_mode import test_mode_service

    league = await _league(tmp_path, mystery=True)
    service = scheduler_service.SchedulerService(
        league.db_path, str(tmp_path / "jobs.db"), report=AsyncMock()
    )
    # The bot's own advance steps, which the builder signs each kind's step up on beside its
    # timer.
    steps = {"advance_steps": test_mode_service.AdvanceSteps()}
    try:
        register_scheduler_callbacks(SimpleNamespace(
            change_queue=league.bot.change_queue, db_path=league.db_path,
            scheduler_service=service, **steps,
        ))
        monkeypatch.setattr(scheduler_service, "_GLOBAL_SERVICE", service)

        def _refused(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("the scheduler read the league database")

        monkeypatch.setattr(round_jobs, "get_connection", _refused)

        for kind in ("weather_p1", "weather_p2", "weather_p3"):
            await scheduler_service._one_off_timer_job(kind, ROUND)
    finally:
        service._scheduler._jobstores["default"].engine.dispose()

    asked = [json.loads(row["payload"]) for row in await change_rows(league.db_path)
             if row["kind"] == KIND]
    assert [(each["round_id"], each["phase"]) for each in asked] == [(ROUND, 0)]


# ---------------------------------------------------------------------------
# What is no longer due, and how a stopped job is named
# ---------------------------------------------------------------------------


async def _remove_round(league: Any, round_: int = ROUND) -> None:
    """Round *round_* is no longer in the database, its sessions with it."""
    from leaguebot.framework.db.database import get_connection

    async with get_connection(league.db_path) as db:
        await db.execute("PRAGMA foreign_keys = OFF")
        await db.execute("DELETE FROM sessions WHERE round_id = ?", (round_,))
        await db.execute("DELETE FROM rounds WHERE id = ?", (round_,))
        await db.commit()


async def _states(league: Any, kind: str) -> list[str]:
    """The state of every change of *kind*, in the order asked."""
    return [row["state"] for row in await change_rows(league.db_path) if row["kind"] == kind]


#: What makes a round no longer due before its forecast or its clean-up runs.
_GONE_OR_CANCELLED = [
    pytest.param("DELETE", id="round gone"),
    pytest.param("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", id="round cancelled"),
    pytest.param("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", id="division cancelled"),
]


@pytest.mark.parametrize("undone, phase", [
    pytest.param("DELETE", 1, id="round gone"),
    pytest.param("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", 2,
                 id="round cancelled, phase 2"),
    pytest.param("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", 1,
                 id="division cancelled"),
    pytest.param("weather off", 1, id="round called off, weather off"),
    pytest.param("season completed", 1, id="round called off, season completed"),
])
async def test_a_phase_whose_round_is_gone_or_cancelled_before_its_turn_is_dropped(
    tmp_path, undone, phase,
):
    """Phase 1 of round 3 asked, and before its turn the round is gone from the database or Pro
    is cancelled; or Phase 2 asked, and before its turn the round is called off, a called-off
    round keeping its Phase 1 alone (#757); or Phase 1 asked, and before its turn the round is
    called off and then weather switched off, or the season completed (#757): the change is
    dropped at its check, nothing drawn or posted, not even the cancellation note, and the queue
    not stopped."""
    league = await _league(tmp_path)
    await _ask(league, phase)
    if undone == "DELETE":
        await _remove_round(league)
    elif undone in ("weather off", "season completed"):
        await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND)
        if undone == "weather off":
            await league.switch("weather", False)
        else:
            await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED'")
    else:
        await league.write(undone, PRO if "divisions" in undone else ROUND)

    await run_queue(league.bot)

    assert await _states(league, KIND) == ["DROPPED"]
    assert await league.rows("SELECT * FROM phase_results WHERE round_id = ?", ROUND) == []
    assert _events(league) == []
    assert await stopped_job(league.db_path) is None


#: The note a called-off round 3's kept Phase 1 posts in Pro's forecast channel, the round named
#: by its label (#757).
CALLED_OFF_NOTE = (
    "\U0001f4e2 **Round 3 Cancelled: Pro**\n{label} has been cancelled. "
    "No weather forecast will be posted for it."
)


async def _note_given(league: Any) -> int:
    """Weather's mark that round 3's cancellation note has been given."""
    [row] = await league.rows(
        "SELECT cancellation_note_given AS given FROM rounds WHERE id = ?", ROUND)
    return row["given"]


@pytest.mark.parametrize("mystery, label", [
    pytest.param(False, "Round 3 (Silverstone Circuit)", id="normal round"),
    pytest.param(True, "Round 3 (Mystery)", id="mystery round"),
])
async def test_phase_1_due_for_a_called_off_round_posts_the_note_instead_and_draws_nothing(
    tmp_path, mystery, label,
):
    """Pro's round 3, at Silverstone Circuit or a mystery round with no track, is called off with
    no forecast or notice of it up, and its kept Phase 1 timer falls due, asking Phase 1 (a mystery
    round's notice). In place of the forecast or notice, Pro's forecast channel gets the note that
    "Round 3 (Silverstone Circuit)", or "Round 3 (Mystery)", has been cancelled and no weather
    forecast will be posted for it, silently and notifying nobody;
    nothing is drawn, recorded as a forecast or written as a calculation, the note is marked
    given and the queue goes on. The timer asked again, as a restart may, posts nothing more."""
    league = await _league(tmp_path, mystery=mystery)
    if mystery:
        await league.write("UPDATE rounds SET track_name = NULL WHERE id = ?", ROUND)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND)

    await _ask(league, 1)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [send] = _sends(league)
    assert send.args[0] == CALLED_OFF_NOTE.format(label=label)
    assert send.kwargs.get("silent") is True
    assert _notified_roles(send) == set()
    assert _notifies_no_member(send)
    assert await league.rows("SELECT * FROM phase_results WHERE round_id = ?", ROUND) == []
    assert await _forecasts(league) == {}
    assert await _done(league, 1) == 0
    assert "Calculation Log" not in await _said(league)
    assert await _note_given(league) == 1

    await _ask(league, 1)
    await run_queue(league.bot)

    assert len(_sends(league)) == 1


async def test_a_called_off_round_s_note_whose_race_has_passed_is_dropped(tmp_path):
    """Pro's round 3 is called off with no forecast of it up, and the bot is down past its race:
    its kept Phase 1 timer fires late, after the race. Nothing is posted in Pro's forecast
    channel, nothing drawn, and the queue goes on, a note arriving after the race meaning
    nothing."""
    league = await _league(tmp_path)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND)
    league.clock.advance(days=91)

    await _ask(league, 1)
    await run_queue(league.bot)

    assert _events(league) == []
    assert await league.rows("SELECT * FROM phase_results WHERE round_id = ?", ROUND) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("tried_by, minutes, posted", [
    pytest.param("a manager pressing Retry", 70, False, id="a Retry past the race's start"),
    pytest.param("the bot's own next try", 70, False, id="the bot's next try past the race's start"),
    pytest.param("a manager pressing Retry", 30, True, id="a Retry before the race"),
])
async def test_a_called_off_round_s_stopped_note_is_tried_again_only_until_its_race(
    tmp_path, tried_by, minutes, posted,
):
    """Pro's round 3 is called off with no forecast of it up, its race an hour off. Its kept
    Phase 1 timer falls due, Discord refuses the note and the queue stops. *minutes* on, Discord
    would take it and the job is tried again: before the race's start the note is posted and marked
    given; past it nothing is posted, the note is not marked given and the log channel says the
    job was no longer due and was dropped, never that it went through. Either way the queue runs on [WTH-CAN-006]."""
    league = await _league(tmp_path)
    await league.write(
        "UPDATE rounds SET status = 'CANCELLED', scheduled_at = ? WHERE id = ?",
        (league.clock.now + timedelta(hours=1)).astimezone(timezone.utc).isoformat(), ROUND,
    )
    _refusing(league)
    await _ask(league, 1)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "notify_forecast"

    league.clock.advance(minutes=minutes)
    _accepting(league)
    if tried_by == "a manager pressing Retry":
        await retry_job(league.bot)
    else:
        await run_queue(league.bot)

    label = "Round 3 (Silverstone Circuit)"
    assert [send.args[0] for send in _sends(league)[1:]] == (
        [CALLED_OFF_NOTE.format(label=label)] if posted else []
    )
    assert await _note_given(league) == int(posted)
    said = await _said(league)
    assert "cancellation note | NOT POSTED" not in said
    line = "it is no longer due, so it was dropped"
    assert (line in said) is not posted
    assert ("went through" in said) is posted
    assert await stopped_job(league.db_path) is None
    assert await _states(league, KIND) == ["DONE"]


#: How the log channel names round 3's note where it found no forecast channel set, or a league
#: admin discarded it, there being no command to reply to (core spec [COR-CAN-030];
#: #757), naming the command that sets the channel (owner, #757, 2026-12-07).
NOTE_UNSET = "**Pro** — forecast channel: no channel is set; set one with `/weather channel`"
NOTE_DISCARDED = (
    "**Pro** — forecast channel: the notice could not be posted, and a league admin discarded it"
)


@pytest.mark.parametrize("fault", ["no channel set", "discarded"])
async def test_a_called_off_round_s_note_finding_no_channel_or_discarded_is_named_in_the_log_alone(
    tmp_path, fault,
):
    """Pro's round 3 is called off with no forecast of it up, and Pro has no forecast channel set,
    or its forecast channel refuses every post. The kept Phase 1 timer falls due, asking Phase 1,
    and the queue runs; where the note was refused, the queue stops at it and a league admin
    discards it. Nothing is posted or drawn, the log channel names "**Pro** — forecast channel: no
    channel is set; set one with `/weather channel`", or "**Pro** — forecast channel: the notice
    could not be posted, and a league admin discarded it", and the queue goes on."""
    league = await _league(tmp_path)
    await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND)
    if fault == "no channel set":
        await league.write("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)
    else:
        league.channel(FORECAST).send_fails = http_error(discord.Forbidden, status=403,
                                                         text="Missing Access")

    await _ask(league, 1)
    await run_queue(league.bot)
    if fault == "discarded":
        stopped = await stopped_job(league.db_path)
        assert stopped is not None and stopped["name"] == "notify_forecast"
        await discard_job(league.bot)

    assert (NOTE_UNSET if fault == "no channel set" else NOTE_DISCARDED) in await _said(league)
    assert _events(league) == []
    assert await league.rows("SELECT * FROM phase_results WHERE round_id = ?", ROUND) == []
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("undone", ["phase undone", "draw withdrawn"])
async def test_a_forecast_whose_draw_no_longer_stands_while_its_post_stood_stopped_is_dropped(
    tmp_path, undone,
):
    """Phase 1 is drawn and Discord refuses its forecast; while the post stands stopped the
    round's Phase 1 is marked undone, or its draw withdrawn. Retry, Discord accepting: nothing is
    posted, the post job is done as dropped, and the queue goes on."""
    league = await _league(tmp_path)
    _refusing(league)
    await _ask(league, 1)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_forecast"

    if undone == "phase undone":
        await league.write("UPDATE rounds SET phase1_done = 0 WHERE id = ?", ROUND)
    else:
        await league.write("UPDATE phase_results SET status = 'INVALIDATED' WHERE round_id = ?",
                           ROUND)
    _accepting(league)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _events(league) == []
    assert await _forecasts(league) == {}
    [post] = [job for job in await _jobs(league) if job["name"] == "post_forecast"]
    assert post["done_at"]


@pytest.mark.parametrize("mystery, named", [
    pytest.param(False, "drawing the Phase 1 forecast of round 3 in **Pro**", id="phase 1"),
    pytest.param(True, "recording the mystery round notice of round 3 in **Pro**",
                 id="mystery notice"),
])
async def test_a_draw_that_fails_stops_the_queue_naming_what_it_was_drawing(
    tmp_path, mystery, named,
):
    """The save of round 3's Phase 1 draw, or of its mystery notice's record, fails: the queue
    stops at the draw, and the stop line in the log channel names the job by what it draws and
    where."""
    league = await _league(tmp_path, mystery=mystery)
    if mystery:
        await league.write(
            "CREATE TRIGGER refuse_notice BEFORE UPDATE ON rounds "
            "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
        )
    else:
        await league.write(
            "CREATE TRIGGER refuse_draw BEFORE INSERT ON phase_results "
            "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
        )

    await _ask(league, 1)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "draw_forecast"
    assert f": {named} for " in await _said(league)
    assert _events(league) == []


async def test_a_mystery_notice_whose_round_is_amended_away_while_its_record_stood_stopped_is_dropped(
    tmp_path,
):
    """Round 3 is a mystery round, and its notice's record fails, stopping the queue. Meanwhile
    the round is amended to a normal one. Retry: the notice records nothing and posts nothing,
    Phase 1 is left undone, and the queue goes on."""
    league = await _league(tmp_path, mystery=True)
    await league.write(
        "CREATE TRIGGER refuse_notice BEFORE UPDATE ON rounds "
        "BEGIN SELECT RAISE(ABORT, 'the disk is full'); END"
    )
    await _ask(league, 1)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "draw_forecast"

    await league.write("DROP TRIGGER refuse_notice")
    await league.write("UPDATE rounds SET format = 'NORMAL' WHERE id = ?", ROUND)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _done(league, 1) == 0
    assert _events(league) == []
    assert [job["name"] for job in await _jobs(league)] == ["draw_forecast"]


async def test_a_clean_up_whose_planning_fails_stops_the_queue_naming_it(tmp_path, monkeypatch):
    """The clean-up of round 3 cannot read the forecasts it is to delete: the queue stops at its
    first job, which the stop line names as "finding the forecasts to delete", and nothing is
    deleted."""
    from leaguebot.weather.services import forecast_cleanup_service

    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    monkeypatch.setattr(forecast_cleanup_service, "forecast_deletes",
                        AsyncMock(side_effect=RuntimeError("the database is locked")))

    await _clean_up(league)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "plan_forecast_deletes"
    assert ": finding the forecasts to delete for " in await _said(league)
    assert 9303 in league.channel(FORECAST).messages


@pytest.mark.parametrize("undone", [
    *_GONE_OR_CANCELLED,
    pytest.param("weather off", id="weather off"),
])
async def test_a_clean_up_no_longer_due_when_its_turn_comes_is_dropped(tmp_path, undone):
    """Round 3's clean-up is asked with its Phase 3 forecast (9303) standing, and before its turn
    the round is gone, it or Pro is cancelled, or the weather module is switched off: the change
    is dropped at its check, and nothing is deleted."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    await _clean_up(league)
    if undone == "DELETE":
        await _remove_round(league)
    elif undone == "weather off":
        await league.switch("weather", False)
    else:
        await league.write(undone, PRO if "divisions" in undone else ROUND)

    await run_queue(league.bot)

    assert await _states(league, CLEAN_UP_KIND) == ["DROPPED"]
    assert await _deletes_of(league, CLEAN_UP_KIND) == []
    assert ("delete", 9303) not in _events(league)
    assert 9303 in league.channel(FORECAST).messages
    assert await stopped_job(league.db_path) is None


async def test_a_clean_up_deletes_the_forecast_of_a_round_whose_every_session_was_not_held(
    tmp_path,
):
    """Round 3's Phase 3 forecast (9303) stands, and the round then ended cancelled because every
    session of it was entered as not held. Its clean-up, asked a day after the start, is not
    dropped: the queue deletes the forecast and drops its record, as for any round raced
    [WTH-STD-006]. A round called off keeps its forecast, as the test above pins."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    await league.write("UPDATE rounds SET status = 'CANCELLED', not_held = 1 WHERE id = ?", ROUND)

    await _clean_up(league)
    await run_queue(league.bot)

    assert await _states(league, CLEAN_UP_KIND) == ["DONE"]
    assert ("delete", 9303) in _events(league)
    assert 9303 not in league.channel(FORECAST).messages
    assert await _forecasts(league) == {}
    assert await stopped_job(league.db_path) is None


async def test_a_clean_up_for_a_round_that_is_not_there_asks_nothing(tmp_path):
    """The clean-up's timer fires for a round no longer in the database: nothing is asked of the
    queue."""
    league = await _league(tmp_path)

    await _clean_up(league, 999)

    assert await _states(league, CLEAN_UP_KIND) == []


async def test_a_forecast_whose_division_channel_was_unset_is_still_deleted_from_its_own(
    tmp_path,
):
    """Pro's Phase 3 forecast of round 3 (9303) is recorded as posted in Pro's forecast channel,
    and Pro's forecast channel has since been unset: the clean-up deletes it from the channel it
    was posted in, completes, and drops the record."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    await league.write("UPDATE divisions SET forecast_channel_id = NULL WHERE id = ?", PRO)

    await _clean_up(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [job] = await _deletes_of(league, CLEAN_UP_KIND)
    assert job["done_at"]
    assert ("delete", FORECAST, 9303) in league.events
    assert 9303 not in league.channel(FORECAST).messages
    assert await _forecasts(league) == {}


# ---------------------------------------------------------------------------
# Each forecast deleted from the channel it was posted in (#439, slice 6b, folded fault 3)
#
# `/weather channel` moves a division's forecast channel; a forecast posted before the move is
# deleted, when superseded or a day after the race, from the channel it was posted in.
# ---------------------------------------------------------------------------

#: A channel of the league's, standing in for the channel Pro's forecasts are moved to.
MOVED = DIVISIONS[PRO][3].verdicts


async def _move_forecast_channel(league: Any) -> None:
    """Pro's forecast channel moved to MOVED, as `/weather channel` does."""
    await league.write("UPDATE divisions SET forecast_channel_id = ? WHERE id = ?", MOVED, PRO)


async def test_a_forecast_is_deleted_from_the_channel_it_was_posted_in_after_the_channel_moves(
    tmp_path,
):
    """Pro's Phase 1 forecast of round 3 is posted in Pro's forecast channel (605); the forecast
    channel is then moved to 607, and Phase 2 asked. Phase 2 is posted in 607, and the Phase 1
    forecast it supersedes is deleted from 605, where it was posted, leaving 607's forecast alone."""
    league = await _league(tmp_path)
    await _posted(league, 1)
    [first] = _ids(_events(league), "send")
    await _move_forecast_channel(league)

    await _posted(league, 2)

    [second] = [mid for kind, cid, mid in league.events if kind == "send" and cid == MOVED]
    assert ("delete", FORECAST, first) in league.events
    assert first not in league.channel(FORECAST).messages
    assert second in league.channel(MOVED).messages
    assert await _forecasts(league) == {2: second}


async def test_a_forecast_clean_up_after_a_channel_move_deletes_from_the_old_channel(tmp_path):
    """Pro's Phase 3 forecast of round 3 (9303) is recorded as posted in Pro's forecast channel
    (605); the forecast channel is then moved to 607. A day after the race the clean-up deletes
    9303 from 605, completes, and drops the record."""
    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    await _move_forecast_channel(league)

    await _clean_up(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("delete", FORECAST, 9303) in league.events
    assert 9303 not in league.channel(FORECAST).messages
    assert await _forecasts(league) == {}


async def test_a_forecast_s_channel_is_saved_with_its_message(tmp_path):
    """Pro's Phase 1 forecast of round 3 is asked and posted: its record names the message and
    the channel it was posted in, Pro's forecast channel (605)."""
    league = await _league(tmp_path)

    await _posted(league, 1)

    [sent] = _ids(_events(league), "send")
    [row] = await league.rows(
        "SELECT message_id, channel_id FROM forecast_messages WHERE round_id = ?", ROUND)
    assert (int(row["message_id"]), int(row["channel_id"])) == (sent, FORECAST)


# ---------------------------------------------------------------------------
# The jobs run alone: a payload that names no division, a round gone under a post
# ---------------------------------------------------------------------------


def _step_context(league: Any, payload: dict[str, Any]) -> Any:
    """What a forecast job reads of its context: the change's *payload*, none of its own, and the
    member and the change its log lines open with."""
    from types import SimpleNamespace

    return SimpleNamespace(bot=league.bot, db_path=league.db_path, payload=payload,
                           step_payload={}, kept=None, tries=0, steps=(), named="the bot",
                           what="a forecast")


def _steps(league: Any) -> dict[str, Any]:
    from leaguebot.weather.services.forecast_changes import forecast_steps

    return forecast_steps(now=lambda: league.clock.now, drawing=league.bot.image_drawing)


async def test_a_post_whose_round_is_gone_raises_naming_the_round(tmp_path):
    """The post job of round 999's Phase 1, a round not in the database, raises a LookupError
    naming it, and posts nothing."""
    league = await _league(tmp_path)

    with pytest.raises(LookupError, match="round 999 is no longer there"):
        await _steps(league)["post_forecast"].run(
            _step_context(league, {"round_id": 999, "phase": 1}))

    assert _events(league) == []


async def test_a_delete_naming_no_division_finds_the_round_s_and_its_record_forgets_the_forecast(
    tmp_path,
):
    """A delete job of round 3's Phase 3 forecast (9303) that names no division nor message: it
    finds Pro by the round, deletes the forecast, and its record drops Pro's row."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.weather.services.forecast_changes import DELETE_FORECAST

    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    step = _steps(league)[DELETE_FORECAST]
    ctx = _step_context(league, {"round_id": ROUND, "phase": 3})

    with in_a_job():
        result = await step.run(ctx)
    async with get_connection(league.db_path) as db:
        await step.record(db, ctx, result)
        await db.commit()

    assert result.result == {"phase": 3, "message_id": 9303, "channel_id": FORECAST}
    assert ("delete", 9303) in _events(league)
    assert await _forecasts(league) == {}


async def test_a_delete_naming_no_division_for_a_round_that_is_gone_deletes_and_forgets_nothing(
    tmp_path,
):
    """The same delete job for round 999, not in the database: it finds nothing to delete, and its
    record, finding no division, forgets nothing; round 3's forecast stands."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.weather.services.forecast_changes import DELETE_FORECAST

    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 3, 9303)
    step = _steps(league)[DELETE_FORECAST]
    ctx = _step_context(league, {"round_id": 999, "phase": 3})

    result = await step.run(ctx)
    async with get_connection(league.db_path) as db:
        await step.record(db, ctx, result)
        await db.commit()

    assert result.result == {"none": True}
    assert _events(league) == []
    assert await _forecasts(league) == {3: 9303}


@pytest.mark.parametrize("fault", ["server not in the cache", "not a text channel"])
async def test_a_refused_delete_of_a_forecast_in_parts_keeps_every_message(
    tmp_path, monkeypatch, fault,
):
    """Round 3's Phase 2 forecast stands in two messages, 9302 then 9312, the last, which its
    record names. Its delete job fails with Discord refusing 9312 while the league's server is not
    in the bot's cache, or with the forecast channel no longer a text channel. Either way the job
    keeps both messages, in the order posted, each with its link, or by its number and channel
    where there is no server to link; and nothing is deleted."""
    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.weather.services import forecast_changes
    from tests.support.season_league import SERVER_ID

    league = await _league(tmp_path)
    await posted_forecast(league, ROUND, 2, 9312)
    await league.write(
        "UPDATE forecast_messages SET message_ids = '[9302, 9312]' WHERE message_id = 9312")
    if fault == "server not in the cache":
        league.undeletable.add(9312)

        async def _no_server(_bot: Any) -> None:
            return None

        monkeypatch.setattr(forecast_changes, "league_guild", _no_server)
        named = [f"9302 in <#{FORECAST}>", f"9312 in <#{FORECAST}>"]
    else:
        monkeypatch.setattr(league.bot, "get_channel", lambda _id: object())
        channel = f"https://discord.com/channels/{SERVER_ID}/{FORECAST}"
        named = [f"{channel}/9302", f"{channel}/9312"]

    with in_a_job(), pytest.raises(StepFailedOnDiscord) as stopped:
        await _steps(league)[forecast_changes.DELETE_FORECAST].run(
            _step_context(league, {"round_id": ROUND, "phase": 2}))

    kept = stopped.value.result or {}
    assert kept["undeleted"] == ["9302", "9312"]
    assert kept["links"] == named
    assert [event for event in _events(league) if event[0] == "delete"] == []


# ---------------------------------------------------------------------------
# A timer missed while the bot was down, firing beside the restart's own ask
# ---------------------------------------------------------------------------
#
# The round's timers are armed by core's round jobs (`RoundJobs`, #544), over the real scheduler.


def _round_jobs(service: Any, db_path: str) -> Any:
    """Core's round jobs over *service*, built as the builder builds them."""
    from leaguebot.core.services.rounds.round_jobs import RoundJobs

    return RoundJobs(service, db_path)


@pytest.fixture
def scheduler(tmp_path, monkeypatch):
    """Build the real scheduler service on a league's database and a job store of its own, as the
    bot does at its start; it is stopped and its job store closed once the test has run."""
    from leaguebot.framework.services.jobs import scheduler as scheduler_service

    monkeypatch.setattr(scheduler_service, "_GLOBAL_SERVICE", None)
    made: list[Any] = []

    def build(db_path: str) -> Any:
        service = scheduler_service.SchedulerService(
            db_path, str(tmp_path / "jobs.db"), report=AsyncMock()
        )
        made.append(service)
        return service

    yield build
    for service in made:
        try:
            service._scheduler.shutdown(wait=False)
        except Exception:
            pass
        service._scheduler._jobstores["default"].engine.dispose()


def _weather_timers(league: Any, service: Any) -> list[str]:
    """Sign weather's timers up on *service*, each asking the league's queue as the bot's do; gives
    the list each kind is written to as its timer fires."""
    from leaguebot.weather.services.forecast_changes import timer_callbacks

    fired: list[str] = []
    callbacks = timer_callbacks(league.bot.change_queue, league.db_path)

    def recorded(kind: str, handler: Any) -> Any:
        async def fire(key: int) -> None:
            fired.append(kind)
            await handler(key)

        return fire

    for phase, handler in callbacks.phases.items():
        service.register_timer(f"weather_p{phase}", recorded(f"weather_p{phase}", handler))
    service.register_timer("cleanup", recorded("cleanup", callbacks.clean_up))
    return fired


async def _until_fired(fired: list[str], count: int) -> None:
    """Wait, five seconds at most, for *count* timers to have fired, and then a moment more for
    their asks to land."""
    import asyncio

    for _ in range(500):
        if len(fired) >= count:
            break
        await asyncio.sleep(0.01)
    for _ in range(10):
        await asyncio.sleep(0.01)


def _round_3(when: Any) -> Any:
    """Round 3 as the scheduler arms it, its race at *when*."""
    from types import SimpleNamespace

    return SimpleNamespace(id=ROUND, division_id=PRO, round_number=3, scheduled_at=when)


async def test_a_phase_timer_missed_while_down_and_asked_by_the_restart_draws_once(
    tmp_path, scheduler,
):
    """Round 3's race is an hour away, and the bot was down through every one of its horizons
    (5 days, 2 days and 2 hours before), its three phase timers armed and missed by an hour or
    more. The bot comes back: weather's start-up step for missed phases asks for all three, and
    the queue draws and posts them; the three timers, armed with no lateness limit, then fire as
    the scheduler is resumed and ask again. Each phase is drawn once, three forecasts are posted
    in Pro's forecast channel, and the timers' asks put no further forecast change on the queue."""
    from leaguebot.weather.wiring import start_up_steps

    league = await _league(tmp_path)
    race = league.clock.now + timedelta(hours=1)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?", race.isoformat(), ROUND)
    service = scheduler(league.db_path)
    fired = _weather_timers(league, service)
    service.start(paused=True)
    from tests.support.round_jobs import forecast_leads

    _round_jobs(service, league.db_path).arm_leads(
        _round_3(race), forecast_leads(), 3, 1, league.clock.now
    )

    await dict(start_up_steps(league.bot))["missed phases"]()
    await run_queue(league.bot)
    service.resume()
    await _until_fired(fired, 3)
    await run_queue(league.bot)

    assert sorted(fired) == ["weather_p1", "weather_p2", "weather_p3"]
    assert [await _draws(league, phase) for phase in (1, 2, 3)] == [1, 1, 1]
    assert [kind for kind, _ in _events(league)].count("send") == 3
    assert len(await _states(league, KIND)) == 3
    assert await stopped_job(league.db_path) is None


async def test_a_past_dated_forecast_clean_up_armed_again_takes_down_once(tmp_path, scheduler):
    """Round 3 was raced 25 hours ago, and its Phase 3 forecast (9303) still stands: its clean-up
    fell due an hour ago while the bot was down. The bot comes back: weather's start-up step for
    missed clean-ups asks for it, and the queue deletes 9303. The round's clean-up is then armed
    again, past-dated, as the re-arming of a raced round does, and with no lateness limit its
    timer fires at once and asks again. 9303 is deleted once, its record is gone, and the timer's
    ask, finding no forecast recorded, is dropped: the queue holds the one clean-up change."""
    from leaguebot.weather.wiring import start_up_steps

    league = await _league(tmp_path)
    race = league.clock.now - timedelta(hours=25)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?", race.isoformat(), ROUND)
    await posted_forecast(league, ROUND, 3, 9303)
    service = scheduler(league.db_path)
    fired = _weather_timers(league, service)
    service.start(paused=True)

    await dict(start_up_steps(league.bot))["missed forecast clean-ups"]()
    await run_queue(league.bot)
    from tests.support.round_jobs import forecast_leads

    _round_jobs(service, league.db_path).arm_leads(
        _round_3(race), forecast_leads()[-1:], 3, 1, league.clock.now
    )
    service.resume()
    await _until_fired(fired, 1)
    await run_queue(league.bot)

    assert fired == ["cleanup"]
    assert _events(league) == [("delete", 9303)]
    assert await _forecasts(league) == {}
    assert await _states(league, CLEAN_UP_KIND) == ["DONE"]
    assert await stopped_job(league.db_path) is None
