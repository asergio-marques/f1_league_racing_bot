"""A check-in call whose graphic falls back is told as a line of its job [ARC-ERR-020].

The league is `ongoing_league`'s with attendance and images on: Pro's round 4 is three days off,
past the moment its call falls due and before its deadline, with no call posted for it yet. The
call is asked of the queue as its timer asks it, and the queue is run. Where the graphic cannot be
drawn, or is drawn without the deadline, the call still posts and is recorded, and the log channel
is told what was left out, naming the season, the division and the round; the full error stays in
the host's log.
"""
from __future__ import annotations

import re
from datetime import timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest

from tests.support.change_queue import (
    http_error,
    refuse_the_job,
    retry_job,
    run_queue,
    stopped_job,
)
from tests.support.season_league import (
    DIVISIONS,
    PRO,
    SeasonLeague,
    attendance_from_the_database,
    ongoing_league,
    round_id,
)
from tests.support.settings_league import unruled
from tests.support.switches import answer_switch

CHECK_IN = DIVISIONS[PRO][3].checkin
ROUND_4 = round_id(PRO, 4)
#: What every line of the call's job opens with: the bot, then the change it ran for.
OPENING = f"the bot | posting the check-in call of round 4 in **{DIVISIONS[PRO][0]}** | "
#: What the drawing below raises: a fault in the bot, whose words never reach the log channel.
RAISED = "template unreadable"
#: The clause the log channel is given for a graphic that could not be drawn at all: the fault in
#: the bot named by its kind alone.
NOT_DRAWN = (
    "the graphic could not be drawn, so the call is posted without it: "
    "the bot hit an internal fault"
)
#: The clause the log channel is given for a graphic drawn without its deadline.
NO_DEADLINE = "the deadline could not be read, so the check-in graphic is drawn without it"


async def _league(tmp_path: Any) -> SeasonLeague:
    league = await ongoing_league(tmp_path, attendance=True, images=True)
    attendance_from_the_database(league)
    when = league.clock.now + timedelta(days=3)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_4)
    return league


async def _ask_and_run(league: SeasonLeague, *, late: bool = False) -> None:
    """Ask for round 4's call as its timer does, or with *late* as the start-up does for a call
    that was not posted when it fell due, and run the queue."""
    from leaguebot.attendance.services.check_in.check_in_call import ask_check_in_call
    from leaguebot.framework.models.change import ChangeOrigin

    await ask_check_in_call(league.bot.change_queue, league.db_path, ROUND_4,
                            origin=ChangeOrigin.BOT, late=late)
    await run_queue(league.bot)


def _sent(league: SeasonLeague) -> list[int]:
    return [mid for kind, cid, mid in league.events if kind == "send" and cid == CHECK_IN]


@pytest.mark.parametrize("fault", [
    pytest.param("not drawn"),
    "no deadline",
    "none",
])
async def test_a_call_whose_graphic_cannot_be_drawn_is_told_as_a_line_of_its_job(
    tmp_path, monkeypatch, fault
):
    """(not drawn) the drawing raises, a fault in the bot: the call posts without a picture and
    the log channel is told so, naming the fault by its kind alone and never in the words it was
    raised with. (no deadline) the configuration read for the deadline raises: the graphic is drawn
    without it, the call posts with it, and the log channel is told so. (none) the graphic is drawn
    whole: no such line is written. Each line written opens with the bot and the change it ran
    for, and names season 3, Pro and round 4."""
    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService

    league = await _league(tmp_path)
    picture = tmp_path / "checkin.png"

    async def _attach(*_args: Any, **_kwargs: Any) -> tuple[discord.File | None, tuple[str, ...]]:
        if fault == "not drawn":
            raise RuntimeError(RAISED)
        picture.write_bytes(b"png")
        return discord.File(str(picture), filename="checkin.png"), ()

    monkeypatch.setattr(
        league.bot.image_drawing, "attach_check_in_call", AsyncMock(side_effect=_attach)
    )
    if fault == "no deadline":
        monkeypatch.setattr(AttendanceService, "get_config",
                            AsyncMock(side_effect=RuntimeError("config unreadable")))

    await _ask_and_run(league)

    assert await stopped_job(league.db_path) is None
    assert len(_sent(league)) == 1
    assert (league.channel(CHECK_IN).files[-1] is None) == (fault == "not drawn")
    [record] = await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", ROUND_4)
    assert record["message_id"] == str(_sent(league)[0])
    lines = [line for line in league.log().splitlines() if "check-in call of round 4:" in line]
    expected = {"not drawn": [NOT_DRAWN], "no deadline": [NO_DEADLINE], "none": []}[fault]
    # Each line opens with the bot and the change, and names the season, the division and the round.
    heading = f"{OPENING}Season 3 **{DIVISIONS[PRO][0]}** — check-in call of round 4: "
    assert lines == [heading + clause for clause in expected]
    assert RAISED not in league.log()


