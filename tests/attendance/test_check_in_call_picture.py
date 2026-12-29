"""The check-in call's attachment path.

The picture is added to the call's message and takes the place of nothing in it [IMG-CHK-002]. It is
drawn once, as the call is posted, and a drawing that fails never keeps back the call, nor the
attendance rows it opens [IMG-PST-011].

The picture is static [IMG-PST-004]: drawn once, riding a message edited in place, it would go quietly
wrong if a button press changed what it draws, and nothing would report it.

The one redraw the rule allows (#829, slice 2) is a restyle: a change of the pictures' time zone,
clock format or date format swaps the picture of each standing call that carries one, on the same
message, its embed, its buttons and its answers kept. It is the graphic's second call site, and it
is reached from the image settings, never from a button or the deadline.

Since #439 (slice 6b) the call is posted by its own job on the change queue
(`attendance.check_in.call`), so the call's own cases drive it there: Pro's round 4 of
`ongoing_league`, three days off with no call posted, asked of the queue as its timer asks it,
the check-in graphic stood in for by a double of the image drawing's `attach_check_in_call`.
"""
from __future__ import annotations

import dataclasses
from collections import Counter
from datetime import timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest

from leaguebot.image.services.aspects import image_rsvp_post
from tests.support.change_queue import (
    change_rows,
    discard_job,
    http_error,
    queued_log_lines,
    refuse_the_job,
    retry_job,
    run_queue,
    stopped_job,
)
from tests.support.drawn_notices import linked_section, logged_notices
from tests.support.season_league import (
    CALL_MESSAGES,
    DIVISIONS,
    PRO,
    SeasonLeague,
    attendance_from_the_database,
    ongoing_league,
    round_id,
)
from tests.support.settings_league import last_said, said
from tests.support.switches import answer_switch
from tests.support.teams import reserve_team_has_a_role

CHECK_IN = DIVISIONS[PRO][3].checkin
ROUND_4 = round_id(PRO, 4)
ROUND_3 = round_id(PRO, 3)


# ── What a line names the call ────────────────────────────────────────────


@pytest.mark.parametrize("season_number,named", [
    (3, "check-in call of round 4 in Season 3 **Pro**"),
    (None, "check-in call of round 4 in **Pro**"),
], ids=["season known", "season unknown"])
def test_a_line_names_the_call_by_its_round_season_and_division(season_number, named):
    """Pro's round 4 of season 3 is named by its round, its season and its division [IMG-PST-022];
    where the season's number is unknown, it is left out."""
    assert image_rsvp_post.describe(
        season_number=season_number, division_name="Pro", round_number=4
    ) == named


# ── The drawing never breaks the call ─────────────────────────────────────


async def test_a_render_that_raises_yields_no_attachment_rather_than_an_error():
    """The graphic gates neither the call nor the round's attendance rows. A gate that
    cannot be read answers text: no picture, and no line, since nothing was drawn."""
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    bot = MagicMock()
    answer_switch(bot.module_service, "images", RuntimeError("boom"))
    drawing = ImageDrawing(
        bot.module_service, bot.image_config_service, bot.image_validity_service,
        renderer=bot.image_render_service, post_log=AsyncMock(), db_path="unused.db",
    )

    result = await drawing.attach_check_in_call(
        division_name="Division 1",
        round_number=1,
        round_format="NORMAL",
        scheduled_at=None,
        track_name="Silverstone Circuit",
    )
    assert result == (None, ())


async def test_a_call_whose_switch_nobody_signed_up_for_raises():
    """The images module's switch reader was never signed up (`SwitchNotSignedUp`), and Division
    1's round 1 check-in call at Silverstone is drawn: that is a fault in the bot's assembly, not a
    gate that cannot be read, so it is raised rather than answered as a call without a picture."""
    from leaguebot.framework.services.switches.module_service import SwitchNotSignedUp
    from leaguebot.image.services.render.image_drawing import ImageDrawing

    bot = MagicMock()
    answer_switch(bot.module_service, "images", SwitchNotSignedUp("images"))
    drawing = ImageDrawing(
        bot.module_service, bot.image_config_service, bot.image_validity_service,
        renderer=bot.image_render_service, post_log=AsyncMock(), db_path="unused.db",
    )

    with pytest.raises(SwitchNotSignedUp, match="images"):
        await drawing.attach_check_in_call(
            division_name="Division 1",
            round_number=1,
            round_format="NORMAL",
            scheduled_at=None,
            track_name="Silverstone Circuit",
        )


# ── The call's own job (#439, slice 6b) ───────────────────────────────────


async def _call_league(tmp_path: Any, *, images: bool = True) -> SeasonLeague:
    """Pro's round 4 three days off, its call due and no call posted, the queue attached."""
    league = await ongoing_league(tmp_path, attendance=True, images=images)
    attendance_from_the_database(league)
    when = league.clock.now + timedelta(days=3)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_4)
    return league


