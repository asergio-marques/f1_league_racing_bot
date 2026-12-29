"""A division's lineup, posted by a job of the change queue (`lineup_step`, #439): the post, the
deletion of the lineup it replaces, the text a picture falls back to, and what its picture said,
told in the log channel and in the reply. A command that changes the drivers plans the job in its
own change (`test_driver_move.py`, `test_driver_release.py`, `test_sack_driver.py`,
`test_driver_assign.py`); most tests here run it in a change of their own, which holds the lineup's
two jobs and nothing else (`_ask`).

The league is `ongoing_league`'s: season 3 being raced, Pro (21) with its lineup channel 600 and Am
(22) with 700, images off.
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import aiohttp
import discord
import pytest

from leaguebot.framework.models.change import ChangeOrigin
from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    queued_log_lines,
    refuse_the_job,
    register,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    updated_reply,
)
from tests.support.drawn_notices import ZARA_FALLBACKS, logged_block, told_section
from tests.support.review_league import channel
from tests.support.season_league import (
    AM,
    DIVISIONS,
    PRO,
    ongoing_league,
    run_division_channel_command,
)


#: The kind of the tests' own change, which posts one lineup by the bot's own jobs (`_ask`).
KIND = "lineup"
LINEUP = {PRO: DIVISIONS[PRO][3].lineup, AM: DIVISIONS[AM][3].lineup}


async def _said(league: Any) -> str:
    """Every log line, sent or still waiting on the old retry queue."""
    return "\n".join([league.log(), *await queued_log_lines(league.db_path)])


def _lineup_change(league: Any) -> Any:
    """A change of the tests' own around the bot's own jobs: Pro's or Am's lineup posted by
    `lineup_step`, through the league's real lineup poster, then the lineup it replaced deleted."""
    from leaguebot.core.services.drivers.lineup_posting import POST_LINEUP, lineup_step
    from leaguebot.framework.models.change import PlannedStep, Verdict
    from leaguebot.framework.services.posting import standing_posts
    from leaguebot.framework.services.queue.change_types import ChangeType

    async def _go(_ctx: Any) -> Any:
        return Verdict.go()

    return ChangeType(
        kind=KIND, opening=(PlannedStep(POST_LINEUP),),
        steps={
            POST_LINEUP: lineup_step(league.bot.lineup_poster, now=lambda: league.clock.now),
            standing_posts.DELETE_REPLACED: standing_posts.delete_replaced_step(),
        },
        check=_go, key=lambda payload: f"{KIND}:{payload['division_id']}",
        doing=lambda payload: f"posting the lineup of **{payload['division_name']}**",
        outcome=lambda _ctx: "",
    )


async def _ask(league: Any, division: int) -> None:
    """*division*'s lineup asked of the queue, as a change of the bot's (`_lineup_change`)."""
    register(league.bot, _lineup_change(league))
    name = DIVISIONS[division][0]
    await league.bot.change_queue.ask(
        KIND, {"division_id": division, "division_name": name},
        what=f"posting the lineup of **{name}**", origin=ChangeOrigin.BOT,
    )


def _refusing(league: Any, channel_id: int) -> Any:
    """Make *channel_id* refuse every send; gives its own send, to put back."""
    channel = league.channel(channel_id)
    own = channel.send
    channel.send = AsyncMock(side_effect=http_error(discord.Forbidden, status=403,
                                                    text="Missing Access"))
    return own


# ── What the queue does with the ask ───────────────────────────────────────────────


async def test_a_lineup_a_command_asked_for_that_discord_refuses_stops_the_queue(tmp_path):
    league = await ongoing_league(tmp_path)
    own = _refusing(league, LINEUP[PRO])
    before = len(league.texts(LINEUP[PRO]))

    await _ask(league, PRO)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_lineup"
    assert "The queue is stopped at job #" in await _said(league)

    league.channel(LINEUP[PRO]).send = own
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(league.texts(LINEUP[PRO])) == before + 1


async def test_a_stopped_lineup_lands_once_the_lineup_channel_is_set_and_retried(tmp_path):
    """Set the channel, then Retry: the remedy the stop notice leads a manager to, end to end.

    Pro's lineup channel is unset, and Pro's lineup stops the queue at its post, its notice
    naming /division lineup-channel. Alex runs `/division lineup-channel` for Pro with channel
    600 and is acknowledged; the queue runs. The setting does not wait behind the stopped
    lineup: it runs past it, saves 600 as Pro's lineup channel and tells Alex the channel was
    set, while the lineup still stops the league's lane. Alex presses Retry: the lineup lands
    once in 600, and nothing stops the queue."""
    from leaguebot.core.cogs.division_cog import DivisionCog

    league = await ongoing_league(tmp_path)
    await league.write("UPDATE divisions SET lineup_channel_id = NULL WHERE id = ?", PRO)
    before = len(league.texts(LINEUP[PRO]))
    await _ask(league, PRO)
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_lineup"
    assert ("Pro has no lineup channel set: set one with /division lineup-channel, "
            "then press Retry") in await _said(league)

    manager = await run_division_channel_command(
        league, DivisionCog, DivisionCog.division_lineup_channel, "division lineup-channel",
        LINEUP[PRO],
    )
    assert acknowledgement(manager).startswith("⏳ ")
    await run_queue(league.bot)

    assert updated_reply(manager) == f"✅ Lineup channel for **Pro** set to <#{LINEUP[PRO]}>."
    [row] = await league.rows("SELECT lineup_channel_id FROM divisions WHERE id = ?", PRO)
    assert int(row["lineup_channel_id"]) == LINEUP[PRO]
    assert (await stopped_job(league.db_path))["name"] == "post_lineup", (
        "setting the channel ran the job"
    )
    await retry_job(league.bot)

    assert len(league.texts(LINEUP[PRO])) == before + 1
    assert await stopped_job(league.db_path) is None


