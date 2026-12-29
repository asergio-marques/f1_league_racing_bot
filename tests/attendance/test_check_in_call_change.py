"""A round's check-in call on the change queue (#439, slice 6b, C26): asked by its timer, a restart
or `/attendance post-check-in`, posted and recorded by the call's own jobs.

The league is `ongoing_league`'s with attendance on, its attendance service
reading the database: Pro (role 801) has Liam and Marco seated at Echo, its check-in channel is
603, and round 3's call already stands there as messages 7001 to 7003, Liam having accepted.
Pro's round 4 is moved to three days off, past the moment its call falls due (five days before)
and before its check-in deadline (two hours before), with no call posted for it yet. A test asks
the call of the queue as its timer does, as the bot (`ask_check_in_call`), and runs the queue.

A call refused, or whose check-in channel is unset, stops the queue; the stop notice says what is
left for the round, as an amendment's call already does. A call asked past its deadline is given up
by a job of its own; a call for a cancelled round, or with attendance off, is dropped. The restart
asks the queue for each call that fell due while the bot was down, before the queue starts, and
leaves alone a call already in hand; under test mode it asks none [ATT-TST-028].
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock

import discord
import pytest

from tests.support.change_queue import (
    acknowledgement,
    change_rows,
    discard_job,
    http_error,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
    updated_reply,
)
from tests.support.mentions import NOBODY, notified
from tests.support.season_league import (
    CALL_MESSAGES,
    DIVISIONS,
    LIAM,
    MARCO,
    PRO,
    SeasonLeague,
    attendance_from_the_database,
    long_check_in_posts,
    ongoing_league,
    profile_id,
    round_id,
    run_attendance_channel_command,
)
from tests.support.teams import reserve_team_has_a_role

KIND = "attendance.check_in.call"
CHECK_IN = DIVISIONS[PRO][3].checkin
ROUND_3 = round_id(PRO, 3)
ROUND_4 = round_id(PRO, 4)

#: What the stop notice says is left where no call stands and no answers are kept.
NOTHING_LEFT = (
    "no call stands, and no attendance rows are open for this round until this call is posted"
)
#: What the stop notice says the round comes to meanwhile [ATT-CAL-039].
COUNTS_NOTHING = "will count nothing against anyone"
#: What the log channel is told of a round whose call is given up [ATT-CAL-042].
COUNTS_NOTHING_GIVEN_UP = "the round counts nothing against anyone"



async def _call_league(tmp_path: Any, *, images: bool = False) -> SeasonLeague:
    """The league of the module docstring: round 4 three days off, no call posted for it."""
    league = await ongoing_league(tmp_path, attendance=True, images=images)
    attendance_from_the_database(league)
    await _round_4_in(league, timedelta(days=3))
    return league


async def _round_4_in(league: SeasonLeague, delta: timedelta) -> None:
    when = league.clock.now + delta
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_4)


async def _ask(league: SeasonLeague, round_: int = ROUND_4, **kwargs: Any) -> None:
    """Ask the queue for *round_*'s call as its timer does; the queue is not run."""
    from leaguebot.attendance.services.check_in.check_in_call import ask_check_in_call
    from leaguebot.framework.models.change import ChangeOrigin

    await ask_check_in_call(league.bot.change_queue, league.db_path, round_,
                            origin=ChangeOrigin.BOT, **kwargs)


def _sent(league: SeasonLeague) -> list[int]:
    """The ids of the messages posted in Pro's check-in channel, in order."""
    return [mid for kind, cid, mid in league.events if kind == "send" and cid == CHECK_IN]


async def _call_record(league: SeasonLeague, round_: int = ROUND_4) -> list[dict[str, Any]]:
    return await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", round_)


async def _answers(league: SeasonLeague, round_: int = ROUND_4) -> dict[int, str]:
    rows = await league.rows(
        "SELECT driver_profile_id, rsvp_status FROM driver_round_attendance WHERE round_id = ?",
        round_,
    )
    return {row["driver_profile_id"]: row["rsvp_status"] for row in rows}


async def _call_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == KIND]