def _drawing(league: SeasonLeague, tmp_path: Any, monkeypatch: Any) -> AsyncMock:
    """Stand in for the check-in graphic: each draw is recorded in the league's events and gives
    a picture to attach."""
    picture = tmp_path / "checkin.png"

    async def _attach(*_args: Any, **_kwargs: Any) -> tuple[discord.File | None, tuple[str, ...]]:
        league.events.append(("draw", CHECK_IN, 0))
        picture.write_bytes(b"png")
        return discord.File(str(picture), filename="checkin.png"), ()

    drawing = AsyncMock(side_effect=_attach)
    monkeypatch.setattr(league.bot.image_drawing, "attach_check_in_call", drawing)
    return drawing


async def _post_the_call(league: SeasonLeague) -> list[int]:
    """Ask the queue for round 4's call as its timer does and run it; the ids sent in Pro's
    check-in channel."""
    from leaguebot.attendance.services.check_in.check_in_call import ask_check_in_call
    from leaguebot.framework.models.change import ChangeOrigin

    await ask_check_in_call(league.bot.change_queue, league.db_path, ROUND_4,
                            origin=ChangeOrigin.BOT)
    await run_queue(league.bot)
    return [mid for kind, cid, mid in league.events if kind == "send" and cid == CHECK_IN]


async def _rows_opened(league: SeasonLeague) -> int:
    return len(await league.rows(
        "SELECT 1 FROM driver_round_attendance WHERE round_id = ?", ROUND_4))


async def test_the_generation_has_exactly_two_call_sites_the_post_and_a_restyle(
    tmp_path, monkeypatch,
):
    """Pro's round 4 three days off with no call posted, the check-in picture output on, and
    round 3's call (7001) standing with no picture. The call's job draws the check-in graphic
    once, and the call it posts carries it; `/images config time-zone Europe/Lisbon` then draws
    it once more, for round 4's call, and nothing else draws it."""
    league = await _call_league(tmp_path)
    await _images_from_the_database(league, monkeypatch)
    drawing = _drawing(league, tmp_path, monkeypatch)
    _carries_a_picture(league, CALL_MESSAGES[0], False)

    [posted] = await _post_the_call(league)

    assert drawing.await_count == 1
    assert league.channel(CHECK_IN).files[-1] is not None

    _carries_a_picture(league, posted)
    await _restyle(league)
    await run_queue(league.bot)

    assert drawing.await_count == 2
    assert [each.kwargs["round_number"] for each in drawing.await_args_list] == [4, 4]


async def test_the_one_call_site_is_the_initial_post(tmp_path, monkeypatch):
    """The graphic is drawn before the call is sent, and the send is what posts the call."""
    league = await _call_league(tmp_path)
    _drawing(league, tmp_path, monkeypatch)

    [posted] = await _post_the_call(league)

    assert league.events.index(("draw", CHECK_IN, 0)) < league.events.index(
        ("send", CHECK_IN, posted))


async def test_the_call_is_never_deleted_and_reposted_while_it_stands(tmp_path, monkeypatch):
    """Reposting would orphan the view re-armed against the stored message id: once posted, the
    call stands, nothing deleted in the check-in channel and nothing posted after it."""
    league = await _call_league(tmp_path)
    _drawing(league, tmp_path, monkeypatch)

    [posted] = await _post_the_call(league)

    assert posted in league.channel(CHECK_IN).messages
    assert [event for event in league.events
            if event[0] == "delete" and event[1] == CHECK_IN] == []


async def test_the_attachment_helper_never_raises(tmp_path, monkeypatch):
    """A drawing that raises gates neither the call nor the round's attendance rows: the
    call is posted without a picture, its rows opened, and the queue does not stop."""
    league = await _call_league(tmp_path)
    monkeypatch.setattr(league.bot.image_drawing, "attach_check_in_call",
                        AsyncMock(side_effect=RuntimeError("boom")))

    [_posted] = await _post_the_call(league)

    assert league.channel(CHECK_IN).files[-1] is None
    assert await _rows_opened(league) > 0
    assert await stopped_job(league.db_path) is None


# ── The toggle changes nothing else ───────────────────────────────────────


async def test_the_embed_and_the_view_are_built_before_and_regardless_of_the_graphic(
    tmp_path, monkeypatch,
):
    """With the graphic drawn or images off, the call is composed identically [IMG-PST-011]: the
    same embed, and its buttons, either way."""
    (tmp_path / "drawn").mkdir()
    (tmp_path / "plain").mkdir()
    drawn = await _call_league(tmp_path / "drawn")
    with monkeypatch.context() as drawing_patch:
        _drawing(drawn, tmp_path, drawing_patch)
        await _post_the_call(drawn)
    plain = await _call_league(tmp_path / "plain", images=False)
    # Each league is built at the host's clock to the second; the round's date must be one.
    [round_row] = await drawn.rows("SELECT scheduled_at FROM rounds WHERE id = ?", ROUND_4)
    await plain.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                      round_row["scheduled_at"], ROUND_4)
    await _post_the_call(plain)

    sends = [league.channel(CHECK_IN).send.await_args_list[-1].kwargs for league in (drawn, plain)]
    assert sends[0]["embed"].to_dict() == sends[1]["embed"].to_dict()
    assert all(sent.get("view") is not None for sent in sends)
    assert drawn.channel(CHECK_IN).files[-1] is not None
    assert plain.channel(CHECK_IN).files[-1] is None