# ── The post and the deletion of the lineup it replaces, as two jobs ─────────────────

#: Pro's lineup standing in its lineup channel before the ask.
OLD_LINEUP = 6100
#: The link Discord gives Pro's old lineup, which a discarded deletion names.
OLD_LINEUP_LINK = f"https://discord.test/{LINEUP[PRO]}/{OLD_LINEUP}"


async def _old_lineup_standing(league: Any) -> None:
    """Pro's lineup stands as message 6100, recorded against the division."""
    await league.write("UPDATE divisions SET lineup_message_id = ? WHERE id = ?", OLD_LINEUP, PRO)
    league.channel(LINEUP[PRO]).seed(OLD_LINEUP, "Pro's lineup")


async def _lineup_jobs(league: Any) -> list[dict[str, Any]]:
    """The jobs of the one lineup asked (`_ask`), in order, each with its payload read back."""
    [change] = [row for row in await change_rows(league.db_path) if row["kind"] == KIND]
    jobs = await step_rows(league.db_path, change["id"])
    for job in jobs:
        job["payload"] = json.loads(job["payload"] or "{}")
    return jobs


async def _run_lineup_through(league: Any, name: str) -> None:
    """Run the queue a job at a time until the lineup's job called *name* is done."""
    for _ in range(50):
        if any(job["name"] == name and job["done_at"] for job in await _lineup_jobs(league)):
            return
        await run_queue(league.bot, steps=1)
    raise AssertionError(f"the job {name} never finished: {await _lineup_jobs(league)}")


def _lineup_events(league: Any) -> list[tuple[str, int]]:
    """What Pro's lineup channel saw, in order: each send and delete, with its message."""
    return [(kind, mid) for kind, cid, mid in league.events if cid == LINEUP[PRO]]


async def _lineup_id(league: Any) -> Any:
    [row] = await league.rows("SELECT lineup_message_id FROM divisions WHERE id = ?", PRO)
    return row["lineup_message_id"]


async def _lineup_audits(league: Any) -> list[dict[str, Any]]:
    return await league.rows(
        "SELECT actor_name, new_value, timestamp FROM audit_entries "
        "WHERE change_type = 'SIGNUP_LINEUP_POSTED' AND division_id = ?", PRO,
    )


def _pictures_on(league: Any, monkeypatch: Any, tmp_path: Any) -> Any:
    """The lineup is drawn as a picture: the drawing the builder handed placement answers that the
    league draws its lineup, and draws it as a PNG. Gives the stand-in drawing."""
    from tests.support.lineup_drawing import LineupDrawingStub, draw_lineups_with

    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    return draw_lineups_with(league.bot, monkeypatch, LineupDrawingStub(picture=png))


async def test_the_text_lineup_is_posted_before_the_old_one_is_deleted(tmp_path):
    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)

    await _ask(league, PRO)
    await _run_lineup_through(league, "post_lineup")

    [(sent, new)] = _lineup_events(league)
    assert sent == "send"
    assert OLD_LINEUP in league.channel(LINEUP[PRO]).messages

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _lineup_events(league) == [("send", new), ("delete", OLD_LINEUP)]
    names = [job["name"] for job in await _lineup_jobs(league)]
    assert names == ["post_lineup", "delete_replaced"]
    assert await _lineup_id(league) == new
    assert "Lineup posted as text" not in await _said(league), "the text is no fallback here"


#: The channel Pro's lineup moves to: one the league's server holds and no division uses.
MOVED_LINEUP = 608


async def test_a_lineup_is_deleted_from_the_channel_it_was_posted_in_after_the_channel_moves(
    tmp_path,
):
    """Pro's lineup (6100) was posted in 600, and its lineup channel then moved to 608. When the
    lineup is posted again the new one goes to 608 and the old one is deleted from 600, where it
    stands; the channel recorded beside the lineup's id is now 608."""
    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)
    moved = league._recording(channel(MOVED_LINEUP, league.events))
    moved.guild = league.guild
    league.channels[MOVED_LINEUP] = moved
    await league.write(
        "UPDATE divisions SET lineup_channel_id = ?, lineup_message_channel_id = ? WHERE id = ?",
        MOVED_LINEUP, LINEUP[PRO], PRO,
    )

    await _ask(league, PRO)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [new] = [mid for kind, cid, mid in league.events if kind == "send" and cid == MOVED_LINEUP]
    assert _lineup_events(league) == [("delete", OLD_LINEUP)]
    assert OLD_LINEUP not in league.channel(LINEUP[PRO]).messages
    [row] = await league.rows(
        "SELECT lineup_message_id, lineup_message_channel_id FROM divisions WHERE id = ?", PRO)
    assert (row["lineup_message_id"], int(row["lineup_message_channel_id"])) == (
        new, MOVED_LINEUP)


async def test_a_refused_text_lineup_leaves_the_old_lineup_standing(tmp_path):
    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)
    league.channel(LINEUP[PRO]).send_fails = http_error(
        discord.Forbidden, status=403, text="Missing Access"
    )

    await _ask(league, PRO)
    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_lineup"
    assert OLD_LINEUP in league.channel(LINEUP[PRO]).messages
    assert ("delete", OLD_LINEUP) not in _lineup_events(league)
    assert await _lineup_id(league) == OLD_LINEUP


