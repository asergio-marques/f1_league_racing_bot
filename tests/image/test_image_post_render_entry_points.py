"""Every post module's render entry point, executed rather than replaced.

Each of the six suites beside this one monkeypatches its module's ``render_png`` /
``render_sheet`` / ``render_forecast`` / ``render_verdict`` before exercising the posting
around it. That is the right shape for testing a *posting*, but it means the render bodies
themselves were never run by anything: two of them referred to names that do not exist —
``template_key`` in ``image_results_post`` and ``LINEUP_TEMPLATE_KEY`` in
``image_lineup_post`` — and raised ``NameError`` on every call for six days, each caught by
a ``try``/``except`` that reported a fault and fell back to text. A league saw a graphic
that never drew and no reason it could act on.

These tests patch nothing inside the module under test. They stand up the two collaborators
a render body reaches — the config reader and the render service — and let the body run, so
that an unresolvable name fails here rather than in a league's channel.

The ``image_type`` each body passes to ``resolve_configured_directories`` is asserted, not
merely its resolvability: a name that exists but names the wrong image type would satisfy
"it did not raise" while still mislabelling every rejected directory in the log.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from tests.support.switches import answer_switch


pytestmark = pytest.mark.asyncio


def _config():
    """An image configuration naming every asset directory a render body may resolve."""
    return SimpleNamespace(
        track_image_directory="resources/defaults/tracks",
        team_image_directory="resources/defaults/teams",
        flag_directory="resources/defaults/flags",
        driver_image_directory="resources/defaults/drivers",
        marker_directory="resources/defaults/markers",
        weather_icon_directory="resources/defaults/weather",
        tyre_directory="resources/defaults/tyres",
        date_format="D_MONTH_YYYY",
        time_format="24H",
        time_zone="UTC",
    )


def _bot_with_decision(tmp_path):
    """A bot whose render service records its call and claims the image was produced.

    ``render_for_posting`` is a mock, so the spec builder handed to it is never invoked —
    the drawing never has to be a real one, and the only code that runs is the render body
    under test.
    """
    from leaguebot.image.services.render.image_render_service import POST_IMAGE, PostingDecision

    png = tmp_path / "drawn.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")

    bot = MagicMock()
    bot.image_config_service.get_config = AsyncMock(return_value=_config())
    bot.image_render_service.render_for_posting = AsyncMock(
        return_value=PostingDecision(action=POST_IMAGE, png_paths=[png])
    )
    answer_switch(bot.module_service, "images", True)
    return bot, png


def _capture_image_type(monkeypatch):
    """Record the ``image_type`` each render body labels its directory resolution with."""
    from leaguebot.image.services.render import image_render_service

    seen: dict[str, object] = {}
    real = image_render_service.resolve_configured_directories

    def _spy(config, pairs, *, image_type="unknown"):
        seen["image_type"] = image_type
        seen["classes"] = [asset_class for asset_class, _column in pairs]
        return real(config, pairs, image_type=image_type)

    monkeypatch.setattr(
        image_render_service, "resolve_configured_directories", _spy
    )
    return seen


# ── The two that were broken ──────────────────────────────────────────────


async def test_the_results_render_body_runs_and_labels_itself_with_its_template(
    tmp_path, monkeypatch
):
    """``render_png`` referred to ``template_key``, a local of ``try_post``, not of itself."""
    from leaguebot.image.models.image_module import PostingOrigin
    from leaguebot.image.models.results_drawing import ResultsDrawing
    from leaguebot.image.services.aspects import image_results_post

    bot, png = _bot_with_decision(tmp_path)
    seen = _capture_image_type(monkeypatch)
    drawing = ResultsDrawing(
        template_key="results_race_template",
        session_name="Feature Race",
        season_number="3",
        division_tier="1",
        division_name="Elite",
        round_number="4",
        race_name="Monaco",
        result_status_label="Final Results",
        penalty_phase_closed=True,
        appeal_phase_closed=True,
    )

    decision = await image_results_post.render_png(
        bot.image_config_service, bot.image_render_service, drawing, PostingOrigin.SCHEDULED
    )

    assert decision.posts_image
    assert decision.png_paths == [png]
    assert seen["image_type"] == "results_race_template"
    assert seen["classes"] == ["team", "flag", "tyre"]
    bot.image_render_service.render_for_posting.assert_awaited_once()
    assert (
        bot.image_render_service.render_for_posting.await_args.args[0]
        == "results_race_template"
    )
    # The **session's** name, not the template's: one template draws four sessions.
    assert (
        bot.image_render_service.render_for_posting.await_args.kwargs["filename_stem"]
        == "season3_division1_round4_feature_race_results"
    )


async def test_the_results_render_body_labels_qualifying_as_qualifying(
    tmp_path, monkeypatch
):
    """The label follows the drawing, so the two results templates cannot be confused."""
    from leaguebot.image.models.image_module import PostingOrigin
    from leaguebot.image.models.results_drawing import ResultsDrawing
    from leaguebot.image.services.aspects import image_results_post

    bot, _png = _bot_with_decision(tmp_path)
    seen = _capture_image_type(monkeypatch)
    drawing = ResultsDrawing(
        template_key="results_qualifying_template",
        session_name="Sprint Qualifying",
        season_number="3",
        division_tier="1",
        division_name="Elite",
        round_number="4",
        race_name="Monaco",
        result_status_label="Final Results",
        penalty_phase_closed=True,
        appeal_phase_closed=True,
    )

    await image_results_post.render_png(
        bot.image_config_service, bot.image_render_service, drawing, PostingOrigin.SCHEDULED
    )

    assert seen["image_type"] == "results_qualifying_template"
    assert (
        bot.image_render_service.render_for_posting.await_args.kwargs["filename_stem"]
        == "season3_division1_round4_sprint_qualifying_results"
    )


# ── The four that were sound, kept honest ─────────────────────────────────


async def test_the_attendance_render_body_runs_and_labels_itself(tmp_path, monkeypatch):
    from leaguebot.image.services.aspects import image_attendance_post

    bot, png = _bot_with_decision(tmp_path)
    seen = _capture_image_type(monkeypatch)

    render = await image_attendance_post.render_sheet(
        bot.image_config_service, bot.image_render_service,
        SimpleNamespace(division_name="Division 1"),
    )

    assert render.draws, render.problem
    assert render.png == png
    assert seen["image_type"] == "attendance_template"


async def test_the_verdict_render_body_runs_and_labels_itself(tmp_path, monkeypatch):
    from leaguebot.image.services.aspects import image_verdict_post

    bot, png = _bot_with_decision(tmp_path)
    seen = _capture_image_type(monkeypatch)

    render = await image_verdict_post.render_verdict(
        bot.image_config_service, bot.image_render_service,
        SimpleNamespace(division_name="Division 1"),
    )

    assert render.draws, render.problem
    assert render.png == png
    assert seen["image_type"] == "verdicts_template"


async def test_the_weather_render_body_runs_and_labels_itself(tmp_path, monkeypatch):
    from leaguebot.image.services.aspects import image_weather_post

    bot, png = _bot_with_decision(tmp_path)
    seen = _capture_image_type(monkeypatch)
    drawing = SimpleNamespace(
        template_key="weather_p2_sprint_template",
        season_number="3",
        division_tier="2",
        division_name="Academy",
        round_number="7",
    )

    render = await image_weather_post.render_forecast(
        bot.image_config_service, bot.image_render_service, drawing
    )

    assert render.draws, render.problem
    assert render.png == png
    assert seen["image_type"] == "weather_p2_sprint_template"
    assert (
        bot.image_render_service.render_for_posting.await_args.kwargs["filename_stem"]
        == "season3_division2_round7_weather_p2_sprint"
    )


async def test_the_rsvp_render_body_runs_and_labels_itself(tmp_path, monkeypatch):
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    bot, png = _bot_with_decision(tmp_path)
    seen = _capture_image_type(monkeypatch)
    report = MagicMock()
    report.valid = True
    bot.image_config_service.get_toggles = AsyncMock(return_value={"rsvp": True})
    bot.image_validity_service.template_reports = AsyncMock(
        return_value={"rsvp_template": report}
    )

    drawing = ImageDrawing(
        bot.module_service, bot.image_config_service, bot.image_validity_service,
        renderer=bot.image_render_service, post_log=AsyncMock(), db_path=bot.db_path,
    )
    attachment, _lines = await drawing.attach_check_in_call(
        division_name="Main",
        round_number=4,
        round_format="STANDARD",
        scheduled_at=datetime(2026, 6, 1, 18, 0, tzinfo=timezone.utc),
        track_name="Silverstone",
        country_name="United Kingdom",
        season_number=3,
        deadline_at=datetime(2026, 5, 31, 18, 0, tzinfo=timezone.utc),
    )

    assert attachment is not None
    assert seen["image_type"] == "rsvp_template"
    assert seen["classes"] == ["track", "flag"]


# ── A fault met in drawing a picture riding on a post ───────────────────


async def _draw_check_in_call(drawing):
    return await drawing.attach_check_in_call(
        division_name="Pro", round_number=4, round_format="NORMAL",
        scheduled_at=datetime(2026, 6, 1, 18, 0, tzinfo=timezone.utc),
        track_name="Silverstone", season_number=3,
    )


async def _draw_sheet(drawing):
    return await drawing.draw_attendance_sheet(
        SimpleNamespace(division_name="Pro"), what="Season 3 Pro — attendance after round 4"
    )


async def _draw_banner(drawing):
    return await drawing.draw_banner(
        SimpleNamespace(division_name="Pro", round_number=4, season_number=3)
    )


@pytest.mark.parametrize(
    "aspect,render,draw,raised,said",
    [
        pytest.param(
            "image_rsvp_post", "render_check_in", _draw_check_in_call,
            RuntimeError("KeyError: 7"), "the bot hit an internal fault",
            id="check_in_call-a_fault_in_the_bot",
        ),
        pytest.param(
            "image_attendance_post", "render_sheet", _draw_sheet,
            RuntimeError("KeyError: 7"), "the bot hit an internal fault",
            id="sheet-a_fault_in_the_bot",
        ),
        pytest.param(
            "image_attendance_post", "render_sheet", _draw_sheet,
            "refused", "round 4 of Pro records no attendance",
            id="sheet-a_refusal",
        ),
        pytest.param(
            "image_verdict_banner_post", "render_banner", _draw_banner,
            RuntimeError("KeyError: 7"), "the bot hit an internal fault",
            id="banner-a_fault_in_the_bot",
        ),
    ],
)
async def test_a_picture_riding_on_a_post_names_a_fault_in_the_bot_by_its_kind(
    monkeypatch, aspect, render, draw, raised, said,
):
    """Pro's round 4 check-in call, its attendance sheet and its verdict banner, each drawn with
    its render raising: the post goes out without its picture, and the one line the drawing hands
    back names a fault in the bot by its kind alone, never in the exception's words, which go to
    the host's log. A refusal the league can put right (the sheet's round recording no
    attendance) keeps its own words."""
    import importlib

    from leaguebot.image.models.attendance_drawing import AttendanceDataError
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    if raised == "refused":
        raised = AttendanceDataError(said)
    module = importlib.import_module(f"leaguebot.image.services.aspects.{aspect}")
    monkeypatch.setattr(module, render, AsyncMock(side_effect=raised))
    bot = MagicMock()
    drawing = ImageDrawing(
        bot.module_service, bot.image_config_service, bot.image_validity_service,
        renderer=bot.image_render_service, post_log=AsyncMock(), db_path="unused.db",
    )
    monkeypatch.setattr(drawing, "aspect_wanted", AsyncMock(return_value=True))

    attachment, lines = await draw(drawing)

    assert attachment is None
    assert len(lines) == 1
    assert lines[0].endswith(f": {said}")
    assert "KeyError" not in lines[0]


# ── Why a picture was not drawn, carried on its line (#1178) ─────────────


async def _draw_forecast(drawing):
    return await drawing.attach_forecast(1, 2, values=SimpleNamespace())


async def _draw_verdict(drawing):
    return await drawing.draw_verdict(
        guild=None, db_path="unused.db", round_id=1, kind=None, season_number=3,
        division_name="Pro", round_number=4, session_label="Feature Race",
        driver_name="Liam Lavoie", driver_discord_id=1, penalty_description="5 seconds",
        description_text="", justification_text="",
    )


async def _draw_results(drawing):
    from leaguebot.image.models.results_drawing import ResultsDrawing

    return await drawing.draw_results(ResultsDrawing(
        template_key="results_race_template", session_name="Feature Race", season_number="3",
        division_tier="1", division_name="Pro", round_number="4", race_name="Monaco",
        result_status_label="Final Results", penalty_phase_closed=True, appeal_phase_closed=True,
    ))


async def _draw_standings(drawing):
    drawn = await drawing.draw_standings(
        {"drivers": SimpleNamespace(
            template_key="standings_drivers_template", season_number=3, division_tier=1,
            division_name="Pro", round_number=4,
        )},
        subject="Pro round 4",
    )
    return drawn.drivers, drawn.lines


_DRAWN = {
    "forecast": _draw_forecast, "check_in_call": _draw_check_in_call, "sheet": _draw_sheet,
    "verdict": _draw_verdict, "banner": _draw_banner, "results": _draw_results,
    "standings": _draw_standings,
}
_NO_ROWS = "the template has no rows"
_INTERNAL = "the bot hit an internal fault"


@pytest.mark.parametrize(("kind", "met", "reason", "source"), [
    *(pytest.param(kind, "render", _NO_ROWS, "LEAGUE", id=f"{kind}-the_league_s")
      for kind in _DRAWN),
    *(pytest.param(kind, "render", _INTERNAL, "BOT", id=f"{kind}-the_bot_s") for kind in _DRAWN),
    # These four hand back a fault that broke the drawing itself as a line too.
    *(pytest.param(kind, "raised", _INTERNAL, "BOT", id=f"{kind}-the_bot_s_and_raised")
      for kind in ("forecast", "check_in_call", "sheet", "banner")),
    # A forecast alone says why its picture is not due.
    pytest.param("forecast", "invalid template", _NO_ROWS, "LEAGUE", id="forecast-not_valid"),
    pytest.param(
        "forecast", "unread switch",
        f"it could not be read whether a picture is due: {_INTERNAL}", "BOT",
        id="forecast-switch_not_read"),
])
@pytest.mark.xfail(
    strict=True, reason="#1178: a picture's fault line does not carry its bare reason")
async def test_a_picture_s_fault_line_carries_its_reason_and_whose_fault_it_is(
    monkeypatch, kind, met, reason, source,
):
    """One picture of Pro's round 4, of each kind that hands its post a line, cannot be drawn:
    for a template with no rows, which is the league's, or for a fault in the bot, whether the
    render reports it or the drawing breaks on it; a forecast's template is also found not valid,
    and its switch unreadable. The line reads as it does in the log channel, ending in the reason,
    and carries that reason bare and whose fault it is, so that a stop notice need not read it out
    of the line. A line of the render's notices, about what was drawn, carries neither."""
    from leaguebot.core.models.fault_source import FaultSource, FaultWords, source_of
    from leaguebot.image.models.image_constants import NOTICE_FONT_SUBSTITUTED
    from leaguebot.image.models.image_module import PROBLEM_DRAWING_FAULT, Problem, RenderNotice
    from leaguebot.image.services.aspects import image_verdict_post, image_weather_post
    from leaguebot.image.services.render.image_drawing import ImageDrawing
    from leaguebot.image.services.render.image_render_service import (
        POST_TEXT_FALLBACK,
        PostingDecision,
    )

    bot = MagicMock()
    bot.image_config_service.get_config = AsyncMock(return_value=_config())
    bot.image_config_service.get_toggles = AsyncMock(return_value={"weather": True})
    answer_switch(bot.module_service, "images", True)
    if met == "unread switch":
        bot.module_service.is_enabled = AsyncMock(side_effect=RuntimeError("KeyError: 7"))
    bot.image_validity_service.template_reports = AsyncMock(return_value={
        "weather_p2_sprint_template": SimpleNamespace(
            valid=met != "invalid template", reason=_NO_ROWS),
    })
    bot.image_render_service.render_for_posting = AsyncMock(
        side_effect=RuntimeError("KeyError: 7") if met == "raised" else None,
        return_value=PostingDecision(
            action=POST_TEXT_FALLBACK,
            problem=Problem(
                kind="MISSING_MANDATORY_FIELD" if source == "LEAGUE" else PROBLEM_DRAWING_FAULT,
                detail=reason),
            notices=[RenderNotice("weather", NOTICE_FONT_SUBSTITUTED, "a font was substituted")],
        ),
    )
    heading = dict(season_number=3, division_tier=1, division_name="Pro", round_number=4)
    monkeypatch.setattr(image_weather_post, "build_drawing_for_round", AsyncMock(
        return_value=SimpleNamespace(
            template_key="weather_p2_sprint_template", is_mystery=False, **heading)))
    monkeypatch.setattr(
        image_verdict_post, "build_drawing", AsyncMock(return_value=SimpleNamespace(**heading)))
    drawing = ImageDrawing(
        bot.module_service, bot.image_config_service, bot.image_validity_service,
        renderer=bot.image_render_service, post_log=AsyncMock(), db_path="unused.db",
    )
    monkeypatch.setattr(drawing, "aspect_wanted", AsyncMock(return_value=True))

    picture, (*notices, line) = await _DRAWN[kind](drawing)

    assert picture is None
    assert line.endswith(f": {reason}") and "KeyError" not in line, line
    assert len(notices) == (1 if met == "render" else 0), notices
    assert not any(isinstance(notice, FaultWords) for notice in notices), notices
    assert getattr(line, "reason", None) == reason
    assert source_of(line) is FaultSource[source]