# ---------------------------------------------------------------------------
# What the render itself reports reaches the log channel once, under the check-in call's name
# ---------------------------------------------------------------------------

#: The detail of the one render notice the drawing below comes back with.
NOTICE_DETAIL = "no `flag` image for “Silverstone”"
#: The detail of the fault the drawing below fails on.
RENDER_FAULT = "the template declares no `round_number` field"
#: The words the render gives where Inkscape is not installed, which the line keeps.
CONVERTER_ABSENT_WORDS = "Inkscape is not installed on this host."
#: What the check-in call's line says puts its picture right where Inkscape is not installed.
CONVERTER_ABSENT_REMEDY = (
    "Inkscape is not installed on the machine running the bot, and the host must install it; "
    "once it has, the next check-in call is posted with its picture"
)


def _draw_with(league: SeasonLeague, tmp_path: Any, outcome: str) -> None:
    """Image generation on for the check-in call, its template valid; its render, the image
    module's own, comes back drawn with one notice (*outcome* "notice"), failed on a template
    fault (*outcome* "fault") or failed for want of Inkscape (*outcome* "converter absent")."""
    from leaguebot.image.models.image_module import Problem, RenderNotice, RenderOutcome

    league.bot.image_config_service.get_toggles = AsyncMock(return_value={"rsvp": True})
    league.bot.image_validity_service.template_reports = AsyncMock(
        return_value={"rsvp_template": MagicMock(valid=True)}
    )
    picture = tmp_path / "checkin.png"
    picture.write_bytes(b"\x89PNG")
    if outcome == "notice":
        drawn = RenderOutcome(png_paths=[picture], notices=[RenderNotice(
            image_type="rsvp_template", notice_kind="ASSET_FALLBACK_USED",
            detail=NOTICE_DETAIL, field_id="flag",
        )])
    elif outcome == "converter absent":
        drawn = RenderOutcome(problem=Problem(
            kind="CONVERTER_ABSENT", detail=CONVERTER_ABSENT_WORDS, template_key="rsvp_template",
        ))
    else:
        drawn = RenderOutcome(problem=Problem(
            kind="TEMPLATE_INVALID", detail=RENDER_FAULT, template_key="rsvp_template",
        ))
    league.bot.image_render_service.render = AsyncMock(return_value=drawn)


def _notice_is_framed(league: SeasonLeague) -> None:
    """The log channel carries the call's one notice once, in a block opening with the bot and
    the change it ran for ("posting the check-in call of round 4 in **Pro**"), then "Image render
    notices — " naming round 4, season 3 and Pro, and beneath it the notice under "Artwork not
    supplied by the league", naming its field `flag`, with no kind code and no template name."""
    log = league.log()
    assert log.count(NOTICE_DETAIL) == 1, log
    [block] = [message for message in league.bot.log_channel.sent if NOTICE_DETAIL in message]
    pro = DIVISIONS[PRO][0]
    assert unruled(block).splitlines() == [
        f"the bot | posting the check-in call of round 4 in **{pro}** | Image render notices — "
        f"check-in call of round 4 in Season 3 **{pro}**:",
        "Artwork not supplied by the league",
        f"- `flag` — {NOTICE_DETAIL}",
    ], block
    assert "ASSET_FALLBACK_USED" not in block and "rsvp_template" not in block, block