async def test_a_lineup_picture_is_posted_before_the_old_lineup_is_deleted_by_a_job(
    tmp_path, monkeypatch,
):
    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)
    _pictures_on(league, monkeypatch, tmp_path)

    await _ask(league, PRO)
    await _run_lineup_through(league, "post_lineup")

    [(sent, new)] = _lineup_events(league)
    assert sent == "send"
    assert league.channel(LINEUP[PRO]).files[-1] is not None, "the lineup was not a picture"
    assert OLD_LINEUP in league.channel(LINEUP[PRO]).messages

    await run_queue(league.bot)

    assert _lineup_events(league) == [("send", new), ("delete", OLD_LINEUP)]
    assert [job["name"] for job in await _lineup_jobs(league)] == [
        "post_lineup", "delete_replaced",
    ]


async def test_a_refused_lineup_picture_is_posted_as_text_and_stops_nothing(
    tmp_path, monkeypatch,
):
    """Pro's lineup stands as 6100, and the drawing the builder handed draws Pro's lineup as a
    PNG; Pro's lineup channel refuses every send carrying a picture and takes the text. The
    lineup asked for is posted as text in the same try: the post job is done at its first try,
    the queue does not stop, no picture stands in the channel, the old lineup is deleted by the
    job after it, and the PNG is released. The log channel holds the posting job's own "Lineup
    posted as text" line once, naming Pro, Discord's reason for the refusal, and what puts it
    right: not the template, which is not at fault, but the next change to the division's drivers,
    which posts the picture again (the owner's decision on #288)."""
    from tests.support.lineup_drawing import LineupDrawingStub, draw_lineups_with
    from tests.support.season_league import refuses_pictures

    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)
    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    drawing = draw_lineups_with(league.bot, monkeypatch, LineupDrawingStub(picture=png))
    channel = league.channel(LINEUP[PRO])
    channel.fail_when = refuses_pictures

    await _ask(league, PRO)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert any(call.kwargs.get("file") for call in channel.send.await_args_list), \
        "no picture was sent to be refused"
    assert all(not files for files in channel.files), "a picture was posted"
    [(sent, new)] = [event for event in _lineup_events(league) if event[0] == "send"]
    assert ("delete", OLD_LINEUP) in _lineup_events(league)
    assert await _lineup_id(league) == new
    post = [job for job in await _lineup_jobs(league) if job["name"] == "post_lineup"]
    assert [(bool(job["done_at"]), job["tries"]) for job in post] == [(True, 0)]
    said = await _said(league)
    assert said.count("Lineup posted as text") == 1, said
    assert (
        "Lineup posted as text\n"
        "  division: Pro\n"
        "  problem: Discord refused the picture (403 Missing Access (error code: 0): Missing Access)\n"
        "  to put it right: the picture is posted with the next change to the division's drivers"
    ) in said, said
    assert drawing.discarded == [png]


#: Why Pro's lineup could not be drawn, where its drawing fails.
PROBLEM = "the template has no rows"
#: The posting job's own line where the lineup it posted fell back to text, after the member and
#: the change it ran for: the division, the problem, and what puts it right (the owner's decision
#: on #283).
POSTED_AS_TEXT = (
    "{change} | Lineup posted as text\n"
    "  division: {division}\n"
    "  problem: {problem}\n"
    "  to put it right: fix the lineup template; the picture is posted with the next change to "
    "the division's drivers"
)


async def _lineup_asked(tmp_path: Any, monkeypatch: Any, drawing: Any) -> tuple[Any, None]:
    """Pro's lineup asked of the queue (`_ask`), with *drawing* the one the builder handed
    placement. Returns the league, and no reply, the bot's change having none."""
    from tests.support.lineup_drawing import draw_lineups_with

    league = await ongoing_league(tmp_path)
    draw_lineups_with(league.bot, monkeypatch, drawing)
    await _ask(league, PRO)
    return league, None


async def _review_approved(tmp_path: Any, monkeypatch: Any, drawing: Any) -> tuple[Any, Any]:
    """Round 3's penalty review in Pro, attendance on with its real hook, the real placement
    service and the real lineup poster handed *drawing* (roles granted and revoked by doubles on
    the real team-role service), Pro's lineup channel and attendance channel set. Pro sets an
    autoreserve threshold of one point and has a Reserve team with a free seat; Liam, raced round
    4 without an RSVP, is on the threshold. Alex approves round 3's reports with a penalty for
    Liam: he is moved to the Reserve team, and the review's own job posts Pro's lineup. Returns
    the league and Alex's interaction."""
    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
    from leaguebot.framework.db.database import get_connection
    from leaguebot.core.services.drivers.lineup_posting import LineupPoster
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService
    from leaguebot.core.services.drivers.template_capacity_service import TemplateCapacityService
    from tests.results.test_report_approval_change import _approve, _liam_owed_an_autoreserve
    from tests.support.change_queue import set_user
    from tests.support.review_league import DIVISION_ID, LIAM, channel, penalty, review_league
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    # The drawing the capacity guards and the lineup poster are handed: the guards finding room,
    # and the lineup *drawing*'s.
    handed = SimpleNamespace(
        reserve_capacity_problem=AsyncMock(return_value=None),
        sheet_capacity_problem=AsyncMock(return_value=None),
        standings_capacity_problem=AsyncMock(return_value=None),
        declared_capacity_problem=AsyncMock(return_value=None),
        lineup_wanted=drawing.lineup_wanted,
        draw_lineup=drawing.draw_lineup,
        discard_picture=drawing.discard_picture,
    )

    def _hook(bot: Any, db_path: str) -> Any:
        roles = TeamRoleService(db_path)
        roles.grant_roles = AsyncMock()
        roles.revoke_roles = AsyncMock()
        placement = PlacementService(
            db_path, capacity=TemplateCapacityService(db_path, drawing=handed), roles=roles
        )
        return AttendanceAfterReview(
            bot, placement, roles=roles, lineups=LineupPoster(db_path, drawing=handed)
        )

    league = await review_league(tmp_path, attendance=True, attendance_hook=_hook)
    await _liam_owed_an_autoreserve(league)
    for channel_id in (REVIEW_ATTENDANCE, REVIEW_LINEUP):
        league.channels[channel_id] = channel(channel_id, league.events)
        league.channels[channel_id].guild = league.guild
    async with get_connection(league.db_path) as db:
        await db.execute(
            "INSERT INTO attendance_division_config (division_id, attendance_channel_id) "
            "VALUES (?, ?)",
            (DIVISION_ID, str(REVIEW_ATTENDANCE)),
        )
        await db.execute(
            "UPDATE divisions SET lineup_channel_id = ? WHERE id = ?", (REVIEW_LINEUP, DIVISION_ID)
        )
        await db.commit()
    set_user(league.bot, MagicMock(id=9000))
    league.bot.user.__str__.return_value = "LeagueBot"
    return league, await _approve(league, staged=[penalty(LIAM)])