@pytest.mark.parametrize("images", [True, False], ids=["graphic drawn", "images off"])
async def test_the_attendance_rows_are_opened_after_the_post_either_way(
    tmp_path, monkeypatch, images,
):
    """The graphic must not extend the post-then-open dependency. Discord refuses the
    call: no rows are opened. Once it takes the call, its rows are."""
    league = await _call_league(tmp_path, images=images)
    if images:
        _drawing(league, tmp_path, monkeypatch)
    league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Permissions")

    assert await _post_the_call(league) == []
    assert await _rows_opened(league) == 0

    league.channel(CHECK_IN).send_fails = None
    league.clock.advance(minutes=1)
    await run_queue(league.bot)

    assert await _rows_opened(league) > 0


# ── The deadline's jobs (#439, slice 6b) ───────────────────────────────────


async def _deadline_league(tmp_path: Any, monkeypatch: Any) -> tuple[SeasonLeague, AsyncMock]:
    """Pro's round 3 an hour off, so its two-hour check-in deadline passed an hour ago, its call
    (7001) standing in Pro's check-in channel and nothing announced, the Reserve team holding a
    role; the check-in graphic stood in for by a double that records each draw."""
    league = await ongoing_league(tmp_path, attendance=True, images=True)
    await reserve_team_has_a_role(league.db_path)
    attendance_from_the_database(league)
    when = league.clock.now + timedelta(hours=1)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_3)
    del league.channel(CHECK_IN).messages[CALL_MESSAGES[2]]
    await league.write("UPDATE rsvp_embed_messages SET distribution_msg_ids = NULL "
                       "WHERE round_id = ?", ROUND_3)
    return league, _drawing(league, tmp_path, monkeypatch)


async def _run_the_deadline(league: SeasonLeague) -> None:
    from leaguebot.attendance.services.check_in.check_in_deadline import ask_check_in_deadline
    from leaguebot.framework.models.change import ChangeOrigin

    await ask_check_in_deadline(league.bot.change_queue, league.db_path, ROUND_3,
                                origin=ChangeOrigin.BOT)
    await run_queue(league.bot)


async def test_the_deadline_s_jobs_never_redraw_the_graphic(tmp_path, monkeypatch):
    """The deadline locks the call by editing it in place. Its jobs draw nothing, and
    the edit that takes the buttons off carries no picture of its own, so the graphic the call
    was posted with rides through untouched."""
    league, drawing = await _deadline_league(tmp_path, monkeypatch)

    await _run_the_deadline(league)

    assert drawing.await_count == 0
    call = league.channel(CHECK_IN).messages[CALL_MESSAGES[0]]
    call.edit.assert_awaited()
    for name in ("file", "files", "attachments"):
        assert name not in call.edit.await_args.kwargs


async def test_the_notices_that_stay_text_carry_no_graphic(tmp_path, monkeypatch):
    """The deadline's announcement, or its notice that no reserves were placed, is text
    [IMG-CHK-018]: posted with no file, and nothing drawn for it."""
    league, drawing = await _deadline_league(tmp_path, monkeypatch)

    await _run_the_deadline(league)

    sent = [mid for kind, cid, mid in league.events if kind == "send" and cid == CHECK_IN]
    assert len(sent) == 1
    assert league.channel(CHECK_IN).files[-1] is None
    assert drawing.await_count == 0


# ── A restyle swaps the picture in place (#829, slice 2) ──────────────────


async def _images_from_the_database(league: SeasonLeague, monkeypatch: Any, *,
                                    check_in_on: bool = True) -> None:
    """The image module configured as `/module enable images` leaves it, every output off but
    the check-in call's, which is *check_in_on*, and read from the database as the bot reads it,
    the rasteriser taken as present."""
    import leaguebot.image.services.render.image_render_service as render
    from tests.support import saves

    monkeypatch.setattr(render, "converter_available", lambda *, use_cache=True: True)
    await saves.create_image_defaults(league.db_path)
    await saves.set_aspect(league.db_path, "rsvp", check_in_on)
    for stubbed in ("get_config", "get_toggles"):
        delattr(league.bot.image_config_service, stubbed)