async def test_a_check_in_call_s_render_notices_reach_the_log_once_naming_the_round(tmp_path):
    """Pro's round 4's check-in call is drawn, its flag falling back (one render notice), and
    the bot posts the call at its time. The call posts with its picture, and the log channel
    carries the notice once, in a block opening with the bot and the change ("posting the check-in
    call of round 4 in **Pro**"), then a heading naming round 4, season 3 and Pro, and the notice
    grouped beneath under its kind in plain words, naming its field; no block without a heading
    carries it a second time (issue #635; [IMG-PST-022])."""
    league = await _league(tmp_path)
    _draw_with(league, tmp_path, "notice")

    await _ask_and_run(league)

    assert await stopped_job(league.db_path) is None
    assert league.channel(CHECK_IN).files[-1] is not None
    _notice_is_framed(league)


@pytest.mark.parametrize("outcome", [
    "fault",
    pytest.param("converter absent"),
])
async def test_a_check_in_call_s_render_fault_is_named_as_the_check_in_call_image(
    tmp_path, outcome
):
    """Pro's round 4's check-in call is drawn, and its render fails on a template fault ("fault")
    or for want of Inkscape ("converter absent"). The call posts without a picture, and the log
    channel gives the fault on one line opening with the bot and the change it ran for, then
    "⚠️ Check-in call image", the name `/images config toggle` offers, naming round 4, season 3
    and Pro; nothing in the log calls it a results image.
    Where Inkscape is not installed, the line keeps the render's words and says that the host must
    install it, and that the next check-in call is posted with its picture once it has."""
    league = await _league(tmp_path)
    _draw_with(league, tmp_path, outcome)

    await _ask_and_run(league)

    assert await stopped_job(league.db_path) is None
    assert league.channel(CHECK_IN).files[-1] is None
    log = league.log()
    detail = RENDER_FAULT if outcome == "fault" else CONVERTER_ABSENT_WORDS
    [line] = [line for line in log.splitlines() if detail in line]
    named = (
        f"{OPENING}⚠️ Check-in call image — check-in call of round 4 in Season 3 "
        f"**{DIVISIONS[PRO][0]}**: "
    )
    assert line.startswith(named), line
    assert "Results image" not in log, log
    if outcome == "converter absent":
        assert CONVERTER_ABSENT_REMEDY in line, line


#: The kinds of fault the calls below stop with, as a stop names them.
REFUSED = "Discord refused or failed a request from the bot"
NOT_RECORDED = "the bot could not read or write its database"
UNREACHED = "Discord could not be reached or did not answer"


async def _stop_the_call(league: SeasonLeague, stopped: str, stopping: bool = True) -> None:
    """While *stopping*, Discord refuses every send in Pro's check-in channel (*stopped*
    "refused"), or the connection drops at each ("dropped"), or each lands and the bot cannot
    record the call ("not recorded"); otherwise the fault is lifted."""
    from leaguebot.attendance.models.attendance import CHECK_IN_CALL

    if stopped == "not recorded":
        await refuse_the_job(league.db_path, CHECK_IN_CALL, "post_call", stopping)
        return
    fault = (aiohttp.ServerDisconnectedError() if stopped == "dropped"
             else http_error(status=500, text="Internal Server Error"))
    league.channel(CHECK_IN).send_fails = fault if stopping else None


def _standing(league: SeasonLeague) -> list[int]:
    """The calls sent in Pro's check-in channel that still stand there."""
    return [mid for mid in _sent(league) if mid in league.channel(CHECK_IN).messages]


#: What a stop says of a picture that Discord did not take, its text not yet tried.
TEXT_NEXT = "it was posting the picture, and a further try posts the text instead"
#: What it says of a picture that a fault in its template, or in the bot, kept from being drawn.
OF_THE_TEMPLATE = (
    rf"the picture could not be drawn \({re.escape(RENDER_FAULT)}; correct the [^()`]*template\)"
)
OF_THE_BOT = (
    r"the picture could not be drawn \(the bot hit an internal fault; the fault is in the bot, "
    r"and its detail is in the host's log\)"
)
#: What the call adds of its own after them, where it did not go out.
LEFT = "no call stands, and no attendance rows are open for this round until this call is posted"