#: Pro's attendance and lineup channels in the review's league.
REVIEW_ATTENDANCE, REVIEW_LINEUP = 707, 708


async def _placements_approved(tmp_path: Any, monkeypatch: Any, drawing: Any) -> tuple[Any, Any]:
    """Season 3's placements approved with ✅ Approve on `/season placements-review` by the admin
    (77), with *drawing* the one the builder handed placement: the approval's own job posts Pro's
    and Am's lineups. Returns the league and the admin's press."""
    from tests.support.lineup_drawing import draw_lineups_with
    from tests.support.season_league import press_approve, season_league

    league = await season_league(tmp_path, monkeypatch=monkeypatch)
    draw_lineups_with(league.bot, monkeypatch, drawing)
    press = await press_approve(league)
    assert not league.errors, league.errors
    return league, press


async def _placements_confirmed(tmp_path: Any, monkeypatch: Any, drawing: Any) -> tuple[Any, Any]:
    """Season 3 ongoing and placing drivers mid-season, Marco (Pro) and Conor (Am) placed and not
    yet committed, with *drawing* the one the builder handed placement; the admin (77) presses ✅
    Confirm placements on a mid-season `/season placements-review`: the confirmation's own job
    posts Pro's and Am's lineups. Returns the league and the admin's press."""
    from tests.support.lineup_drawing import draw_lineups_with
    from tests.support.season_league import placing_league, post_mid_season_review, press_approve

    league = await placing_league(tmp_path, monkeypatch=monkeypatch)
    draw_lineups_with(league.bot, monkeypatch, drawing)
    press = await press_approve(league, await post_mid_season_review(league))
    assert not league.errors, league.errors
    return league, press


async def test_a_drawn_lineup_s_notices_reach_the_log_once_in_its_posting_job(
    tmp_path, monkeypatch,
):
    """Pro's lineup asked of the queue, as a driver command asks it, and the drawing the builder
    handed draws it as a PNG with two notices, Zara's flag and portrait each falling back. The
    lineup posts as a picture and the queue does not stop; the log channel holds the two notices
    once, together, in one line naming the lineup and Pro and carrying them grouped as the drawing
    handed them back, never bulleted again, which the posting job carries among its own lines
    ([IMG-PST-021], "in one message"; the owner's decision on #288: code inside a job never calls
    `post_log`)."""
    from tests.support.change_queue import queued_log_lines
    from tests.support.lineup_drawing import LineupDrawingStub

    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    notices = ZARA_FALLBACKS
    league, _ = await _lineup_asked(
        tmp_path, monkeypatch, LineupDrawingStub(picture=png, notices=notices)
    )

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert league.channel(LINEUP[PRO]).files[-1] is not None, "the lineup was not a picture"
    logged = [*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)]
    named = [line for line in logged if notices[0] in line]
    assert len(named) == 1, logged
    [line] = named
    assert f"| {logged_block('lineup — Pro', notices)}" in line, line
    assert sum(notices[2] in each for each in logged) == 1, logged


#: Why the tests below fail today: the change draws its lineups, and its reply never lists them.
NOT_LISTED = "#572: the reply does not list the notices of the lineups its change drew"

#: The one notice Am's lineup is drawn with where Pro's is drawn with `ZARA_FALLBACKS`.
AM_NOTICES = ("Text set smaller", "- `team_name_2` — Golf GP did not fit")


async def _liam_assigned_to_am(tmp_path: Any, _monkeypatch: Any) -> Any:
    """Liam, confirmed at Echo in Pro, given a further seat at Golf in Am with `/driver assign`."""
    from tests.core.test_driver_assign import _ask_assign
    from tests.core.test_driver_move import _ongoing
    from tests.support.season_league import LIAM

    league = await _ongoing(tmp_path)
    return league, lambda: _ask_assign(league, LIAM)


async def _two_drivers_assigned(tmp_path: Any, _monkeypatch: Any) -> Any:
    """Liam given a further seat at Golf in Am and Conor one at Delta in Pro, in one paste of
    `/driver assign-bulk`."""
    from tests.core.test_driver_assign_bulk import _ongoing_bulk, _paste

    league = await _ongoing_bulk(tmp_path)
    return league, lambda: _paste(league, "<@101>, Am, Golf\n<@103>, Pro, Delta")


async def _liam_moved_to_am(tmp_path: Any, _monkeypatch: Any) -> Any:
    """Liam moved from Echo in Pro to Golf in Am with `/driver move`."""
    from tests.core.test_driver_move import _ask_move, _ongoing
    from tests.support.season_league import LIAM

    league = await _ongoing(tmp_path)
    return league, lambda: _ask_move(league, LIAM)


async def _liam_released_from_am(tmp_path: Any, _monkeypatch: Any) -> Any:
    """Liam, seated at Echo in Pro and at Golf in Am, released from Am with `/driver release`."""
    from tests.core.test_driver_release import _ask_release, _twice_seated
    from tests.support.season_league import LIAM

    league = await _twice_seated(tmp_path)
    return league, lambda: _ask_release(league, LIAM)