async def _recover(league: SeasonLeague) -> None:
    """The restart's step for the calls that fell due while the bot was down, attendance's
    "missed check-in calls" start-up step as `start_up_steps(bot)` gives it, at the queue's
    moment; the queue is not started."""
    from leaguebot.attendance.wiring import start_up_steps

    await dict(start_up_steps(league.bot))["missed check-in calls"]()


def timer_of(league: SeasonLeague, kind: str) -> Any:
    """The handler attendance signs up for the check-in timer *kind* (`rsvp_notice`,
    `rsvp_last_notice`, `rsvp_deadline` or `rsvp_cleanup`), as the scheduler fires it, handed a
    round's id."""
    from leaguebot.attendance.wiring import register_scheduler_callbacks

    register_scheduler_callbacks(league.bot)
    return [call.args[1] for call in league.bot.scheduler_service.register_timer.call_args_list
            if call.args[0] == kind][-1]


# ---------------------------------------------------------------------------
# The call posted and recorded by its own jobs
# ---------------------------------------------------------------------------


async def test_the_timer_asks_for_the_call_and_the_queue_posts_it(tmp_path):
    """Nothing is posted as the call is asked; the queue posts it in Pro's check-in channel,
    pinging Pro's role."""
    league = await _call_league(tmp_path)

    await _ask(league)
    assert _sent(league) == []
    await run_queue(league.bot)

    [posted] = _sent(league)
    assert "<@&801>" in league.texts(CHECK_IN)[-1]
    assert [row["kind"] for row in await _call_changes(league)] == [KIND]
    assert await stopped_job(league.db_path) is None
    assert posted in league.channel(CHECK_IN).messages


async def test_the_call_s_record_saves_its_message_and_the_no_rsvp_rows_with_its_mark(tmp_path):
    """The call's message and channel, and a NO_RSVP row for each of Pro's seated drivers, are
    saved with the posting job's mark. The queue's clock is moved three minutes on, away from the
    host's, before the queue runs: the call is recorded as posted at the queue's clock."""
    league = await _call_league(tmp_path)

    await _ask(league)
    league.clock.advance(minutes=3)
    await run_queue(league.bot)

    [posted] = _sent(league)
    [row] = await _call_record(league)
    assert (row["message_id"], row["channel_id"]) == (str(posted), str(CHECK_IN))
    assert datetime.fromisoformat(row["posted_at"]) == league.clock.now
    assert await _answers(league) == {profile_id(LIAM): "NO_RSVP", profile_id(MARCO): "NO_RSVP"}
    [change] = await _call_changes(league)
    [post] = [step for step in await step_rows(league.db_path, change["id"])
              if step["name"] == "post_call"]
    assert post["done_at"] is not None


async def test_a_refused_call_stops_the_queue_saying_what_is_left(tmp_path):
    """Discord refuses the call: the queue stops at it, the stop notice saying that no call
    stands and no attendance rows are open, and the log naming what Discord said, and nothing
    is recorded. Once Discord takes it, the queue's next try posts it."""
    league = await _call_league(tmp_path)
    league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Permissions")

    await _ask(league)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "post_call"
    assert NOTHING_LEFT in league.log()
    assert COUNTS_NOTHING in league.log()
    assert await _call_record(league) == []
    assert await _answers(league) == {}
    assert "Missing Permissions" in league.log()

    league.channel(CHECK_IN).send_fails = None
    league.clock.advance(minutes=1)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(_sent(league)) == 1
    assert len(await _call_record(league)) == 1


async def test_a_retried_call_is_posted_as_text(tmp_path, monkeypatch):
    """Images on, the check-in graphic drawn. The first try is refused; the try that posts it
    carries no picture [ATT-CAL-025, ARC-PST-013]."""

    league = await _call_league(tmp_path, images=True)
    picture = tmp_path / "checkin.png"

    async def _attach(*_args: Any, **_kwargs: Any) -> tuple[discord.File | None, tuple[str, ...]]:
        picture.write_bytes(b"png")
        return discord.File(str(picture), filename="checkin.png"), ()

    drawing = AsyncMock(side_effect=_attach)
    monkeypatch.setattr(league.bot.image_drawing, "attach_check_in_call", drawing)
    league.channel(CHECK_IN).send_fails = http_error(status=500, text="Internal Server Error")

    await _ask(league)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is not None
    assert drawing.await_count >= 1

    league.channel(CHECK_IN).send_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(_sent(league)) == 1
    assert league.channel(CHECK_IN).files[-1] is None


