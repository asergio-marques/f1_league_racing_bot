"""Unit tests for posting a session's results as a graphic — T026, T027, T041, T042.

The graphic is an alternative output beside the text, never a replacement for it
(Constitution XIV.7). Every test here asserts either that the image path ran, or that the
textual body still runs exactly as it did before 039 where it did not.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from leaguebot.framework.utils.hooks import AwaitedHook
from tests.support.change_queue import in_a_job
from tests.support.switches import answer_switch


pytestmark = pytest.mark.asyncio


async def _seeded(tmp_path, *, result_status="AWAITING_REPORT_VERDICTS", message_id=None):
    """A database holding one season, division, round and session result."""
    from leaguebot.framework.db.database import get_connection, run_migrations
    from leaguebot.results.models.session_result import SessionResult

    db_path = str(tmp_path / "image.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, interaction_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (1, 10, 20, 30)"
        )
        cur = await db.execute(
            "INSERT INTO seasons (start_date, status, season_number) "
            "VALUES ('2026-01-01', 'ACTIVE', 3)"
        )
        season_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO divisions (season_id, name, tier, mention_role_id) "
            "VALUES (?, 'Main', 1, 777)",
            (season_id,),
        )
        division_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO rounds (division_id, round_number, format, status, "
            "scheduled_at) VALUES (?, 5, 'NORMAL', ?, '2026-06-01T18:00:00+00:00')",
            (division_id, result_status),
        )
        round_id = cur.lastrowid
        cur = await db.execute(
            "INSERT INTO session_results (round_id, division_id, session_type, status, "
            "results_message_id) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', ?)",
            (round_id, division_id, message_id),
        )
        session_id = cur.lastrowid
        await db.commit()

    return db_path, SessionResult(
        id=session_id,
        round_id=round_id,
        division_id=division_id,
        session_type="FEATURE_RACE",
        status="ACTIVE",
        config_name=None,
        submitted_by=None,
        submitted_at=None,
        results_message_id=message_id,
    )


def _channel(sent, order=None, previous=None):
    channel = AsyncMock()

    async def send(content=None, **kwargs):
        if order is not None:
            order.append("posted")
        sent.append((content, kwargs))
        message = MagicMock()
        message.id = 4242
        return message

    channel.send = send
    if previous is not None:
        channel.fetch_message = AsyncMock(return_value=previous)
    return channel


def _guild():
    guild = MagicMock()
    guild.id = 1
    guild.get_member.return_value = None
    guild.fetch_member = AsyncMock(side_effect=Exception("not found"))
    guild.get_role.return_value = None
    return guild


def _bot(db_path, *, module=True, toggle=True, valid=True):
    bot = MagicMock()
    bot.db_path = db_path
    answer_switch(bot.module_service, "images", module)
    bot.image_config_service.get_toggles = AsyncMock(return_value={"results": toggle})
    bot.image_validity_service.template_reports = AsyncMock(
        return_value={"results_race_template": MagicMock(valid=valid)}
    )
    bot.output_router.post_log = AsyncMock()
    return bot


def _decision(*, posts=True, rejects=False, png=None, notices=(), problem=None):
    decision = MagicMock()
    decision.posts_image = posts
    decision.rejects = rejects
    decision.png_paths = [png] if png is not None else []
    decision.notices = list(notices)
    decision.problem = problem
    decision.caller_message = MagicMock(return_value="❌ the template is at fault")
    return decision


def _drawing():
    return MagicMock(
        template_key="results_race_template", session_name="Race",
        division_name="Main", round_number="5", season_number="3",
    )


def _image_drawing(bot):
    """The image drawing a session's results are posted with, over *bot*'s services, which the
    tests' switches answer."""
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    return ImageDrawing(
        bot.module_service, bot.image_config_service, bot.image_validity_service,
        renderer=bot.image_render_service, post_log=bot.output_router.post_log,
        db_path=bot.db_path,
    )


# ── The textual path is untouched where the image path does not run ───────