async def _liam_sacked(tmp_path: Any, _monkeypatch: Any) -> Any:
    """Liam, seated at Echo in Pro alone, sacked with `/driver sack`."""
    from tests.core.test_sack_driver import _ask_sack, _ongoing_sack
    from tests.support.season_league import LIAM

    league = await _ongoing_sack(tmp_path)
    return league, lambda: _ask_sack(league, LIAM)


async def _new_placements_confirmed(tmp_path: Any, monkeypatch: Any) -> Any:
    """Marco (Pro) and Conor (Am), placed mid-season, confirmed with ✅ Confirm placements on
    `/season placements-review`."""
    from tests.support.season_league import placing_league, post_mid_season_review, press_approve

    league = await placing_league(tmp_path, monkeypatch=monkeypatch)
    review = await post_mid_season_review(league)
    return league, lambda: press_approve(league, review)


def _latest(asked: Any) -> str:
    """What the reply to *asked* reads now, its last update."""
    from tests.support.change_queue import followup_edits
    from tests.support.settings_league import said

    return (followup_edits(asked) or said(asked))[-1]


@pytest.mark.parametrize(("start", "drawn"), [
    pytest.param(_liam_assigned_to_am, (AM,), id="assign",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_LISTED)),
    pytest.param(_two_drivers_assigned, (PRO, AM), id="assign-bulk",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_LISTED)),
    pytest.param(_liam_moved_to_am, (PRO, AM), id="move across two divisions",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_LISTED)),
    pytest.param(_liam_released_from_am, (AM,), id="release",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_LISTED)),
    pytest.param(_liam_sacked, (PRO,), id="sack",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_LISTED)),
    pytest.param(_new_placements_confirmed, (PRO, AM), id="mid-season confirmation",
                 marks=pytest.mark.xfail(strict=True, reason=NOT_LISTED)),
])
async def test_a_driver_change_s_reply_names_the_lineups_drawn_with_notices(
    tmp_path, monkeypatch, start, drawn,
):
    """The season is ongoing and lineups are drawn as pictures: Pro's with two notices, Zara's
    flag and portrait each falling back, and Am's with one, a team's name set smaller. The admin
    makes one change to the drivers and the queue runs it, posting the lineup of each division it
    touches (*drawn*). Once done, the reply opens with the change's own words and ends, after a
    blank line, in one "Image notices" section naming each lineup posted and no other, each linked
    to the log message holding its notices and with them beneath ([IMG-PST-025, IMG-PST-027])."""
    from tests.support.lineup_drawing import LineupDrawingStub, draw_lineups_with

    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    notices = {PRO: ZARA_FALLBACKS, AM: AM_NOTICES}
    league, act = await start(tmp_path, monkeypatch)
    draw_lineups_with(league.bot, monkeypatch, LineupDrawingStub(
        picture=png, by_division={each: {"notices": told} for each, told in notices.items()}))

    asked = await act()
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    listed: dict[int, str] = {}
    for division in drawn:
        label = f"lineup — {DIVISIONS[division][0]}"
        [held] = [number for number, line in enumerate(league.bot.log_channel.sent, start=1)
                  if logged_block(label, notices[division]) in line]
        listed[held] = told_section(label, f"https://discord.test/{held}", notices[division])
    heading = "⚠️ **Image notices**\n"
    reply = _latest(asked)
    words, _, section = reply.partition(f"\n\n{heading}")
    assert words.startswith("✅ "), reply
    assert heading not in section, reply
    # In the order their jobs ran, which is the order their lines were logged in.
    assert section == "\n".join(listed[held].removeprefix(heading) for held in sorted(listed)), reply


@pytest.mark.xfail(strict=True, reason=NOT_LISTED)
async def test_a_discarded_lineup_s_notices_are_in_the_driver_change_s_reply(
    tmp_path, monkeypatch,
):
    """Lineups are drawn as pictures and Am's is drawn with a notice, a team's name set smaller.
    Discord refuses every post in Am's lineup channel, the picture and the text in its place. The
    admin assigns Liam a further seat at Golf in Am with `/driver assign`: the seat is saved and
    the queue stops at Am's lineup, which a league admin discards. The reply says that Am's lineup
    could not be posted, and ends all the same in the "Image notices" section with the lineup's
    notice, linked to the log message holding it ([IMG-PST-028])."""
    from tests.support.lineup_drawing import LineupDrawingStub, draw_lineups_with

    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    league, act = await _liam_assigned_to_am(tmp_path, monkeypatch)
    draw_lineups_with(league.bot, monkeypatch, LineupDrawingStub(picture=png, notices=AM_NOTICES))
    _refusing(league, LINEUP[AM])

    asked = await act()
    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == "post_lineup"
    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [held] = [number for number, line in enumerate(league.bot.log_channel.sent, start=1)
              if logged_block("lineup — Am", AM_NOTICES) in line]
    reply = _latest(asked)
    assert "**Am** — its lineup could not be posted" in reply
    assert reply.endswith(
        "\n\n" + told_section("lineup — Am", f"https://discord.test/{held}", AM_NOTICES)
    ), reply


#: The kinds of fault a stop names in the tests below, and what it says became of the text sent in
#: a picture's place, by what stops the queue.
REFUSED = "Discord refused or failed a request from the bot"
NOT_RECORDED = "the bot could not read or write its database"
UNREACHED = "Discord could not be reached or did not answer"
TEXT_BECAME = {
    "refused": (REFUSED, "the text sent in its place was refused too"),
    "dropped": (UNREACHED, "Discord did not confirm the text sent in its place"),
    "not recorded": (NOT_RECORDED, "the text sent in its place could not be recorded"),
}