def _carries_a_picture(league: SeasonLeague, message_id: int, carries: bool = True) -> Any:
    """The call *message_id* in Pro's check-in channel, carrying the picture it was posted with
    where *carries*, and none otherwise; its embed and its buttons as posted."""
    call = league.channel(CHECK_IN).messages[message_id]
    attachment = MagicMock(spec=discord.Attachment)
    attachment.filename = "checkin.png"
    call.attachments = [attachment] if carries else []
    call.embeds = [discord.Embed(title="Round 3 check-in")]
    call.view = MagicMock(name="the call's buttons")
    return call


async def _restyle(league: SeasonLeague) -> Any:
    """`/images config time-zone Europe/Lisbon` run by the admin; the queue is not run."""
    from leaguebot.image.cogs.image_cog import ImageCog
    from tests.support.settings_league import interaction
    from tests.support.undecorate import undecorate

    asked = interaction(league.bot, "images config time-zone")
    await undecorate(ImageCog.config_time_zone)(ImageCog(league.bot), asked, zone="Europe/Lisbon")
    return asked


async def _answers(league: SeasonLeague) -> list[tuple[int, str]]:
    return [(row["driver_profile_id"], row["rsvp_status"]) for row in await league.rows(
        "SELECT driver_profile_id, rsvp_status FROM driver_round_attendance "
        "WHERE round_id = ? ORDER BY driver_profile_id", ROUND_3)]


async def _logged(league: SeasonLeague) -> str:
    return "\n".join([*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)])


async def _restyle_league(tmp_path: Any, monkeypatch: Any, *, check_in_on: bool = True,
                          deadline_run: bool = False) -> tuple[SeasonLeague, AsyncMock, Any]:
    """`ongoing_league` with attendance: Pro's round 3 call standing as message 7001 in Pro's
    check-in channel, Liam having accepted and Marco not yet answered, its deadline run where
    *deadline_run*; the check-in picture output *check_in_on*, every other output off; the
    check-in graphic stood in for by a double that records each draw. Gives the league, the
    double and the call."""
    league = await ongoing_league(tmp_path, attendance=True, images=True)
    attendance_from_the_database(league)
    await _images_from_the_database(league, monkeypatch, check_in_on=check_in_on)
    if deadline_run:
        await league.write("UPDATE rsvp_embed_messages SET deadline_run_at = ? WHERE round_id = ?",
                           league.clock.now.isoformat(), ROUND_3)
    return league, _drawing(league, tmp_path, monkeypatch), _carries_a_picture(
        league, CALL_MESSAGES[0])


@pytest.mark.parametrize("deadline_run", [False, True],
                         ids=["before its deadline", "after its deadline"])