async def test_no_bot_leaves_the_textual_path_exactly_as_it_was(tmp_path):
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []

    with in_a_job():
        await produce_session_results(
            db_path=db_path,
            session_result=session_result,
            driver_rows=[],
            points_map={},
            results_channel=_channel(sent),
            guild=_guild(),
            round_number=5,
            track_name="Monaco",
            label="Provisional Results",
            driver_names_read=AwaitedHook(),
        )

    assert len(sent) == 1
    assert "Provisional Results" in sent[0][0]
    assert "file" not in sent[0][1]


async def test_the_module_being_disabled_leaves_the_text(tmp_path):
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []

    with in_a_job():
        await produce_session_results(
            db_path=db_path,
            session_result=session_result,
            driver_rows=[],
            points_map={},
            results_channel=_channel(sent),
            guild=_guild(),
            round_number=5,
            track_name="Monaco",
            label="Provisional Results",
            drawing=_image_drawing(_bot(db_path, module=False)),
            driver_names_read=AwaitedHook(),
        )

    assert len(sent) == 1 and "file" not in sent[0][1]


async def test_the_aspect_being_off_leaves_the_text(tmp_path):
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []

    with in_a_job():
        await produce_session_results(
            db_path=db_path,
            session_result=session_result,
            driver_rows=[],
            points_map={},
            results_channel=_channel(sent),
            guild=_guild(),
            round_number=5,
            track_name="Monaco",
            label="Provisional Results",
            drawing=_image_drawing(_bot(db_path, toggle=False)),
            driver_names_read=AwaitedHook(),
        )

    assert len(sent) == 1 and "file" not in sent[0][1]


async def test_an_invalid_template_falls_back_to_the_textual_table(tmp_path):
    """An uncommanded posting whose render fails leaves the league its results."""
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []

    with in_a_job():
        await produce_session_results(
            db_path=db_path,
            session_result=session_result,
            driver_rows=[],
            points_map={},
            results_channel=_channel(sent),
            guild=_guild(),
            round_number=5,
            track_name="Monaco",
            label="Provisional Results",
            drawing=_image_drawing(_bot(db_path, valid=False)),
            driver_names_read=AwaitedHook(),
        )

    assert len(sent) == 1
    assert "Provisional Results" in sent[0][0]


# ── The image path, when it does run ──────────────────────────────────────


@pytest.mark.xfail(strict=True, reason="#719: the picture is still posted under its heading and label")
async def test_a_posted_graphic_is_returned_with_the_message_it_replaces(tmp_path):
    """The picture is posted with no message text, and handed back with the message it replaces,
    111, which it leaves standing and the stored id unchanged: the caller's job saves the new id
    and deletes the old message after it. The picture draws the round and the label itself, so
    a heading and label beside it would say it twice."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path, message_id=111)
    sent: list = []
    order: list[str] = []

    png = tmp_path / "results.png"
    png.write_bytes(b"\x89PNG")

    previous = AsyncMock()

    async def delete():
        order.append("deleted")

    previous.delete = delete
    channel = _channel(sent, order=order, previous=previous)

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post,
        "render_png",
        AsyncMock(return_value=_decision(png=png)),
    ):
        with in_a_job():
            posted = await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=channel,
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert posted.new == [4242]
    assert [int(i) for i in posted.old] == [111]
    assert posted.drawn is True
    assert order == ["posted"]

    content, kwargs = sent[0]
    # The picture alone: no heading, no label, no table beside it.
    assert content is None
    assert "file" in kwargs

    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT results_message_id FROM session_results WHERE id = ?",
                (session_result.id,),
            )
        ).fetchone()
    assert row["results_message_id"] == 111


async def test_a_failed_render_leaves_the_previous_message_in_place(tmp_path):
    """The league keeps the results it had rather than losing them to a failed rebuild."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path, message_id=111)
    sent: list = []

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post,
        "render_png",
        AsyncMock(return_value=_decision(posts=False, problem=MagicMock(detail="boom"))),
    ):
        with in_a_job():
            posted = await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    # The textual table went out in its place, handed back with the message it replaces, 111,
    # which still stands and is still the stored id: the caller's job saves the new one.
    assert len(sent) == 1 and "file" not in sent[0][1]
    assert posted.new == [4242]
    assert [int(i) for i in posted.old] == [111]
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT results_message_id FROM session_results WHERE id = ?",
                (session_result.id,),
            )
        ).fetchone()
    assert row["results_message_id"] == 111