def _stop_notice(league: Any) -> str:
    """The one stop notice in the log channel."""
    [notice] = [line for line in league.bot.log_channel.sent
                if line.startswith("❌ The queue is stopped at job #")]
    return notice


async def _stop_the_lineup(league: Any, stopped: str, stopping: bool = True, *,
                           kind: str = KIND, job: str = "post_lineup") -> None:
    """While *stopping*, Discord refuses every send in Pro's lineup channel (*stopped* "refused"),
    or the connection drops at each ("dropped"), or a picture is refused and the connection drops
    at the text ("text dropped"), or each lands and the bot cannot save the job *job* of a change of
    *kind* ("not recorded"); otherwise the fault is lifted."""
    from tests.support.season_league import refuses_pictures

    if stopped == "not recorded":
        await refuse_the_job(league.db_path, kind, job, stopping)
        return
    channel = league.channel(LINEUP[PRO])
    channel.fail_when = channel.send_fails = None
    if not stopping:
        return
    if stopped == "refused":
        channel.fail_when = lambda _content, _kwargs: True
    elif stopped == "dropped":
        channel.send_fails = aiohttp.ServerDisconnectedError()
    else:
        def _picture_refused_text_dropped(content: Any, kwargs: dict[str, Any]) -> bool:
            if refuses_pictures(content, kwargs):
                return True
            raise aiohttp.ServerDisconnectedError()

        channel.fail_when = _picture_refused_text_dropped


@pytest.mark.parametrize(("start", "kind", "job"), [
    pytest.param(_lineup_asked, KIND, "post_lineup", id="a lineup asked"),
    pytest.param(_placements_approved, "season.approve", "refresh_lineup",
                 id="the placements approved"),
])
@pytest.mark.parametrize(("stopped", "failed"), [
    pytest.param("refused", f"({REFUSED}; Discord did not take the picture, and the text sent in "
                 "its place was refused too)", id="refused by Discord"),
    pytest.param("dropped", f"({UNREACHED}; it was posting the picture, and a further try posts "
                 "the text instead)", id="connection dropped"),
    pytest.param("text dropped", f"({UNREACHED}; Discord did not take the picture, and Discord "
                 "did not confirm the text sent in its place)",
                 id="the picture refused, connection dropped on its text"),
    pytest.param("not recorded", f"({NOT_RECORDED})", id="could not be recorded"),
])
async def test_a_stopped_lineup_s_notices_reach_the_log_once_when_it_is_retried(
    tmp_path, monkeypatch, start, kind, job, stopped, failed,
):
    """Pro's lineup posted by a change (asked of the queue, as a driver command asks it, or by the
    placements approved on `/season placements-review`), and the drawing the builder handed draws
    it as a PNG with two notices, Zara's flag and portrait each falling back. Pro's lineup channel
    refuses the picture and then the text, or the connection drops as the picture is sent, or as
    the text is sent after the picture was refused, or the picture is sent and the bot cannot
    record it, so the queue stops at the posting job. The stop notice names the kind of fault and
    what became of the picture and its text, and nothing of a picture that went out. The fault is
    lifted, and a Retry posts the lineup as text: the queue runs to the end, one new lineup
    stands, and the log channel holds the two notices once, in one line naming the lineup and Pro
    and carrying them grouped as the drawing handed them back, never lost with the stopped try.
    A picture Discord refused is told as posted as text, once. Where the change has
    a reply, it still lists both notices, grouped, under the lineup,
    linked to that line's message (#550)."""
    from tests.support.change_queue import queued_log_lines
    from tests.support.lineup_drawing import LineupDrawingStub

    png = tmp_path / "lineup.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    notices = ZARA_FALLBACKS
    league, asked = await start(
        tmp_path, monkeypatch,
        LineupDrawingStub(picture=png, by_division={PRO: {"notices": notices}}),
    )
    standing = set(league.channel(LINEUP[PRO]).messages)
    await _stop_the_lineup(league, stopped, kind=kind, job=job)

    await run_queue(league.bot)
    assert (await stopped_job(league.db_path))["name"] == job
    assert f" failed {failed}. The bot tries again" in _stop_notice(league)
    await _stop_the_lineup(league, stopped, False, kind=kind, job=job)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(set(league.channel(LINEUP[PRO]).messages) - standing) == 1
    logged = [*league.bot.log_channel.sent, *await queued_log_lines(league.db_path)]
    named = [line for line in logged if notices[0] in line]
    assert len(named) == 1, logged
    [line] = named
    assert f"| {logged_block('lineup — Pro', notices)}" in line, line
    refused = [line for line in logged if "Discord refused the picture" in line]
    assert len(refused) == (stopped in ("refused", "text dropped")), logged
    assert all("Lineup posted as text" in each for each in refused), logged
    if asked is not None:
        from tests.support.season_league import reply

        held = league.bot.log_channel.sent.index(line) + 1
        assert told_section(
            "lineup — Pro", f"https://discord.test/{held}", notices
        ) in reply(asked), reply(asked)