async def test_a_restyle_swaps_the_picture_in_place_keeping_message_embed_and_view(
    tmp_path, monkeypatch, deadline_run,
):
    """Pro's round 3 call standing as message 7001 with its picture, before or after its
    deadline has run, Liam having accepted and Marco not answered, the check-in picture output
    on, and `/images config time-zone Europe/Lisbon` run. Once the queue has run, the graphic is
    drawn once, for Pro's round 3, and message 7001 is edited once with the new picture as its
    only attachment and nothing else: its embed and its buttons are not touched. Nothing is
    sent or deleted in Pro's check-in channel, the call is still recorded as message 7001, the
    answers are as they were, and the queue is not stopped."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch,
                                                  deadline_run=deadline_run)
    buttons = call.view
    answers = await _answers(league)

    await _restyle(league)
    await run_queue(league.bot)

    drawing.assert_awaited_once()
    assert drawing.await_args.kwargs["division_name"] == "Pro"
    assert drawing.await_args.kwargs["round_number"] == 3
    call.edit.assert_awaited_once()
    edited = call.edit.await_args.kwargs
    [picture] = edited["attachments"]
    assert isinstance(picture, discord.File)
    assert picture.filename == "checkin.png"
    for kept in ("content", "embed", "embeds", "view", "file", "files"):
        assert kept not in edited, kept
    assert call.view is buttons
    assert [event for event in league.events
            if event[1] == CHECK_IN and event[0] in ("send", "delete")] == []
    assert CALL_MESSAGES[0] in league.channel(CHECK_IN).messages
    [row] = await league.rows("SELECT message_id FROM rsvp_embed_messages WHERE round_id = ?",
                              ROUND_3)
    assert row["message_id"] == str(CALL_MESSAGES[0])
    assert await _answers(league) == answers
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("case", ["no picture", "check-in output off"])
async def test_a_call_without_a_picture_is_left_alone(tmp_path, monkeypatch, case):
    """Pro's round 3 call standing as message 7001, either posted without a picture while the
    check-in picture output is on, or with its picture while that output is off, and
    `/images config time-zone Europe/Lisbon` run. Once the queue has run, nothing is drawn, the
    call is not edited, Pro's check-in channel sees nothing, no line names the call in the log,
    and the queue is not stopped."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch,
                                                  check_in_on=case == "no picture")
    if case == "no picture":
        call.attachments = []

    await _restyle(league)
    await run_queue(league.bot)

    assert drawing.await_count == 0
    call.edit.assert_not_awaited()
    assert [event for event in league.events if event[1] == CHECK_IN] == []
    assert "round 3" not in await _logged(league)
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("ended", ["COMPLETED", "CANCELLED"])
async def test_a_restyle_leaves_the_call_of_a_season_that_is_over_alone(
    tmp_path, monkeypatch, ended,
):
    """Pro's round 3 call standing as message 7001 with its picture, the check-in picture output
    on, its season completed or cancelled before the call's clean-up, and `/images config
    time-zone Europe/Lisbon` run. Once the queue has run, no redraw was asked, nothing is drawn,
    the call is not edited, and the queue is not stopped."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    await league.write("UPDATE seasons SET status = ?, stage = ?", ended, ended)

    await _restyle(league)
    await run_queue(league.bot)

    assert "core.pictures.dates_restyled" not in [
        row["kind"] for row in await change_rows(league.db_path)]
    assert drawing.await_count == 0
    call.edit.assert_not_awaited()
    assert await stopped_job(league.db_path) is None


async def test_a_swap_already_queued_when_its_season_completes_draws_nothing(
    tmp_path, monkeypatch,
):
    """Pro's round 3 call standing as message 7001 with its picture, `/images config time-zone
    Europe/Lisbon` run and its redraw asked while the season is raced, and the season completed
    before the redraw runs. Once the queue has run, the redraw's change is done, nothing is
    drawn, the call is not edited, no line names the call in the log, and the queue is not
    stopped."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    await _restyle(league)
    for _ in range(10):
        if "core.pictures.dates_restyled" in [
                row["kind"] for row in await change_rows(league.db_path)]:
            break
        await run_queue(league.bot, steps=1)
    else:
        pytest.fail("the restyle asked no redraw")
    assert drawing.await_count == 0

    await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED'")
    await run_queue(league.bot)

    [redraw] = [row for row in await change_rows(league.db_path)
                if row["kind"] == "core.pictures.dates_restyled"]
    assert redraw["state"] == "DONE", dict(redraw)
    assert drawing.await_count == 0
    call.edit.assert_not_awaited()
    assert "round 3" not in await _logged(league)
    assert await stopped_job(league.db_path) is None


async def test_a_failed_redraw_keeps_the_old_picture_and_writes_a_log_line(tmp_path, monkeypatch):
    """Pro's round 3 call standing as message 7001 with its picture, the check-in picture output
    on, the drawing giving no picture, and `/images config time-zone Europe/Lisbon` run. Once
    the queue has run, the call is not edited, so its old picture stands; Pro's check-in channel
    sees nothing sent or deleted; a line in the log names the call, Pro's round 3; and the queue
    is not stopped."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    drawing.side_effect = None
    drawing.return_value = (None, ())

    await _restyle(league)
    await run_queue(league.bot)

    drawing.assert_awaited_once()
    call.edit.assert_not_awaited()
    assert [event for event in league.events if event[1] == CHECK_IN] == []
    logged = await _logged(league)
    assert "check-in call of round 3" in logged and "Pro" in logged, logged
    assert await stopped_job(league.db_path) is None


#: What a stop says of a redrawn picture that Discord did not take.
_DRAWN_AGAIN = "it was posting the picture, and a further try draws it again"


@pytest.mark.parametrize(("refused", "failed"), [
    pytest.param(
        "the edit", f"Discord refused or failed a request from the bot; {_DRAWN_AGAIN}",
        id="the edit"),
    pytest.param(
        "the connection", f"Discord could not be reached or did not answer; {_DRAWN_AGAIN}",
        id="the connection"),
    pytest.param("the fetch", "Discord refused or failed a request from the bot", id="the fetch"),
])
async def test_a_swap_discord_refuses_stops_the_lane_and_keeps_the_old_picture(
    tmp_path, monkeypatch, refused, failed,
):
    """Pro's round 3 call standing as message 7001 with its picture, the check-in picture output
    on, and Discord refusing (403 Missing Permissions) either the edit of message 7001 or the
    fetch of it, or the connection dropping at the edit; `/images config time-zone Europe/Lisbon` is run. Once the queue has run, the
    call still carries its old picture, its embed and its buttons, Pro's check-in channel sees
    nothing sent or deleted, and the league's queue is stopped at the swap, its stop notice
    naming the job "drawing the picture of the check-in call of round 3 in **Pro** again for
    Drawing the standing pictures again" and the kind of fault, and saying that a further try draws
    the picture again where it was the picture that did not go out. A
    league admin presses Discard: the queue goes on, the call still carries its old picture, and
    the discard's own line is the only line written."""
    league, _drawing_double, call = await _restyle_league(tmp_path, monkeypatch)
    picture, embeds, buttons = list(call.attachments), list(call.embeds), call.view
    refusal = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    if refused == "the edit":
        call.edit.side_effect = refusal
    elif refused == "the connection":
        call.edit.side_effect = aiohttp.ServerDisconnectedError()
    else:
        league.channel(CHECK_IN).fetch_message.side_effect = refusal

    await _restyle(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "swap_check_in_picture", job
    named = ("drawing the picture of the check-in call of round 3 in **Pro** again for "
             "Drawing the standing pictures again")
    [notice] = [line for line in league.bot.log_channel.sent
                if "The queue is stopped at job #" in line]
    assert named in notice and f" failed ({failed}). The bot tries again" in notice, notice
    for kept in (call, league.channel(CHECK_IN).messages[CALL_MESSAGES[0]]):
        assert kept.attachments == picture
        assert kept.embeds == embeds
        assert kept.view is buttons
    assert [event for event in league.events
            if event[1] == CHECK_IN and event[0] in ("send", "delete")] == []

    before = Counter([*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)])
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert call.attachments == picture
    after = Counter([*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)])
    written = list((after - before).elements())
    assert len(written) == 1 and "| Discard job #" in written[0], written


def _drawn_by_the_image_module(league: SeasonLeague, tmp_path: Any, drawing: AsyncMock,
                               outcome: str) -> None:
    """The double *drawing* hands each draw on to the image module, whose render comes back drawn
    with one notice (*outcome* "notice") or failed on a template fault ("fault")."""
    from tests.attendance.test_check_in_call_graphic_fault import _draw_with

    drawer = league.bot.image_drawing

    async def _attach(*args: Any, **kwargs: Any) -> Any:
        (tmp_path / "checkin.png").write_bytes(b"\x89PNG")
        return await type(drawer).attach_check_in_call(drawer, *args, **kwargs)

    _draw_with(league, tmp_path, outcome)
    drawing.side_effect = _attach


@pytest.mark.parametrize(("fault", "why"), [
    ("the league's", ("(the template declares no `round_number` field; correct the ",
                      "template)")),
    ("the bot's", ("(the bot hit an internal fault; ",
                   "the fault is in the bot, and its detail is in the host's log)")),
])
async def test_a_failed_redraw_that_is_not_saved_stops_saying_why_with_no_word_of_a_text(
    tmp_path, monkeypatch, fault, why,
):
    """Pro's round 3 call standing with its picture, and `/images config time-zone Europe/Lisbon`
    run. The picture cannot be drawn again, for a fault in its template or in the bot, and the bot
    cannot save that: the queue stops. The stop notice says why there is no new picture, with
    what puts it right, and nothing of a text, as none stands in for it; it shows no raw error.
    The call is not edited and its old picture stands."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    picture = list(call.attachments)
    if fault == "the league's":
        _drawn_by_the_image_module(league, tmp_path, drawing, "fault")
    else:
        drawing.side_effect = RuntimeError("KeyError: 7")
    await refuse_the_job(league.db_path, "core.pictures.dates_restyled",
                         "swap_check_in_picture", True)

    await _restyle(league)
    await run_queue(league.bot)

    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "swap_check_in_picture", job
    [notice] = [line for line in league.bot.log_channel.sent
                if "The queue is stopped at job #" in line]
    begins, ends = why
    assert (" failed (the bot could not read or write its database; the picture could not be drawn "
            f"{begins}") in notice, notice
    assert f"{ends}). The bot tries again" in notice, notice
    assert "KeyError" not in notice and "text" not in notice, notice
    call.edit.assert_not_awaited()
    assert call.attachments == picture


async def test_an_unsaved_failed_redraw_whose_season_then_ends_gives_its_reason_no_second_time(
    tmp_path, monkeypatch,
):
    """Pro's round 3 call standing with its picture, and `/images config time-zone Europe/Lisbon`
    run. The picture cannot be drawn again, for a fault in the bot, and the bot cannot save that:
    the queue stops, its notice giving the reason. The season is completed and Retry pressed. The
    queue goes on, the call is not edited, and the log channel holds the reason once, in the stop
    notice."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    drawing.side_effect = RuntimeError("KeyError: 7")
    await refuse_the_job(league.db_path, "core.pictures.dates_restyled",
                         "swap_check_in_picture", True)
    await _restyle(league)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path, "league") is not None

    await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED'")
    await refuse_the_job(league.db_path, "core.pictures.dates_restyled",
                         "swap_check_in_picture", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    call.edit.assert_not_awaited()
    logged = await _logged(league)
    assert logged.count("the bot hit an internal fault") == 1, logged


@pytest.mark.parametrize("gone", ["its call is gone", "its picture is gone"])
async def test_an_unsaved_failed_redraw_whose_picture_then_goes_is_not_said_to_stand(
    tmp_path, monkeypatch, gone,
):
    """Pro's round 3 call standing with its picture, and `/images config time-zone Europe/Lisbon`
    run. The picture cannot be drawn again and the bot cannot save that: the queue stops. The
    call is deleted, or its picture removed, and Retry pressed. The queue goes on, and no line in
    the log channel says that the old picture stands."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    drawing.side_effect = RuntimeError("KeyError: 7")
    await refuse_the_job(league.db_path, "core.pictures.dates_restyled",
                         "swap_check_in_picture", True)
    await _restyle(league)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path, "league") is not None

    if gone == "its call is gone":
        league.channel(CHECK_IN).fetch_message.side_effect = http_error(
            discord.NotFound, status=404, text="Unknown Message")
    else:
        call.attachments = []
    await refuse_the_job(league.db_path, "core.pictures.dates_restyled",
                         "swap_check_in_picture", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    logged = await _logged(league)
    assert "The old picture stands" not in logged, logged


@pytest.mark.parametrize("stopped", ["refused", "dropped", "not recorded"])
async def test_a_stopped_redraw_is_drawn_again_by_a_retry_which_tells_the_new_picture_s_notice(
    tmp_path, monkeypatch, stopped,
):
    """Pro's round 3 call standing with its picture, and `/images config time-zone Europe/Lisbon`
    run. The picture is drawn again with one notice, and Discord refuses the edit, or the
    connection drops at it, or the call is edited and the bot cannot record that: the queue stops
    at the swap, its stop notice saying nothing of a picture that did go out. The fault is lifted
    and Retry pressed. The picture is drawn a second time, with another notice, and the call is
    edited with it. The queue goes on, nothing is sent or deleted in Pro's check-in channel, and
    the log channel holds the second picture's notice once, in a block naming the call, and the
    first picture's not at all."""
    from leaguebot.image.models.image_module import RenderNotice, RenderOutcome

    details = ("no `flag` image for “Silverstone”", "no `flag` image for “Monza”")
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    _drawn_by_the_image_module(league, tmp_path, drawing, "notice")
    league.bot.image_render_service.render = AsyncMock(side_effect=[
        RenderOutcome(png_paths=[tmp_path / "checkin.png"], notices=[RenderNotice(
            image_type="rsvp_template", notice_kind="ASSET_FALLBACK_USED",
            detail=detail, field_id="flag",
        )])
        for detail in details
    ])

    async def _stop(stopping: bool) -> None:
        if stopped == "not recorded":
            await refuse_the_job(league.db_path, "core.pictures.dates_restyled",
                                 "swap_check_in_picture", stopping)
            return
        fault = (aiohttp.ServerDisconnectedError() if stopped == "dropped" else
                 http_error(discord.Forbidden, status=403, text="Missing Permissions"))
        call.edit.side_effect = fault if stopping else None

    await _stop(True)
    await _restyle(league)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "swap_check_in_picture", job
    if stopped == "not recorded":
        [notice] = [line for line in league.bot.log_channel.sent
                    if "The queue is stopped at job #" in line]
        assert (" failed (the bot could not read or write its database). The bot tries again"
                ) in notice, notice
    await _stop(False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert drawing.await_count == 2
    assert call.edit.await_count == 2
    [picture] = call.edit.await_args.kwargs["attachments"]
    assert isinstance(picture, discord.File)
    assert [event for event in league.events
            if event[1] == CHECK_IN and event[0] in ("send", "delete")] == []
    first, second = details
    logged = await _logged(league)
    assert (logged.count(first), logged.count(second)) == (0, 1), logged
    [told] = [line for line in [*league.bot.log_channel.sent,
                                *await queued_log_lines(league.db_path)] if second in line]
    assert " | Image render notices — " in told, told
    assert "check-in call of round 3 in Season 3 **Pro**" in told, told


def _reply_gained_the_notices(league: SeasonLeague, asked: Any) -> None:
    """The reply to the time zone's change says at first what it says today, and then the same
    with, after a blank line, the "Image notices" section naming round 3's call of Pro alone,
    linked to the log message holding its notice and with it beneath."""
    notices = logged_notices(league.bot.log_channel)
    assert list(notices) == ["check-in call of round 3 in Season 3 **Pro**"], notices
    _on_the_queue, words, *noted = said(asked)
    assert words.startswith("✅ Time zone set to `Europe/Lisbon`."), words
    assert noted == [f"{words}\n\n{linked_section(league.bot.log_channel, notices)}"]


@pytest.mark.parametrize("redraw", ["drawn again", "could not be drawn"])
@pytest.mark.xfail(strict=True, reason="#572: a call's picture drawn again tells no reply of notices")
async def test_a_restyle_s_reply_gains_the_notices_of_the_check_in_pictures_drawn_again(
    tmp_path, monkeypatch, redraw,
):
    """Pro's round 3 call standing with its picture, and `/images config time-zone Europe/Lisbon`
    run. The picture is drawn again with one notice and swapped in; or it meets that notice and
    then a fault in its template, so that it cannot be drawn and the old picture stands. Once the
    queue has run, the reply keeps its words and gains, after a blank line, the "Image notices"
    section naming the call, linked to the log message that holds the notice, not to the one
    saying that the old picture stands, and with the notice beneath
    ([IMG-PST-025, IMG-PST-028, ATT-CAL-072])."""
    from leaguebot.image.models.image_module import Problem

    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    _drawn_by_the_image_module(league, tmp_path, drawing, "notice")
    render = league.bot.image_render_service.render
    if redraw == "could not be drawn":
        render.return_value = dataclasses.replace(render.return_value, png_paths=[], problem=Problem(
            kind="TEMPLATE_INVALID", detail="the template declares no `round_number` field",
            template_key="rsvp_template",
        ))

    asked = await _restyle(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert call.edit.await_count == (1 if redraw == "drawn again" else 0)
    assert ("The old picture stands" in await _logged(league)) == (redraw == "could not be drawn")
    _reply_gained_the_notices(league, asked)


@pytest.mark.parametrize("then", [
    "discarded", "its call is gone", "its call goes as it is edited", "its season is over",
    "its picture is gone",
])
@pytest.mark.xfail(strict=True, reason="#572: a call's picture drawn again tells no reply of notices")
async def test_a_discarded_restyled_call_s_notices_are_told(tmp_path, monkeypatch, then):
    """Pro's round 3 call standing with its picture, and `/images config time-zone Europe/Lisbon`
    run. The picture is drawn again with one notice, and Discord refuses the edit: the queue stops
    at the swap. A league admin discards it, or Retry finds the call deleted, deleted just as it
    is edited, its season completed, or carrying no picture any more. The queue goes on, and the
    notice is in the log channel once, in a block opening with the bot and the change and naming
    the call. The reply to the setting gains, after a blank line, the "Image notices" section
    naming the call, linked to that log message and with the notice beneath
    ([IMG-PST-025, IMG-PST-028])."""
    from tests.attendance.test_check_in_call_graphic_fault import NOTICE_DETAIL

    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    _drawn_by_the_image_module(league, tmp_path, drawing, "notice")
    call.edit.side_effect = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    asked = await _restyle(league)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path, "league")
    assert job is not None and job["name"] == "swap_check_in_picture", job

    gone = http_error(discord.NotFound, status=404, text="Unknown Message")
    if then == "its call is gone":
        league.channel(CHECK_IN).fetch_message.side_effect = gone
    elif then == "its call goes as it is edited":
        call.edit.side_effect = gone
    elif then == "its season is over":
        await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED'")
    elif then == "its picture is gone":
        call.attachments = []
    await (discard_job if then == "discarded" else retry_job)(league.bot)

    assert await stopped_job(league.db_path) is None
    told = [line for line in [*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)]
            if NOTICE_DETAIL in line]
    assert len(told) == 1 and told[0].count(NOTICE_DETAIL) == 1, told
    assert " | Image render notices — " in told[0], told
    assert "check-in call of round 3 in Season 3 **Pro**" in told[0], told
    _reply_gained_the_notices(league, asked)


@pytest.mark.parametrize("calendar", ["calendar output off", "no calendar posted"])
async def test_a_restyle_that_redraws_only_check_in_pictures_does_not_say_calendars_are_posted_again(
    tmp_path, monkeypatch, calendar,
):
    """Pro's round 3 call standing as message 7001 with its picture and the check-in picture
    output on; either the calendar picture output off, or it on with no division's calendar
    posted. `/images config time-zone Europe/Lisbon` is run. The reply does not say "The
    calendars already up are being posted again."; once the queue has run, message 7001 is
    edited with the new picture, the queue is not stopped, and the change that redrew it is the
    one named "Drawing the standing pictures again", as the log names it."""
    league, drawing, call = await _restyle_league(tmp_path, monkeypatch)
    if calendar == "no calendar posted":
        from tests.support import saves

        await saves.set_aspect(league.db_path, "calendar", True)
        await league.write("UPDATE divisions SET calendar_message_ids = NULL")

    asked = await _restyle(league)
    await run_queue(league.bot)

    reply = last_said(asked)
    assert "The calendars already up are being posted again." not in reply, reply
    assert reply.startswith("✅ Time zone set to `Europe/Lisbon`."), reply
    drawing.assert_awaited_once()
    call.edit.assert_awaited_once()
    [picture] = call.edit.await_args.kwargs["attachments"]
    assert isinstance(picture, discord.File)
    assert [row["what"] for row in await change_rows(league.db_path)
            if row["kind"] == "core.pictures.dates_restyled"] == [
        "Drawing the standing pictures again"]
    assert await stopped_job(league.db_path) is None