# ── Reporting (T041, T042) ────────────────────────────────────────────────


async def test_a_problem_is_reported_naming_the_session(tmp_path):
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []
    bot = _bot(db_path)

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post,
        "render_png",
        AsyncMock(
            return_value=_decision(posts=False, problem=MagicMock(detail="no such field"))
        ),
    ):
        with in_a_job():
            posted = await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(bot),
                driver_names_read=AwaitedHook(),
            )

    # The problem comes back as a line of the job that posts, headed by the toggle's name, and is
    # written to no log from here.
    bot.output_router.post_log.assert_not_awaited()
    [reported] = posted.lines
    assert "Results image" in reported
    assert "Season 3 Main round 5 — Race" in reported
    assert "no such field" in reported
    # And nothing of the sort reached the results channel.
    assert all("no such field" not in (content or "") for content, _ in sent)


async def test_notices_are_reported_when_a_graphic_does_post(tmp_path):
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []
    png = tmp_path / "results.png"
    png.write_bytes(b"\x89PNG")
    bot = _bot(db_path)
    notice = MagicMock(field_id="row_1_driver_flag", notice_kind="OPTIONAL_FIELD_EMPTIED")

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post,
        "render_png",
        AsyncMock(return_value=_decision(png=png, notices=[notice])),
    ):
        with in_a_job():
            posted = await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(bot),
                driver_names_read=AwaitedHook(),
            )

    # The notices come back as a line of the job that posts, once, naming the session.
    [reported] = posted.lines
    assert "Season 3 Main round 5 — Race" in reported and "Field left empty" in reported


# ── The lifecycle: result_status reaches the drawing (T028) ───────────────


@pytest.mark.parametrize(
    "status,penalty_closed,appeal_closed",
    [
        ("AWAITING_REPORT_VERDICTS", False, False),
        ("AWAITING_APPEAL_VERDICTS", True, False),
        ("FINAL", True, True),
    ],
)
async def test_the_rounds_stage_reaches_the_drawing(
    tmp_path, status, penalty_closed, appeal_closed
):
    """The stage is read from the round, so the label drawn and the phase rule agree."""
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path, result_status=status)
    sent: list = []
    png = tmp_path / "results.png"
    png.write_bytes(b"\x89PNG")

    captured: dict = {}

    async def capture(db_path, guild, **kwargs):
        captured.update(kwargs)
        return _drawing()

    with patch.object(results_drawing_composer, "build_drawing", capture), patch.object(
        image_results_post, "render_png", AsyncMock(return_value=_decision(png=png))
    ):
        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Provisional Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert captured["result_status"] == status

    from leaguebot.results.services.publishing.results_drawing_composer import (
        _APPEAL_CLOSED_AT,
        _PENALTY_CLOSED_AT,
    )

    assert (captured["result_status"] in _PENALTY_CLOSED_AT) is penalty_closed
    assert (captured["result_status"] in _APPEAL_CLOSED_AT) is appeal_closed


async def test_the_division_tier_and_season_reach_the_drawing(tmp_path):
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []
    png = tmp_path / "results.png"
    png.write_bytes(b"\x89PNG")
    captured: dict = {}

    async def capture(db_path, guild, **kwargs):
        captured.update(kwargs)
        return _drawing()

    with patch.object(results_drawing_composer, "build_drawing", capture), patch.object(
        image_results_post, "render_png", AsyncMock(return_value=_decision(png=png))
    ):
        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert captured["division_name"] == "Main"
    assert captured["division_tier"] == 1
    assert captured["season_number"] == 3
    assert captured["race_name"] == "Monaco"