@pytest.mark.parametrize(("answers", "stopped", "why"), [
    pytest.param(dict(problem=PROBLEM), "refused", f"{PROBLEM}; correct the lineup template",
                 id="the league's fault, the text refused"),
    pytest.param(dict(problem=PROBLEM), "dropped", f"{PROBLEM}; correct the lineup template",
                 id="the league's fault, the connection dropped on the text"),
    pytest.param(dict(problem=PROBLEM), "not recorded", f"{PROBLEM}; correct the lineup template",
                 id="the league's fault, the text not recorded"),
    pytest.param(dict(fault=RuntimeError("KeyError: 7")), "refused",
                 "the bot hit an internal fault; the fault is in the bot, and its detail is in "
                 "the host's log", id="the bot's fault, the text refused"),
])
async def test_a_lineup_neither_drawn_nor_posted_as_text_stops_saying_why(
    tmp_path, monkeypatch, answers, stopped, why,
):
    """Pro's lineup asked of the queue, as a driver command asks it. It cannot be drawn, for a
    fault in its template or in the bot, and its text is refused, or the connection drops as it is
    sent, or it is sent and not recorded: the queue stops. The stop notice says why there is no
    picture, with what puts it right by where the fault lies, and what became of the text; it
    shows no raw error. Once the fault is lifted and Retry pressed, the lineup is posted as text
    and the line saying so is in the log channel once."""
    from tests.support.lineup_drawing import LineupDrawingStub

    league, _ = await _lineup_asked(tmp_path, monkeypatch, LineupDrawingStub(**answers))
    await _stop_the_lineup(league, stopped)

    await run_queue(league.bot)

    assert (await stopped_job(league.db_path))["name"] == "post_lineup"
    notice = _stop_notice(league)
    fault, became = TEXT_BECAME[stopped]
    assert (f" failed ({fault}; the picture could not be drawn ({why}), and {became}). "
            "The bot tries again") in notice
    assert "KeyError" not in notice

    await _stop_the_lineup(league, stopped, False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    told = [line for line in league.bot.log_channel.sent if "Lineup posted as text" in line]
    assert len(told) == 1, told


@pytest.mark.parametrize(("start", "member", "change", "divisions"), [
    pytest.param(_lineup_asked, "the bot", "posting the lineup of **Pro**", ("Pro",),
                 id="a lineup asked"),
    pytest.param(_review_approved, "`Alex` (`<@{member_id}>`)",
                 "✅ Approve on round 3's penalty review", ("Pro",), id="a review's sanction"),
    pytest.param(_placements_approved, "`Admin` (`<@{admin_id}>`)",
                 "the ✅ Approve button of `/season placements-review`", ("Pro", "Am"),
                 id="the placements approved"),
    pytest.param(_placements_confirmed, "`Admin` (`<@{admin_id}>`)",
                 "the ✅ Confirm placements button of `/season placements-review`",
                 ("Pro", "Am"), id="the placements confirmed mid-season"),
])
async def test_a_lineup_fallen_back_to_text_is_recorded_by_every_change_that_posts_it(
    tmp_path, monkeypatch, start, member, change, divisions,
):
    """Each change that posts a lineup, where the drawing the builder handed hands back the
    problem "the template has no rows" and the text stands in: each lineup it posts is posted as
    text, the queue does not stop, and the log channel names the problem once for each division,
    in that lineup's posting job's own "Lineup posted as text" line, opening with the member and
    the change it ran for, as every line does, naming the division and saying what puts it right. No reply names the problem or a
    lineup posted as text."""
    from tests.support.change_queue import MEMBER_ID
    from tests.support.lineup_drawing import LineupDrawingStub
    from tests.support.season_league import ADMIN_ID

    drawing = LineupDrawingStub(problem=PROBLEM)
    league, asked = await start(tmp_path, monkeypatch, drawing)

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(drawing.drawn) == len(divisions), drawing.drawn
    logged = list(league.bot.log_channel.sent)
    named = [line for line in logged if PROBLEM in line]
    assert len(named) == len(divisions), named
    for division in divisions:
        line = member.format(member_id=MEMBER_ID, admin_id=ADMIN_ID) + " | " + (
            POSTED_AS_TEXT.format(change=change, division=division, problem=PROBLEM)
        )
        assert sum(each.startswith(line) for each in named) == 1, named
    if asked is not None:
        from tests.support.season_league import reply

        told = reply(asked)
        for words in (PROBLEM, "posted as text"):
            assert words not in told, told


#: The posting job's line where the lineup fell back to text for a fault that is not the
#: league's: the problem in the words given, and the remedy by where the fault lies.
POSTED_AS_TEXT_BY_SOURCE = (
    "the bot | posting the lineup of **Pro** | Lineup posted as text\n"
    "  division: Pro\n"
    "  problem: {problem}\n"
    "  to put it right: {remedy}; once {once}, the picture is posted with the next change to "
    "the division's drivers"
)


@pytest.mark.parametrize(("answers", "problem", "remedy", "once"), [
    pytest.param(dict(fault=RuntimeError("KeyError: 7")), "the bot hit an internal fault",
                 "the fault is in the bot, and its detail is in the host's log", "it is cleared",
                 id="the drawing raising"),
    pytest.param(dict(problem="the bot hit an internal fault", fault_source="bot"),
                 "the bot hit an internal fault",
                 "the fault is in the bot, and its detail is in the host's log", "it is cleared",
                 id="a fault in the bot"),
    pytest.param(dict(problem="Inkscape is not installed on this host", fault_source="host"),
                 "Inkscape is not installed on this host",
                 "Inkscape is not installed on the machine running the bot, and the host must "
                 "install it", "it has",
                 id="the converter absent"),
])
async def test_a_lineup_whose_drawing_fails_says_what_puts_it_right_by_where_the_fault_lies(
    tmp_path, monkeypatch, answers, problem, remedy, once,
):
    """Pro's lineup asked of the queue, as a driver command asks it, while its drawing raises
    "KeyError: 7", comes back with a fault in the bot, or comes back with the converter absent.
    The lineup is posted as text and the queue does not stop; the "Lineup posted as text" line
    names the problem by its kind, never the raised words, and says what puts it right by where
    the fault lies: that the fault is the bot's and its detail in the host's log, or that the
    host must install Inkscape, then that the next change to the division's drivers posts the
    picture, and never to fix the template."""
    from leaguebot.core.models.fault_source import FaultSource
    from tests.support.lineup_drawing import LineupDrawingStub

    if "fault_source" in answers:
        answers = dict(answers, fault_source=FaultSource(answers["fault_source"]))
    league, _ = await _lineup_asked(tmp_path, monkeypatch, LineupDrawingStub(**answers))

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    logged = list(league.bot.log_channel.sent)
    assert not [line for line in logged if "KeyError" in line], logged
    assert not [line for line in logged if "fix the lineup template" in line], logged
    line = POSTED_AS_TEXT_BY_SOURCE.format(problem=problem, remedy=remedy, once=once)
    assert sum(each.startswith(line) for each in logged) == 1, logged


@pytest.mark.parametrize("form", ["text", "image"])
async def test_the_lineup_s_id_and_audit_are_saved_with_its_post(tmp_path, monkeypatch, form):
    """Once the post job is done, and before the deletion after it runs, the division records
    the new lineup and one `SIGNUP_LINEUP_POSTED` audit stands, written by the system, saying
    "image" where the lineup was a picture, and stamped at the queue's clock, moved an hour on
    from the host's."""
    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)
    if form == "image":
        _pictures_on(league, monkeypatch, tmp_path)
    league.clock.advance(hours=1)

    await _ask(league, PRO)
    await _run_lineup_through(league, "post_lineup")

    [(_sent, new)] = _lineup_events(league)
    assert await _lineup_id(league) == new
    assert OLD_LINEUP in league.channel(LINEUP[PRO]).messages, "the old lineup went too soon"
    [audit] = await _lineup_audits(league)
    assert audit["actor_name"] == "system"
    assert audit["timestamp"] == league.clock.now.isoformat()
    value = json.loads(audit["new_value"])
    assert value["division"] == "Pro"
    assert value.get("form") == ("image" if form == "image" else None)