async def test_a_call_whose_rsvp_channel_is_unset_stops_the_queue_naming_the_command(tmp_path):
    """Pro's check-in channel is unset: the queue stops at the call, naming
    `/attendance channel rsvp`, rather than the log channel being told and the call skipped."""
    league = await _call_league(tmp_path)
    await league.write(
        "UPDATE attendance_division_config SET rsvp_channel_id = NULL WHERE division_id = ?", PRO,
    )

    await _ask(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is not None
    assert "/attendance channel rsvp" in league.log()
    assert _sent(league) == []
    assert await _call_record(league) == []


async def test_a_stopped_call_lands_once_the_rsvp_channel_is_set_and_retried(tmp_path):
    """Set the channel, then Retry: the remedy the stop notice leads a manager to, end to end.

    Pro's check-in channel is unset, and round 4's call stops the queue at its post. Alex runs
    `/attendance channel rsvp` for Pro with channel 603 and is acknowledged; the queue runs. The
    setting does not wait behind the stopped call: it runs past it, saves 603 as Pro's check-in
    channel and tells Alex the channel was set, while the call still stops the league's lane.
    Alex presses Retry: the call lands once in 603, its record is saved, and nothing stops the
    queue."""
    league = await _call_league(tmp_path)
    await league.write(
        "UPDATE attendance_division_config SET rsvp_channel_id = NULL WHERE division_id = ?", PRO,
    )
    await _ask(league)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "post_call"

    manager = await run_attendance_channel_command(league, "rsvp", CHECK_IN)
    assert acknowledgement(manager).startswith("⏳ ")
    await run_queue(league.bot)

    assert "set to" in updated_reply(manager)
    [row] = await league.rows(
        "SELECT rsvp_channel_id FROM attendance_division_config WHERE division_id = ?", PRO,
    )
    assert int(row["rsvp_channel_id"]) == CHECK_IN
    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "post_call", "setting the channel ran the job"
    await retry_job(league.bot)

    assert len(_sent(league)) == 1
    assert len(await _call_record(league)) == 1
    assert await stopped_job(league.db_path) is None


async def test_a_call_whose_record_fails_removes_its_copy_before_the_next_try(tmp_path):
    """The call is posted but its record cannot be saved (the database refuses the row), so the
    queue stops with the message standing. On Retry, the copy is deleted before the call is
    posted again, and the second is the one recorded."""
    league = await _call_league(tmp_path)
    await league.write(
        "CREATE TRIGGER refuse_round_4_call BEFORE INSERT ON rsvp_embed_messages "
        f"WHEN NEW.round_id = {ROUND_4} BEGIN SELECT RAISE(ABORT, 'record refused'); END"
    )

    await _ask(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is not None
    [copy] = _sent(league)
    assert copy in league.channel(CHECK_IN).messages

    await league.write("DROP TRIGGER refuse_round_4_call")
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [_, posted] = _sent(league)
    assert ("delete", CHECK_IN, copy) in league.events
    assert league.events.index(("delete", CHECK_IN, copy)) < league.events.index(
        ("send", CHECK_IN, posted))
    [row] = await _call_record(league)
    assert row["message_id"] == str(posted)


@pytest.mark.parametrize("long", [
    pytest.param(False, id="one message each"),
    pytest.param(True, id="its last notice and announcement in two messages each"),
])
async def test_a_call_replacing_an_earlier_one_deletes_its_messages_as_jobs_after_it(
    tmp_path, long,
):
    """Round 3's call stands (7001 to 7003, Liam accepted). A call asked to replace it is posted
    first; then the earlier call, its last notice and its announcement are each deleted by a job
    of its own, every message of one that stands in two included (7012 and 7013). Liam's answer
    carries over, and the new call is the one recorded."""
    league = await _call_league(tmp_path)
    standing = await long_check_in_posts(league) if long else CALL_MESSAGES

    await _ask(league, ROUND_3, replacing=True)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [posted] = _sent(league)
    sent_at = league.events.index(("send", CHECK_IN, posted))
    for message_id in standing:
        assert league.events.index(("delete", CHECK_IN, message_id)) > sent_at
    [change] = await _call_changes(league)
    names = [step["name"] for step in await step_rows(league.db_path, change["id"])]
    assert names.count("delete_earlier") == len(CALL_MESSAGES)
    assert names.index("delete_earlier") > names.index("post_call")
    [row] = await _call_record(league, ROUND_3)
    assert row["message_id"] == str(posted)
    assert (await _answers(league, ROUND_3))[profile_id(LIAM)] == "ACCEPTED"


#: Pro's Reserve team, made by `_to_pro_s_reserve_team`.
PRO_RESERVE = 35


async def _to_pro_s_reserve_team(league: SeasonLeague, user_id: int) -> None:
    """Move *user_id*'s seat into Pro's Reserve team, making the team where it is missing: the
    placement stays committed, on the same seat, now the Reserve team's."""
    await league.write(
        "INSERT OR IGNORE INTO team_instances (id, division_id, name, full_name, max_seats, "
        "is_reserve) VALUES (?, ?, 'Reserve', 'Reserve', 6, 1)", PRO_RESERVE, PRO,
    )
    await league.write(
        "UPDATE team_seats SET team_instance_id = ?, seat_number = "
        "(SELECT COALESCE(MAX(seat_number), 0) + 1 FROM team_seats WHERE team_instance_id = ?) "
        "WHERE driver_profile_id = ?", PRO_RESERVE, PRO_RESERVE, profile_id(user_id),
    )


async def _seat_kinds(league: SeasonLeague, round_: int = ROUND_4) -> dict[int, str]:
    """The seat each driver's row for *round_* records, by profile."""
    rows = await league.rows(
        "SELECT driver_profile_id, seat_kind FROM driver_round_attendance WHERE round_id = ?",
        round_,
    )
    return {row["driver_profile_id"]: row["seat_kind"] for row in rows}


async def test_a_call_opens_each_driver_s_row_with_the_seat_they_hold(tmp_path):
    """The Reserve team has a role. Marco sits in Pro's Reserve team, Liam at Echo. Round 4's call opens Liam's row as
    full-time and Marco's as reserve. Liam is then moved to the Reserve team and the call reposted
    before its deadline: Liam's row is kept with the seat it was opened with, which only the
    deadline takes again."""
    league = await _call_league(tmp_path)
    await reserve_team_has_a_role(league.db_path)
    await _to_pro_s_reserve_team(league, MARCO)

    await _ask(league)
    await run_queue(league.bot)

    assert await _seat_kinds(league) == {profile_id(LIAM): "FULL_TIME",
                                         profile_id(MARCO): "RESERVE"}

    await _to_pro_s_reserve_team(league, LIAM)
    await _ask(league, replacing=True)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert len(_sent(league)) == 2
    assert await _seat_kinds(league) == {profile_id(LIAM): "FULL_TIME",
                                         profile_id(MARCO): "RESERVE"}


async def test_a_call_asked_past_its_deadline_gives_up_and_clears_the_answers(tmp_path):
    """Round 4 is an hour off, inside its two-hour deadline, and Liam's answer to an earlier call
    is kept. The call is not posted: a job gives it up, closing the round's check-in, clearing
    the answers and telling the log channel that the round counts nothing against anyone."""
    league = await _call_league(tmp_path)
    await _round_4_in(league, timedelta(hours=1))
    await league.write(
        "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
        "rsvp_status, seat_kind) VALUES (?, ?, ?, 'ACCEPTED', 'FULL_TIME')", ROUND_4, PRO, profile_id(LIAM),
    )

    await _ask(league)
    await run_queue(league.bot)

    assert _sent(league) == []
    assert await stopped_job(league.db_path) is None
    [round_] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", ROUND_4)
    assert round_["checkin_cleared"] == 1
    assert await _answers(league) == {}
    assert ("the round's check-in deadline passed before its call could be posted"
            in league.log())
    assert COUNTS_NOTHING_GIVEN_UP in league.log()
    [change] = await _call_changes(league)
    assert [step["name"] for step in await step_rows(league.db_path, change["id"])] == ["give_up"]


async def _an_answer_kept(league: SeasonLeague) -> None:
    """Liam's answer to an earlier call of round 4 is kept, no call standing."""
    await league.write(
        "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
        "rsvp_status, seat_kind) VALUES (?, ?, ?, 'ACCEPTED', 'FULL_TIME')",
        ROUND_4, PRO, profile_id(LIAM),
    )


@pytest.mark.parametrize("tried_by", ["a manager pressing Retry", "the bot's own next try"])
async def test_a_stopped_call_tried_again_past_its_deadline_is_given_up(tmp_path, tried_by):
    """Round 4 is three hours off, its deadline an hour away, and Liam's answer to an earlier call
    is kept. Discord refuses the call and the queue stops. An hour and ten minutes on, past the
    deadline, Discord would take it and the job is tried again: no call is posted, nobody is
    recorded as not having answered, Liam's answer is cleared, the round's check-in is closed, the
    log channel is told once that the round counts nothing against anyone, and the queue runs on
    [ATT-CAL-042, ATT-CAL-043, ATT-CAL-044]."""
    league = await _call_league(tmp_path)
    await _round_4_in(league, timedelta(hours=3))
    await _an_answer_kept(league)
    league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Permissions")
    await _ask(league)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "post_call"
    assert COUNTS_NOTHING_GIVEN_UP not in league.log()

    league.clock.advance(hours=1, minutes=10)
    league.channel(CHECK_IN).send_fails = None
    if tried_by == "a manager pressing Retry":
        await retry_job(league.bot)
    else:
        await run_queue(league.bot)

    assert _sent(league) == []
    assert await _call_record(league) == []
    assert await _answers(league) == {}
    assert await _checkin_cleared(league) == 1
    assert league.log().count(
        "the round's check-in deadline passed before its call could be posted") == 1
    assert COUNTS_NOTHING_GIVEN_UP in league.log()
    assert await stopped_job(league.db_path) is None
    assert [change["state"] for change in await _call_changes(league)] == ["DONE"]


async def test_a_call_whose_record_failed_is_taken_down_and_given_up_past_its_deadline(tmp_path):
    """Round 4 is three hours off, its deadline an hour away. The call is posted but its record
    cannot be saved, so the queue stops with the message standing. On Retry past the deadline the
    copy is deleted and no other is posted: the call is given up, and no answers are opened."""
    league = await _call_league(tmp_path)
    await _round_4_in(league, timedelta(hours=3))
    await league.write(
        "CREATE TRIGGER refuse_round_4_call BEFORE INSERT ON rsvp_embed_messages "
        f"WHEN NEW.round_id = {ROUND_4} BEGIN SELECT RAISE(ABORT, 'record refused'); END"
    )
    await _ask(league)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is not None
    [copy] = _sent(league)

    await league.write("DROP TRIGGER refuse_round_4_call")
    league.clock.advance(hours=1, minutes=10)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert ("delete", CHECK_IN, copy) in league.events
    assert _sent(league) == [copy]
    assert await _call_record(league) == []
    assert await _answers(league) == {}
    assert await _checkin_cleared(league) == 1
    assert COUNTS_NOTHING_GIVEN_UP in league.log()


@pytest.mark.parametrize("why", [
    "division cancelled", "attendance off", "called off, attendance off",
    "called off, season completed",
])
async def test_a_call_for_a_cancelled_round_or_with_attendance_off_is_dropped(tmp_path, why):
    """Once the call is asked, Pro is cancelled, round 4 with it; or attendance is switched off;
    or round 4 is called off on its own and then attendance switched off, or the season completed
    (#757): nothing is posted or recorded, not even a cancellation notice, and the queue does not
    stop. (A round called off on its own, its module on and its season running, is told at its
    call's moment instead: see
    `test_a_call_due_for_a_called_off_round_posts_the_cancellation_notice_instead`.)"""
    league = await _call_league(tmp_path)
    await _ask(league)
    if why == "division cancelled":
        await league.write("UPDATE rounds SET status = 'CANCELLED' WHERE id = ?", ROUND_4)
        await league.write("UPDATE divisions SET status = 'CANCELLED' WHERE id = ?", PRO)
    elif why == "attendance off":
        await league.switch("attendance", False)
    else:
        await _called_off(league)
        if why == "called off, attendance off":
            await league.switch("attendance", False)
        else:
            await league.write("UPDATE seasons SET status = 'COMPLETED', stage = 'COMPLETED'")

    await run_queue(league.bot)

    assert _sent(league) == []
    assert await _call_record(league) == []
    assert await _answers(league) == {}
    assert await stopped_job(league.db_path) is None


#: Round 4's check-in notice, posted in place of its call where the round was called off (#757).
ROUND_4_NOTICE = (
    "📢 **Round 4 Cancelled: Pro**\nRound 4 (Silverstone) has been cancelled. There is no "
    "check-in to answer for it, and nobody is charged for it."
)


async def _called_off(league: SeasonLeague, round_: int = ROUND_4) -> None:
    """*round_* was called off by `/round cancel`, its call never posted: recorded cancelled, not
    as not held, its division still running."""
    await league.write(
        "UPDATE rounds SET status = 'CANCELLED', not_held = 0 WHERE id = ?", round_
    )


async def _checkin_cleared(league: SeasonLeague) -> int:
    [round_] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", ROUND_4)
    return int(round_["checkin_cleared"])


async def test_a_call_due_for_a_called_off_round_posts_the_cancellation_notice_instead(tmp_path):
    """Pro's round 4 (Silverstone), three days off, was called off before its call was posted.
    Its kept call timer fires at the call's moment, handed round 4, and the queue runs: Pro's
    check-in channel gets the round's cancellation notice, word for word, silently and mentioning
    nobody, in place of the call; no call is recorded and no answers opened; the round's check-in
    is marked done, and the queue does not stop. The timer firing again posts nothing more."""
    from tests.support.season_league import _content

    league = await _call_league(tmp_path)
    await _called_off(league)

    await timer_of(league, "rsvp_notice")(ROUND_4)
    await run_queue(league.bot)

    assert league.texts(CHECK_IN) == [ROUND_4_NOTICE]
    [send] = league.channel(CHECK_IN).send.call_args_list
    assert _content(send) == ROUND_4_NOTICE
    assert send.kwargs.get("silent") is True
    assert notified(send.kwargs.get("allowed_mentions")) == NOBODY
    assert await _call_record(league) == []
    assert await _answers(league) == {}
    assert await _checkin_cleared(league) == 1
    assert await stopped_job(league.db_path) is None

    await timer_of(league, "rsvp_notice")(ROUND_4)
    await run_queue(league.bot)

    assert league.texts(CHECK_IN) == [ROUND_4_NOTICE]


async def test_a_called_off_round_s_notice_past_its_deadline_is_not_posted(tmp_path):
    """Pro's round 4 was called off before its call was posted, and is an hour off, inside its
    two-hour check-in deadline, when its kept call timer fires (the bot having been down). Nothing
    is posted in the check-in channel, and the log channel is not told the round counts nothing:
    the round's check-in is closed silently, so the notice is never owed again, and the queue does
    not stop."""
    league = await _call_league(tmp_path)
    await _round_4_in(league, timedelta(hours=1))
    await _called_off(league)

    await timer_of(league, "rsvp_notice")(ROUND_4)
    await run_queue(league.bot)

    assert _sent(league) == []
    assert COUNTS_NOTHING_GIVEN_UP not in league.log()
    assert await _checkin_cleared(league) == 1
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("tried_by, minutes, posted", [
    pytest.param("a manager pressing Retry", 70, False, id="a Retry past the deadline"),
    pytest.param("the bot's own next try", 70, False, id="the bot's next try past the deadline"),
    pytest.param("a manager pressing Retry", 30, True, id="a Retry before the deadline"),
])
async def test_a_called_off_round_s_stopped_notice_is_tried_again_only_until_its_deadline(
    tmp_path, tried_by, minutes, posted,
):
    """Pro's round 4 is three hours off, its check-in deadline an hour away, and was called off
    before its call was posted. Its kept call timer fires, Discord refuses the notice and the
    queue stops. *minutes* on, Discord would take it and the job is tried again: before the
    deadline the notice is posted; past it nothing is, and the log channel says the job was no
    longer due and was dropped, never that it went through. Either way the round's check-in is closed and the queue runs on [ATT-CAN-012]."""
    league = await _call_league(tmp_path)
    await _round_4_in(league, timedelta(hours=3))
    await _called_off(league)
    league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Access")
    await timer_of(league, "rsvp_notice")(ROUND_4)
    await run_queue(league.bot)
    job = await stopped_job(league.db_path)
    assert job is not None and job["name"] == "notify_checkin"
    assert await _checkin_cleared(league) == 0

    league.clock.advance(minutes=minutes)
    league.channel(CHECK_IN).send_fails = None
    if tried_by == "a manager pressing Retry":
        await retry_job(league.bot)
    else:
        await run_queue(league.bot)

    assert league.texts(CHECK_IN) == ([ROUND_4_NOTICE] if posted else [])
    assert await _checkin_cleared(league) == 1
    assert "cancellation notice | NOT POSTED" not in league.log()
    line = "it is no longer due, so it was dropped"
    assert (line in league.log()) is not posted
    assert ("went through" in league.log()) is posted
    assert await stopped_job(league.db_path) is None
    assert [change["state"] for change in await _call_changes(league)] == ["DONE"]


async def test_a_called_off_round_s_notice_overdue_at_a_restart_under_test_mode_is_left_to_advance(
    tmp_path,
):
    """Test mode is on. Pro's round 4 was called off before its call was posted, and its call's
    moment passed two days ago while the bot was down, its check-in deadline still ahead. As the
    bot starts again the kept call timer fires, handed round 4, and the queue runs: nothing is
    posted, the round's check-in is left open for `/test-mode advance` to post the notice in its
    turn, and the queue does not stop."""
    league = await _call_league(tmp_path)
    await league.set_test_mode(True)
    await _called_off(league)

    await timer_of(league, "rsvp_notice")(ROUND_4)
    await run_queue(league.bot)

    assert _sent(league) == []
    assert await _checkin_cleared(league) == 0
    assert await stopped_job(league.db_path) is None


#: How the log channel names round 4's check-in notice where it found no check-in channel set, or
#: a league admin discarded it, there being no command to reply to [COR-CAN-030]
#: (#757), naming the command that sets the channel (owner, #757, 2026-12-07).
NOTICE_UNSET = (
    "**Pro** — check-in channel: no channel is set; set one with `/attendance channel rsvp`"
)
NOTICE_DISCARDED = (
    "**Pro** — check-in channel: the notice could not be posted, and a league admin discarded it"
)


@pytest.mark.parametrize("fault", ["no channel set", "discarded"])
async def test_a_called_off_round_s_notice_finding_no_channel_or_discarded_is_named_in_the_log_alone(
    tmp_path, fault,
):
    """Pro's round 4, three days off, was called off before its call was posted, and Pro has no
    check-in channel set, or its check-in channel refuses every post. The kept call timer fires,
    handed round 4, and the queue runs; where the notice was refused, the queue stops at it and a
    league admin discards it. Nothing is posted in the check-in channel, the log channel names
    "**Pro** — check-in channel: no channel is set; set one with `/attendance channel rsvp`", or
    "**Pro** — check-in channel: the notice could not be posted, and a league admin discarded
    it", and the queue goes on."""
    league = await _call_league(tmp_path)
    await _called_off(league)
    if fault == "no channel set":
        await league.write(
            "UPDATE attendance_division_config SET rsvp_channel_id = NULL WHERE division_id = ?",
            PRO,
        )
    else:
        league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                         text="Missing Access")

    await timer_of(league, "rsvp_notice")(ROUND_4)
    await run_queue(league.bot)
    if fault == "discarded":
        stopped = await stopped_job(league.db_path)
        assert stopped is not None and stopped["name"] == "notify_checkin"
        await discard_job(league.bot)

    assert (NOTICE_UNSET if fault == "no channel set" else NOTICE_DISCARDED) in league.log()
    assert _sent(league) == []
    assert await _call_record(league) == []
    assert await stopped_job(league.db_path) is None


async def test_a_hand_posted_call_an_admin_discards_tells_the_manager_it_was_discarded(tmp_path):
    """A manager runs `/attendance post-check-in` for round 4, Discord refuses the call and a
    league admin discards it: the manager's acknowledgement is updated to say the call was
    discarded by an admin and not posted, naming `/attendance post-check-in` as the way to post
    it, never that it was no longer owed (core spec, how a change is carried out)."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from leaguebot.attendance.cogs.attendance_cog import AttendanceCog
    from tests.support.change_queue import member_interaction
    from tests.support.undecorate import undecorate

    league = await _call_league(tmp_path)
    league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Permissions")
    cog = AttendanceCog.__new__(AttendanceCog)
    cog.bot = league.bot
    interaction = member_interaction(league.bot)
    interaction.guild = league.guild
    interaction.command = SimpleNamespace(qualified_name="attendance post-check-in")
    interaction.followup.send.return_value = MagicMock(edit=AsyncMock())

    await undecorate(AttendanceCog.post_check_in)(cog, interaction, "Pro", 4)
    await run_queue(league.bot)
    assert await stopped_job(league.db_path) is not None
    await discard_job(league.bot)

    edits = interaction.followup.send.return_value.edit.await_args_list
    outcome = str(edits[-1].args[0] if edits[-1].args else edits[-1].kwargs.get("content", ""))
    assert outcome.startswith("⛔ The check-in call for round 4 of **Pro** was not posted")
    assert "a league admin discarded it" in outcome
    assert "/attendance post-check-in" in outcome
    assert "no longer owed" not in outcome
    assert _sent(league) == []
    assert await _call_record(league) == []


# ---------------------------------------------------------------------------
# The restart
# ---------------------------------------------------------------------------


async def test_the_start_up_asks_for_each_call_due_before_the_queue_starts(tmp_path):
    """Round 4's call fell due while the bot was down. The restart asks the queue for it and
    posts nothing itself; the queue then posts it."""
    league = await _call_league(tmp_path)

    await _recover(league)

    assert _sent(league) == []
    assert len(await _call_changes(league)) == 1
    await run_queue(league.bot)
    [posted] = _sent(league)
    [row] = await _call_record(league)
    assert row["message_id"] == str(posted)


async def test_the_start_up_leaves_a_call_in_hand_on_the_queue_alone(tmp_path):
    """Round 4's call was asked of the queue before the bot stopped, and has not run. The restart
    asks nothing more, and one call is posted."""
    league = await _call_league(tmp_path)
    await _ask(league)

    await _recover(league)

    assert len(await _call_changes(league)) == 1
    await run_queue(league.bot)
    assert len(_sent(league)) == 1


async def test_the_start_up_asks_no_late_call_under_test_mode(tmp_path):
    """Test mode is on: the restart asks for no late call, and posts none
    [ATT-TST-028]; `/test-mode advance` posts it in its turn."""
    league = await _call_league(tmp_path)
    await league.set_test_mode(True)

    await _recover(league)
    await run_queue(league.bot)

    assert await _call_changes(league) == []
    assert _sent(league) == []


async def test_a_call_timer_overdue_at_a_restart_under_test_mode_posts_no_late_call(tmp_path):
    """Test mode is on. Round 4's call fell due two days ago while the bot was down, its
    check-in deadline still ahead. As the bot starts again the call's timer fires, handed round 4,
    and the queue runs: no call is posted or recorded, the round's check-in is left open for
    `/test-mode advance` to post the call in its turn (core spec [COR-TST-040]), and the queue does
    not stop."""
    league = await _call_league(tmp_path)
    await league.set_test_mode(True)

    await timer_of(league, "rsvp_notice")(ROUND_4)
    await run_queue(league.bot)

    assert _sent(league) == []
    assert await _call_record(league) == []
    [round_] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", ROUND_4)
    assert round_["checkin_cleared"] == 0
    assert await stopped_job(league.db_path) is None