async def test_the_stored_fastest_lap_override_reaches_the_drawing(tmp_path):
    """The `FL:` line the session was submitted with is read and handed to the drawing."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE session_results SET fl_driver_override = 4711 WHERE id = ?",
            (session_result.id,),
        )
        await db.commit()
    sent: list = []
    png = tmp_path / "results.png"
    png.write_bytes(b"\x89PNG")
    captured: dict = {}

    async def capture(db_path, guild, **kwargs):
        captured.update(kwargs)
        return _drawing()

    with patch.object(results_drawing_composer, "build_drawing", capture), patch.object(
        image_results_post, "render_png", AsyncMock(return_value=_decision(png=png))
    ):
        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert captured["fastest_lap_override"] == 4711


# ── Failure isolation and the retry path (T043, T046, T047) ───────────────


async def test_a_discord_failure_posting_the_image_falls_back_to_the_text(tmp_path):
    """XIV.7 and FR-042 — a service fault is not a generation fault, and text is what
    gets posted and, if need be, enqueued for retry."""
    import discord

    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    png = tmp_path / "results.png"
    png.write_bytes(b"\x89PNG")

    sent: list = []
    attempts: list[str] = []
    channel = AsyncMock()

    async def send(content=None, **kwargs):
        if "file" in kwargs:
            attempts.append("image")
            raise discord.HTTPException(MagicMock(status=503), "service unavailable")
        attempts.append("text")
        sent.append((content, kwargs))
        message = MagicMock()
        message.id = 4242
        return message

    channel.send = send

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post, "render_png", AsyncMock(return_value=_decision(png=png))
    ):
        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=channel,
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert attempts == ["image", "text"]
    assert len(sent) == 1 and "Final Results" in sent[0][0]


async def test_an_unexpected_fault_in_the_image_path_never_blocks_the_posting(tmp_path):
    """The unit of failure is one graphic (XIV.4): the league still gets its results."""
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []

    from leaguebot.image.services.render.image_drawing import ImageDrawing

    with patch.object(
        ImageDrawing, "draw_results", AsyncMock(side_effect=RuntimeError("something unforeseen"))
    ):
        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert len(sent) == 1
    assert "Final Results" in sent[0][0]
    assert "file" not in sent[0][1]


@pytest.mark.parametrize(
    "raised,fault,source",
    [
        pytest.param(
            "bot", "the bot hit an internal fault", "BOT", id="a_fault_in_the_bot",
        ),
        pytest.param(
            "refused", "no driver sits in seat 7", "LEAGUE", id="a_refusal"),
    ],
)
async def test_a_resolution_fault_is_reported_and_the_text_still_posts(
    tmp_path, raised, fault, source,
):
    """Main's round 5 Final Results, posted in a job, with composing the picture raising: the text
    still posts, and the fault is handed back on the table for the job to say why the text stands.
    A fault in the bot (a `RuntimeError` reading "no name could be resolved") is named by its kind
    alone, never in its own words, and marked as the bot's; a refusal the league can put right (a
    `ResultsDataError`) keeps its own words and is the league's."""
    from leaguebot.core.models.fault_source import FaultSource, source_of
    from leaguebot.image.models.results_drawing import ResultsDataError
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    sent: list = []
    bot = _bot(db_path)
    error = (
        RuntimeError("no name could be resolved") if raised == "bot" else ResultsDataError(fault)
    )

    with patch.object(
        results_drawing_composer,
        "build_drawing",
        AsyncMock(side_effect=error),
    ):
        with in_a_job():
            posted = await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel(sent),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(bot),
                driver_names_read=AwaitedHook(),
            )

    # The fault is on the table for the job to say why the text stands, not logged from here.
    bot.output_router.post_log.assert_not_awaited()
    assert posted.fault == fault
    assert source_of(posted.fault) is FaultSource[source]
    assert "no name could be resolved" not in posted.fault
    assert len(sent) == 1 and "file" not in sent[0][1]