@pytest.mark.parametrize(("outcome", "stopped", "added"), [
    pytest.param("notice", "refused", rf"{REFUSED}; {TEXT_NEXT}; {LEFT}.*",
                 id="a notice, refused by Discord"),
    pytest.param("notice", "dropped", rf"{UNREACHED}; {TEXT_NEXT}; {LEFT}.*",
                 id="a notice, connection dropped"),
    pytest.param("notice", "not recorded", NOT_RECORDED, id="a notice, could not be recorded"),
    pytest.param("fault", "refused",
                 rf"{REFUSED}; {OF_THE_TEMPLATE}, and the text sent in its place was refused too; "
                 rf"{LEFT}.*", id="the league's fault, refused by Discord"),
    pytest.param("fault", "dropped",
                 rf"{UNREACHED}; {OF_THE_TEMPLATE}, and Discord did not confirm the text sent in "
                 rf"its place; {LEFT}.*", id="the league's fault, connection dropped"),
    pytest.param("fault", "not recorded",
                 rf"{NOT_RECORDED}; {OF_THE_TEMPLATE}, and the text sent in its place could not be "
                 "recorded", id="the league's fault, could not be recorded"),
    pytest.param("raises", "refused",
                 rf"{REFUSED}; {OF_THE_BOT}, and the text sent in its place was refused too; "
                 rf"{LEFT}.*", id="the bot's fault, refused by Discord"),
])
async def test_a_stopped_check_in_call_s_picture_line_reaches_the_log_once_when_it_is_retried(
    tmp_path, outcome, stopped, added,
):
    """Pro's round 4's check-in call is posted late. It is drawn with one render notice (*outcome*
    "notice"), or its render fails on a template fault ("fault"), or on a fault in the bot
    ("raises"); and Discord refuses the post, or the connection drops, or the call lands and
    cannot be recorded: the queue stops at the call. The stop notice names the kind of fault, then
    why there is no picture and what became of the text, then, where Discord refused the call or
    the connection dropped, what the call leaves for the round.
    The fault is lifted, Retry is pressed and the call goes out as text, the only one standing.
    The notice, or the line saying why the call was posted without its picture, opening with the
    bot and the change, reaches the log channel once: never lost with the stopped post, and never
    twice, nor does the line saying that the call was posted late. The notice's block carries it
    grouped beneath its kind in plain words (issue #635)."""
    league = await _league(tmp_path)
    _draw_with(league, tmp_path, "notice" if outcome == "raises" else outcome)
    if outcome == "raises":
        league.bot.image_render_service.render = AsyncMock(side_effect=RuntimeError(RAISED))
    await _stop_the_call(league, stopped)

    await _ask_and_run(league, late=True)
    assert await stopped_job(league.db_path) is not None
    [notice] = [line for line in league.bot.log_channel.sent
                if line.startswith("❌ The queue is stopped at job #")]
    assert re.search(rf" failed \({added}\)\. The bot tries again", notice), notice
    assert RAISED not in notice

    await _stop_the_call(league, stopped, False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(_standing(league)) == 1
    assert league.channel(CHECK_IN).files[-1] is None
    log = league.log()
    assert log.count("| POSTED LATE") == 1, log
    if outcome == "notice":
        _notice_is_framed(league)
        return
    detail = RENDER_FAULT if outcome == "fault" else "the bot hit an internal fault"
    [line] = [line for line in log.splitlines() if detail in line and not line.startswith("❌")]
    assert line.startswith(f"{OPENING}⚠️ Check-in call image — "), line


async def test_a_call_given_up_after_a_refused_text_gives_its_picture_s_reason_no_second_time(
    tmp_path,
):
    """Pro's round 4's check-in call cannot be drawn, for a fault in the bot, and Discord refuses
    the text sent in its place: the queue stops, its notice giving the reason. Retry is pressed
    four days on, past the round's deadline: the call is given up and none is posted. The log
    channel holds the reason once, in the stop notice, and no line says that the call is posted
    without its picture."""
    league = await _league(tmp_path)
    _draw_with(league, tmp_path, "fault")
    league.bot.image_render_service.render = AsyncMock(side_effect=RuntimeError(RAISED))
    await _stop_the_call(league, "refused")
    await _ask_and_run(league, late=True)
    assert await stopped_job(league.db_path) is not None

    league.clock.advance(days=4)
    await _stop_the_call(league, "refused", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _sent(league) == []
    log = league.log()
    assert "the round counts nothing against anyone" in log, log
    assert log.count("the bot hit an internal fault") == 1, log
    assert "is posted without it" not in log, log


@pytest.mark.parametrize("stopped", [
    pytest.param(None, id="first try"),
    pytest.param("refused", id="refused then retried"),
    pytest.param("dropped", id="connection dropped then retried"),
    pytest.param("not recorded", id="not recorded then retried"),
])
async def test_a_hand_posted_check_in_call_s_reply_names_its_picture_drawn_with_notices(
    tmp_path, stopped
):
    """Pro's round 4's check-in call is drawn with one render notice, and a manager posts it by
    hand with `/attendance post-check-in`: either it posts at the first try, or (*stopped*)
    Discord refuses the post, or the connection drops, or the call lands and cannot be recorded,
    the queue stops at the call, and once the fault is lifted Retry posts it as text. The notice
    reaches the log channel once, in a block opening with the
    manager and the change, and so does the line of the command's success. The reply says the call was posted and ends in one "Image notices"
    section listing the picture under the name its log line gives it, bold inside the name
    dropped, linked to the log channel's message holding it, and the notice beneath, once ([IMG-PST-025],
    #550; issue #671)."""
    from tests.attendance.test_attendance_post_check_in import _outcome, _post_check_in

    league = await _league(tmp_path)
    _draw_with(league, tmp_path, "notice")
    if stopped:
        await _stop_the_call(league, stopped)

    interaction = await _post_check_in(league)
    await run_queue(league.bot)
    if stopped:
        assert await stopped_job(league.db_path) is not None
        await _stop_the_call(league, stopped, False)
        await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.log().count("| /attendance post-check-in | Success") == 1, league.log()
    told = _outcome(interaction)
    pro = DIVISIONS[PRO][0]
    assert told.startswith(f"✅ Check-in call posted for round 4 of **{pro}**."), told
    assert told.count("⚠️ **Image notices**") == 1, told
    assert "\n\n⚠️ **Image notices**\n" in told, told
    held = [(n, line) for n, line in enumerate(league.bot.log_channel.sent, 1)
            if NOTICE_DETAIL in line]
    assert len(held) == 1, league.bot.log_channel.sent
    [(n, line)] = held
    assert unruled(line).startswith(
        f"`Admin` (`<@4242>`) | posting the check-in call of round 4 in **{pro}** | "
        "Image render notices — "
    ), line
    assert (f"**check-in call of round 4 in Season 3 {pro}** "
            f"([see them in the log](https://discord.test/{n}))") in told, told
    assert told.count(NOTICE_DETAIL) == 1, told


async def test_a_check_in_call_whose_images_switch_nobody_signed_up_for_stops_its_job(tmp_path):
    """Pro's round 4's check-in call is due with image generation asked for, but the images
    module's switch reader was never signed up (`SwitchNotSignedUp`), a fault in the bot's own
    wiring. The fault reaches the call's job, which stops; the call is not posted as text with a
    "the graphic could not be drawn" line, as a picture that merely would not draw is."""
    from leaguebot.framework.services.switches.module_service import SwitchNotSignedUp

    league = await _league(tmp_path)
    _draw_with(league, tmp_path, "notice")
    answer_switch(league.bot.module_service, "images", SwitchNotSignedUp("images"))

    await _ask_and_run(league)

    assert await stopped_job(league.db_path) is not None
    assert _sent(league) == []
    assert "could not be drawn" not in league.log(), league.log()