async def test_an_old_lineup_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named(
    tmp_path,
):
    """The new lineup is posted; Discord refuses to delete the old one: the queue stops at the
    deletion, keeping the old lineup's link. Once a league admin discards it, the log channel's
    Discard line names the deletion not done, and both lineups stand."""
    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)
    league.channel(LINEUP[PRO]).messages[OLD_LINEUP].delete = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )

    await _ask(league, PRO)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "delete_replaced"
    assert OLD_LINEUP_LINK in str(stopped["result"])

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert "deleting the earlier lineup of **Pro**" in await _said(league)
    assert OLD_LINEUP in league.channel(LINEUP[PRO]).messages
    assert len([kind for kind, _ in _lineup_events(league) if kind == "send"]) == 1


async def test_a_stop_between_the_lineup_post_and_its_delete_deletes_the_old_one_on_restart(
    tmp_path,
):
    league = await ongoing_league(tmp_path)
    await _old_lineup_standing(league)
    await _ask(league, PRO)
    await _run_lineup_through(league, "post_lineup")
    assert OLD_LINEUP in league.channel(LINEUP[PRO]).messages

    await league.restart()
    await run_queue(league.bot)

    assert OLD_LINEUP not in league.channel(LINEUP[PRO]).messages
    assert len([kind for kind, _ in _lineup_events(league) if kind == "send"]) == 1
    assert [job["name"] for job in await _lineup_jobs(league) if job["done_at"]].count(
        "delete_replaced") == 1


async def test_a_lineup_step_with_no_channel_raises(tmp_path):
    """Pro's lineup channel was never set. The lineup job a review or an approval runs for Pro
    (`lineup_step`, through the real lineup poster) raises, naming the command that sets the
    channel, for the queue to stop on; nothing is posted."""
    from types import SimpleNamespace

    from leaguebot.framework.models.change import StepFailedOnDiscord
    from leaguebot.core.services.drivers.lineup_posting import lineup_step
    from tests.support.change_queue import in_a_job

    league = await ongoing_league(tmp_path)
    await league.write("UPDATE divisions SET lineup_channel_id = NULL WHERE id = ?", PRO)
    before = len(league.texts(LINEUP[PRO]))
    step = lineup_step(league.bot.lineup_poster, now=lambda: league.clock.now)
    ctx = SimpleNamespace(
        bot=league.bot, kept=[], step_payload={"division_id": PRO, "division_name": "Pro"},
        payload={}, tries=0,
    )

    with in_a_job(), pytest.raises(StepFailedOnDiscord, match="/division lineup-channel"):
        await step.run(ctx)

    assert len(league.texts(LINEUP[PRO])) == before


async def test_a_lineup_step_whose_images_switch_nobody_signed_up_for_raises(tmp_path):
    """The images module's switch reader was never signed up, so asking whether the lineup is drawn
    raises `SwitchNotSignedUp`. The lineup job for Pro (`lineup_step`, through the real lineup
    poster) raises it as a fault in the bot's assembly, rather than taking it for a picture that
    could not be drawn and posting the lineup as text."""
    from types import SimpleNamespace

    from leaguebot.core.services.drivers.lineup_posting import lineup_step
    from leaguebot.framework.services.switches.module_service import SwitchNotSignedUp
    from tests.support.change_queue import in_a_job

    league = await ongoing_league(tmp_path)
    before = len(league.texts(LINEUP[PRO]))
    poster = league.bot.lineup_poster
    poster._drawing = SimpleNamespace(
        lineup_wanted=AsyncMock(side_effect=SwitchNotSignedUp("images")),
    )
    step = lineup_step(poster, now=lambda: league.clock.now)
    ctx = SimpleNamespace(
        bot=league.bot, kept=[], step_payload={"division_id": PRO, "division_name": "Pro"},
        payload={}, tries=0,
    )

    with in_a_job(), pytest.raises(SwitchNotSignedUp, match="images"):
        await step.run(ctx)

    assert len(league.texts(LINEUP[PRO])) == before