# ── The rendered file does not outlive the posting attempt ────────────────
#
# Both outcomes, because they are the whole point: a transport failure re-posts the
# textual table and never the picture, so a kept file would be a file nothing reads.


def _render_artifact(tmp_path, name="results_race_template.png"):
    """A PNG sitting where `render` puts one, so the ownership guard recognises it."""
    directory = tmp_path / "f1bot_render_results"
    directory.mkdir()
    png = directory / name
    png.write_bytes(b"\x89PNG")
    return png


async def test_the_rendered_file_is_gone_once_the_graphic_has_posted(tmp_path):
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    png = _render_artifact(tmp_path)

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post, "render_png", AsyncMock(return_value=_decision(png=png))
    ):
        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=_channel([]),
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert not png.exists()
    assert not png.parent.exists()


async def test_the_rendered_file_is_gone_when_the_send_fails(tmp_path):
    """The textual table goes to the retry queue; the picture goes nowhere at all."""
    import discord

    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path)
    png = _render_artifact(tmp_path)

    channel = AsyncMock()
    sent: list = []

    async def send(content=None, **kwargs):
        if "file" in kwargs:
            raise discord.HTTPException(MagicMock(status=500), "upload failed")
        sent.append((content, kwargs))
        return MagicMock(id=4242)

    channel.send = send

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post, "render_png", AsyncMock(return_value=_decision(png=png))
    ):
        with in_a_job():
            await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=channel,
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert not png.exists(), "a failed upload must not strand the picture"
    assert sent, "the textual table still posts"


# ---------------------------------------------------------------------------
# Which posting the graphic replaces, and when (#345)
# ---------------------------------------------------------------------------


async def test_the_results_picture_saves_and_deletes_nothing(tmp_path):
    """A session's results stand as a text table of three messages, 111, 112 and 113. Posted
    again as a picture, none of the three is fetched or deleted and nothing is written: the
    picture is handed back naming all three as the posting it replaces, for the caller's jobs to
    delete."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.image.services.aspects import image_results_post
    from leaguebot.results.services.publishing import results_drawing_composer
    from leaguebot.results.services.publishing.results_post_service import produce_session_results

    db_path, session_result = await _seeded(tmp_path, message_id=111)
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE session_results SET results_message_ids = '[111, 112, 113]' WHERE id = ?",
            (session_result.id,),
        )
        await db.commit()

    png = tmp_path / "results.png"
    png.write_bytes(b"\x89PNG")
    channel = _channel([])
    channel.fetch_message = AsyncMock(side_effect=AssertionError("a message was fetched"))
    channel.get_partial_message = MagicMock(side_effect=AssertionError("a message was reached"))

    with patch.object(
        results_drawing_composer, "build_drawing", AsyncMock(return_value=_drawing())
    ), patch.object(
        image_results_post, "render_png", AsyncMock(return_value=_decision(png=png))
    ):
        with in_a_job():
            posted = await produce_session_results(
                db_path=db_path,
                session_result=session_result,
                driver_rows=[],
                points_map={},
                results_channel=channel,
                guild=_guild(),
                round_number=5,
                track_name="Monaco",
                label="Final Results",
                drawing=_image_drawing(_bot(db_path)),
                driver_names_read=AwaitedHook(),
            )

    assert posted.drawn is True and posted.new == [4242]
    assert [int(i) for i in posted.old] == [111, 112, 113]
    async with get_connection(db_path) as db:
        row = await (
            await db.execute(
                "SELECT results_message_id, results_message_ids FROM session_results "
                "WHERE id = ?",
                (session_result.id,),
            )
        ).fetchone()
    assert (row["results_message_id"], row["results_message_ids"]) == (111, "[111, 112, 113]")
