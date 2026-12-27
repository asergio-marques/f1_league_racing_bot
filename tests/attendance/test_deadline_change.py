"""A round's check-in deadline on the change queue (#439, slice 6b, C30): asked by its timer and
the restart, run by jobs of its own — the reserves placed (`distribute`), the call's buttons
taken off (`lock_call`) and the placements announced (`announce`).

The league is `ongoing_league`'s with attendance on, its attendance service
reading the database: Pro has Liam and Marco seated at Echo (three seats), its check-in channel
is 603, and round 3's call stands there as message 7001 with its last notice 7002, Liam having
accepted and Marco not answered. Round 3 is moved to an hour off, so its two-hour check-in deadline
passed an hour ago; no announcement is recorded and the deadline is not marked as run. Where a
test needs reserves, Pro gains a Reserve team holding Rhea (user 105) and Sam (user 106).

A test asks the deadline of the queue as its timer does, as the bot (`ask_check_in_deadline`),
and runs the queue. The reserves are placed on the answers as they stood at the deadline (Q7);
the announcement goes to the division's check-in channel as it stands when the job runs
[ATT-RSV-032] and is recorded with that channel; a refused
lock or announcement stops the queue, and a discarded announcement is named and not posted again
(Q8).
"""
from __future__ import annotations

import inspect
import json
import re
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
    refuse_the_job,
    retry_job,
    run_queue,
    step_rows,
    stopped_job,
)
from tests.support.review_league import channel
from tests.support.season_league import (
    AM,
    CALL_MESSAGES,
    DIVISIONS,
    LIAM,
    MARCO,
    GOLF,
    PRO,
    SEASON_ID,
    SeasonLeague,
    attendance_from_the_database,
    ongoing_league,
    round_id,
    seat_many,
)
from tests.support.teams import reserve_team_has_a_role

KIND = "attendance.check_in.deadline"
CLEAN_UP_KIND = "attendance.check_in.clean_up"
CHECK_IN = DIVISIONS[PRO][3].checkin
#: The check-in channel Pro's is moved to.
MOVED = 608
ROUND_3 = round_id(PRO, 3)
CALL = CALL_MESSAGES[0]
#: Pro's Reserve team, and the two reserves seated in it.
RESERVE_TEAM = 39
RHEA, SAM = 105, 106
ECHO = 31
#: The seat a row of round 3 records, as `driver_round_attendance.seat_kind` holds it.
FULL_TIME, RESERVE, NOT_SEATED = "FULL_TIME", "RESERVE", "NOT_SEATED"
#: A driver placed at Echo after round 3's call, who never answered it.
LATE = 109


async def _league(tmp_path: Any, *, reserves: bool = True) -> SeasonLeague:
    """The league of the module docstring: round 3 an hour off, its deadline passed and not
    run, its call standing and nothing announced; the Reserve team holding a role unless
    *reserves* is False, the league then running without reserves."""
    league = await ongoing_league(tmp_path, attendance=True)
    if reserves:
        await reserve_team_has_a_role(league.db_path)
    attendance_from_the_database(league)
    when = league.clock.now + timedelta(hours=1)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_3)
    del league.channel(CHECK_IN).messages[CALL_MESSAGES[2]]
    await league.write("UPDATE rsvp_embed_messages SET distribution_msg_id = NULL "
                       "WHERE round_id = ?", ROUND_3)
    return league


def _deadline(league: SeasonLeague) -> Any:
    """Round 3's check-in deadline: two hours before the race, an hour ago."""
    return league.clock.now - timedelta(hours=1)


async def _reserves(league: SeasonLeague, *, rhea: Any, sam: Any = None) -> None:
    """Pro gains a Reserve team seating Rhea and Sam, each having accepted round 3's call at the
    moment given; with no moment for Sam, the team seats Rhea alone."""
    await league.write(
        "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, is_reserve) "
        "VALUES (?, ?, 'Reserve', 'Reserve', 2, 1)", RESERVE_TEAM, PRO,
    )
    reserves = [(RHEA, "Rhea", rhea)] + ([(SAM, "Sam", sam)] if sam is not None else [])
    for seat, (user_id, name, accepted) in enumerate(reserves, start=1):
        profile = user_id - 60
        await league.write(
            "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
            "VALUES (?, ?, 'ASSIGNED', 0)", profile, str(user_id),
        )
        await league.write(
            "INSERT INTO signup_records (created_at, season_id, discord_user_id, server_display_name) "
            "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, ?)", SEASON_ID, str(user_id), name,
        )
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
            "VALUES (?, ?, ?)", RESERVE_TEAM, seat, profile,
        )
        await league.write(
            "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
            "rsvp_status, accepted_at, seat_kind) VALUES (?, ?, ?, 'ACCEPTED', ?, 'RESERVE')",
            ROUND_3, PRO, profile, accepted.isoformat(),
        )


async def _placement(league: SeasonLeague, user_id: int) -> tuple[Any, int]:
    """The team a reserve was placed in, and whether they were put on standby."""
    [row] = await league.rows(
        "SELECT assigned_team_id, is_standby FROM driver_round_attendance "
        "WHERE round_id = ? AND driver_profile_id = ?", ROUND_3, user_id - 60,
    )
    return row["assigned_team_id"], row["is_standby"]


async def _ask(league: SeasonLeague) -> None:
    """Ask the queue for round 3's deadline as its timer does; the queue is not run."""
    from leaguebot.attendance.services.check_in.check_in_deadline import ask_check_in_deadline
    from leaguebot.framework.models.change import ChangeOrigin

    await ask_check_in_deadline(league.bot.change_queue, league.db_path, ROUND_3,
                                origin=ChangeOrigin.BOT)


def _sent(league: SeasonLeague, cid: int = CHECK_IN) -> list[int]:
    """The ids of the messages posted in channel *cid*, in order."""
    return [mid for kind, ch, mid in league.events if kind == "send" and ch == cid]


def _edited(league: SeasonLeague) -> list[int]:
    """The ids of the messages edited in Pro's check-in channel, in order."""
    return [mid for kind, ch, mid in league.events if kind == "edit" and ch == CHECK_IN]


async def _call_row(league: SeasonLeague) -> dict[str, Any]:
    [row] = await league.rows("SELECT * FROM rsvp_embed_messages WHERE round_id = ?", ROUND_3)
    return row


async def _deadline_changes(league: SeasonLeague) -> list[dict[str, Any]]:
    return [row for row in await change_rows(league.db_path) if row["kind"] == KIND]


def _refusing_edit(league: SeasonLeague, message_id: int) -> None:
    """Discord refuses every edit of *message_id* in Pro's check-in channel."""
    league.channel(CHECK_IN).messages[message_id].edit = AsyncMock(
        side_effect=http_error(discord.Forbidden, status=403, text="Missing Permissions")
    )


async def _restart_asks(league: SeasonLeague) -> list[int]:
    """Run the restart's recovery of check-in deadlines, attendance's "RSVP views and deadlines"
    start-up step as `start_up_steps(bot)` gives it at the queue's moment, returning the rounds
    whose deadline it asked of the queue."""
    import json

    from leaguebot.attendance.wiring import start_up_steps

    before = {row["id"] for row in await _deadline_changes(league)}
    await dict(start_up_steps(league.bot))["RSVP views and deadlines"]()
    return [json.loads(row["payload"])["round_id"] for row in await _deadline_changes(league)
            if row["id"] not in before]


async def _open_as(league: SeasonLeague, kinds: dict[int, str]) -> None:
    """Each driver's row of round 3 (by Discord id) records the seat given, as the call opened
    it."""
    for user_id, kind in kinds.items():
        await league.write(
            "UPDATE driver_round_attendance SET seat_kind = ? "
            "WHERE round_id = ? AND driver_profile_id = ?", kind, ROUND_3, user_id - 60,
        )


async def _seat_kinds(league: SeasonLeague) -> dict[int, str]:
    """The seat each row of round 3 records, by the driver's Discord id."""
    rows = await league.rows(
        "SELECT driver_profile_id, seat_kind FROM driver_round_attendance WHERE round_id = ?",
        ROUND_3,
    )
    return {row["driver_profile_id"] + 60: row["seat_kind"] for row in rows}


async def _seat(league: SeasonLeague, user_id: int, team_id: int, seat_number: int, *,
                division: int = PRO, committed: bool = True) -> None:
    """The driver's seat moved to *seat_number* of *team_id*, in *division*, the placement
    committed or not."""
    profile = user_id - 60
    await league.write(
        "UPDATE team_seats SET team_instance_id = ?, seat_number = ? WHERE driver_profile_id = ?",
        team_id, seat_number, profile,
    )
    await league.write(
        "UPDATE driver_season_assignments SET division_id = ?, committed = ? "
        "WHERE driver_profile_id = ?", division, int(committed), profile,
    )


async def _unseat(league: SeasonLeague, user_id: int, state: str) -> None:
    """The driver's seat freed and their placement gone, as a sack (state Not Signed Up) or a
    release (Unassigned) leaves them."""
    profile = user_id - 60
    await league.write("UPDATE team_seats SET driver_profile_id = NULL "
                       "WHERE driver_profile_id = ?", profile)
    await league.write("DELETE FROM driver_season_assignments WHERE driver_profile_id = ?",
                       profile)
    await league.write("UPDATE driver_profiles SET current_state = ? WHERE id = ?", state,
                       profile)


async def _placed_late(league: SeasonLeague) -> None:
    """A new driver placed in Echo's third seat after round 3's call, with no row for it."""
    await league.write(
        "INSERT INTO driver_profiles (id, discord_user_id, current_state, is_test_driver) "
        "VALUES (?, ?, 'ASSIGNED', 0)", LATE - 60, str(LATE),
    )
    await league.write(
        "INSERT INTO signup_records (created_at, season_id, discord_user_id, server_display_name) "
        "VALUES ('2026-01-01T00:00:00+00:00', ?, ?, 'Late')", SEASON_ID, str(LATE),
    )
    await league.write(
        "INSERT INTO team_seats (team_instance_id, seat_number, driver_profile_id) "
        "VALUES (?, 3, ?)", ECHO, LATE - 60,
    )


#: Each seat change a T9 case makes, by name.
_MOVES = {
    "moved to the Reserve team": lambda league: _seat(league, MARCO, RESERVE_TEAM, 3),
    "promoted": lambda league: _seat(league, RHEA, ECHO, 3),
    "sacked": lambda league: _unseat(league, MARCO, "NOT_SIGNED_UP"),
    "released": lambda league: _unseat(league, MARCO, "UNASSIGNED"),
    "moved to another division": lambda league: _seat(league, MARCO, GOLF, 2, division=AM),
    "moved to the Reserve team, not yet committed": lambda league: _seat(
        league, MARCO, RESERVE_TEAM, 3, committed=False),
    "placed after the call": _placed_late,
}


async def test_the_timer_asks_for_the_deadline_and_the_queue_distributes_locks_and_announces(
    tmp_path,
):
    """Nothing is edited or posted as the deadline is asked. The queue runs its jobs in order —
    `distribute`, `lock_call`, `announce` — taking the buttons off the call (7001) and posting
    one announcement in Pro's check-in channel, recorded on the call with the deadline marked
    as run: with no mark and no message, the deadline has not run, so it runs. The deadline
    timer's callback asks the queue rather than running the deadline. The queue's clock is moved
    three minutes on, away from the host's, before the queue runs: the deadline is marked as run
    at the queue's clock."""
    from leaguebot.attendance import wiring

    league = await _league(tmp_path)

    await _ask(league)
    assert _sent(league) == [] and _edited(league) == []
    league.clock.advance(minutes=3)
    await run_queue(league.bot)

    assert _edited(league) == [CALL]
    [posted] = _sent(league)
    row = await _call_row(league)
    assert row["distribution_msg_id"] == str(posted)
    assert datetime.fromisoformat(row["deadline_run_at"]) == league.clock.now
    [change] = await _deadline_changes(league)
    assert [step["name"] for step in await step_rows(league.db_path, change["id"])] == [
        "distribute", "lock_call", "announce",
    ]
    assert await stopped_job(league.db_path) is None
    assert "ask_check_in_deadline(" in inspect.getsource(wiring.register_scheduler_callbacks)


async def test_the_distribution_reads_the_answers_as_they_stood_at_the_deadline(tmp_path):
    """Q7: Rhea accepted half an hour before the deadline; Sam's acceptance was saved ten minutes
    after it, before the queue reached the deadline. Rhea is placed at Echo, which has a seat
    free and Marco unanswered; Sam is left out, neither placed nor on standby."""
    league = await _league(tmp_path)
    deadline = _deadline(league)
    await _reserves(league, rhea=deadline - timedelta(minutes=30),
                    sam=deadline + timedelta(minutes=10))

    await _ask(league)
    await run_queue(league.bot)

    assert await _placement(league, RHEA) == (ECHO, 0)
    assert await _placement(league, SAM) == (None, 0)
    assert await stopped_job(league.db_path) is None


async def test_placing_the_reserves_cannot_be_discarded(tmp_path):
    """Rhea accepted round 3's call half an hour before its deadline. The deadline is asked, and
    the save of its first job, which places the reserves, fails and stops the queue at
    `distribute`. A league admin's Discard on it is refused, saying the reserves of round 3 in Pro
    would never be placed; the queue stays stopped there, Rhea is not placed and the deadline is
    not marked as run. Once the fault is lifted, a Retry places Rhea at Echo, takes the call's
    buttons off and posts the announcement."""
    league = await _league(tmp_path)
    await _reserves(league, rhea=_deadline(league) - timedelta(minutes=30),
                    sam=_deadline(league) + timedelta(minutes=10))
    await refuse_the_job(league.db_path, KIND, "distribute", True)
    await _ask(league)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "distribute"

    refused = await discard_job(league.bot)

    assert acknowledgement(refused) == (
        "⛔ This job can't be discarded: without it the reserves of round 3 in **Pro** would "
        "never be placed. Fix what stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path))["id"] == stopped["id"]
    assert await _placement(league, RHEA) == (None, 0)
    assert (await _call_row(league))["deadline_run_at"] is None

    await refuse_the_job(league.db_path, KIND, "distribute", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert await _placement(league, RHEA) == (ECHO, 0)
    assert _edited(league) == [CALL]
    [posted] = _sent(league)
    assert (await _call_row(league))["distribution_msg_id"] == str(posted)


async def test_a_refused_lock_stops_the_queue_with_the_reserves_placed(tmp_path):
    """Rhea accepted before the deadline. Discord refuses to edit the call: the queue stops at
    `lock_call`, Rhea already placed at Echo and the deadline marked as run, and nothing is
    announced."""
    league = await _league(tmp_path)
    await _reserves(league, rhea=_deadline(league) - timedelta(minutes=30),
                    sam=_deadline(league) + timedelta(minutes=10))
    _refusing_edit(league, CALL)

    await _ask(league)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "lock_call"
    assert await _placement(league, RHEA) == (ECHO, 0)
    assert (await _call_row(league))["deadline_run_at"] is not None
    assert _sent(league) == []


async def test_a_refused_announcement_stops_the_queue_and_a_discard_names_it_leaving_the_placements(
    tmp_path,
):
    """Q8: Rhea accepted before the deadline. Discord refuses the announcement: the queue stops
    at `announce`, with Rhea placed and the call locked. A league admin discards it: the queue
    runs on, the log channel's line names the announcement as not posted, Rhea stays placed, and
    no announcement is recorded while the deadline stays marked as run."""
    league = await _league(tmp_path)
    await _reserves(league, rhea=_deadline(league) - timedelta(minutes=30),
                    sam=_deadline(league) + timedelta(minutes=10))
    league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Permissions")

    await _ask(league)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "announce"
    assert _edited(league) == [CALL]
    told_before = league.log()

    await discard_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert "announcement" in league.log()[len(told_before):].lower()
    assert await _placement(league, RHEA) == (ECHO, 0)
    row = await _call_row(league)
    assert row["distribution_msg_id"] is None
    assert row["deadline_run_at"] is not None


async def test_a_discarded_announcement_is_not_run_again_at_a_restart(tmp_path):
    """Discord refuses the announcement and a league admin discards it. The bot then starts
    again with the deadline past and no announcement recorded: the restart asks no deadline of
    the queue for round 3, its mark saying it ran."""
    league = await _league(tmp_path)
    league.channel(CHECK_IN).send_fails = http_error(discord.Forbidden, status=403,
                                                     text="Missing Permissions")
    await _ask(league)
    await run_queue(league.bot)
    await discard_job(league.bot)
    assert (await _call_row(league))["distribution_msg_id"] is None

    assert ROUND_3 not in await _restart_asks(league)


async def test_a_call_gone_completes_its_lock_with_a_line(tmp_path):
    """The call (7001) was deleted by hand before the queue reached the deadline: the lock
    finds it gone and completes, the queue does not stop, and the announcement is posted and
    recorded all the same."""
    league = await _league(tmp_path)
    del league.channel(CHECK_IN).messages[CALL]

    await _ask(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    [change] = await _deadline_changes(league)
    [lock] = [step for step in await step_rows(league.db_path, change["id"])
              if step["name"] == "lock_call"]
    assert lock["done_at"] is not None
    [posted] = _sent(league)
    assert (await _call_row(league))["distribution_msg_id"] == str(posted)


async def test_a_deadline_with_no_call_closes_the_check_in_and_asks_the_clean_up(tmp_path):
    """Round 3's call is off the record when the deadline is asked; its answers (Liam
    accepted, Marco not answered) are kept from it. A deadline closes the call standing, and with
    none there is nothing to close: the queue posts nothing in the check-in channel, an
    announcement no call would record and nothing would take down a day after the round, and it
    does not stop. The deadline clears the answers, the log channel saying once that the round
    counts nothing against anyone, as a restart past the deadline would, and asks the round's
    clean-up of the queue, which marks the check-in over."""
    league = await _league(tmp_path)
    await league.write("DELETE FROM rsvp_embed_messages WHERE round_id = ?", ROUND_3)

    await _ask(league)
    await run_queue(league.bot)

    assert _sent(league) == []
    assert await league.rows(
        "SELECT * FROM driver_round_attendance WHERE round_id = ?", ROUND_3
    ) == []
    assert league.log().count("nothing against anyone") == 1
    assert CLEAN_UP_KIND in [row["kind"] for row in await change_rows(league.db_path)]
    [row] = await league.rows("SELECT checkin_cleared FROM rounds WHERE id = ?", ROUND_3)
    assert row["checkin_cleared"] == 1
    assert await stopped_job(league.db_path) is None


async def test_the_start_up_leaves_a_deadline_in_hand_alone(tmp_path):
    """Round 3's deadline is asked of the queue and has not yet run when the bot starts again:
    the restart asks no second deadline for it, and the queue then runs the first, once."""
    league = await _league(tmp_path)
    await _ask(league)

    assert ROUND_3 not in await _restart_asks(league)
    await run_queue(league.bot)

    assert len(await _deadline_changes(league)) == 1
    assert len(_sent(league)) == 1


async def test_the_announcement_goes_to_the_division_s_current_check_in_channel_and_is_recorded_with_it(
    tmp_path,
):
    """Decision 13: Pro's check-in channel was moved to 608 after round 3's call was posted in
    603. The call is locked where it stands, in 603; the announcement goes to 608 and is
    recorded with 608 as its channel, so that the round's clean-up deletes it from there."""
    league = await _league(tmp_path)
    moved = league._recording(channel(MOVED, league.events))
    moved.guild = league.guild
    league.channels[MOVED] = moved
    await league.write(
        "UPDATE attendance_division_config SET rsvp_channel_id = ? WHERE division_id = ?",
        str(MOVED), PRO,
    )

    await _ask(league)
    await run_queue(league.bot)

    assert _edited(league) == [CALL]
    assert _sent(league) == []
    [posted] = _sent(league, MOVED)
    row = await _call_row(league)
    assert (row["distribution_msg_id"], row["distribution_channel_id"]) == (
        str(posted), str(MOVED),
    )


@pytest.mark.xfail(strict=True,
                   reason="#1117: a long announcement is one message, which Discord would refuse")
async def test_a_long_reserve_announcement_keeps_every_message_for_the_clean_up(tmp_path):
    """Sixty test drivers sit in Pro's Reserve team beside Rhea, and all have accepted round 3's
    call: the announcement of where each was placed runs past 2,000 characters. It is posted as
    several messages, every reserve's line whole, and the call keeps all of them. The round's
    clean-up, a day after the race, takes every one down."""
    from leaguebot.attendance.services.check_in.check_in_clean_up import ask_check_in_clean_up
    from leaguebot.framework.models.change import ChangeOrigin

    league = await _league(tmp_path)
    accepted = _deadline(league) - timedelta(hours=1)
    await _reserves(league, rhea=accepted)
    reserves = await seat_many(league, 60, team=RESERVE_TEAM, round_=ROUND_3, answer="ACCEPTED",
                               accepted_at=accepted.isoformat(), kind=RESERVE)

    await _ask(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    posted = _sent(league)
    assert len(posted) > 1
    texts = [league.channel(CHECK_IN).messages[each].content for each in posted]
    assert all(len(text) <= 2000 for text in texts)
    lines = [line for text in texts for line in text.split("\n")]
    for number, driver in enumerate(reserves, start=1):
        [line] = [line for line in lines if f"<@{driver}>" in line]
        assert re.fullmatch(
            rf"  <@{driver}> \(Test Driver {number}\) (→ \*\*.+\*\*|— \*\*Standby\*\* .+)", line
        ), line
    row = await _call_row(league)
    assert json.loads(row["distribution_msg_ids"]) == posted
    assert row["distribution_channel_id"] == str(CHECK_IN)

    when = league.clock.now - timedelta(hours=25)
    await league.write("UPDATE rounds SET scheduled_at = ? WHERE id = ?",
                       when.astimezone(timezone.utc).isoformat(), ROUND_3)
    await ask_check_in_clean_up(league.bot.change_queue, league.db_path, ROUND_3,
                                origin=ChangeOrigin.BOT)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert not set(posted) & set(league.channel(CHECK_IN).messages)


@pytest.mark.xfail(strict=True,
                   reason="#1117: a long announcement is one message, which Discord would refuse")
async def test_a_long_reserve_announcement_refused_part_way_stands_once_after_a_retry(tmp_path):
    """Sixty test drivers sit in Pro's Reserve team beside Rhea, and all have accepted round 3's
    call. Discord takes the announcement's first message, refuses its second and will not delete
    the first: the queue stops with the first standing and nothing recorded. Once Discord answers
    and a league manager presses Retry, that message is deleted before the announcement is posted:
    the whole of it stands once, every reserve named once, and the call keeps its messages
    alone."""
    league = await _league(tmp_path)
    accepted = _deadline(league) - timedelta(hours=1)
    await _reserves(league, rhea=accepted)
    reserves = await seat_many(league, 60, team=RESERVE_TEAM, round_=ROUND_3, answer="ACCEPTED",
                               accepted_at=accepted.isoformat(), kind=RESERVE)
    check_in = league.channel(CHECK_IN)
    check_in.fail_when = lambda _content, _kwargs: bool(_sent(league))
    check_in.message_delete_fails = http_error(text="Discord is down")

    await _ask(league)
    await run_queue(league.bot)

    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "announce"
    [first] = _sent(league)
    assert first in check_in.messages
    assert (await _call_row(league))["distribution_msg_ids"] is None

    check_in.fail_when = None
    check_in.message_delete_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert first not in check_in.messages
    posted = _sent(league)[1:]
    assert league.events.index(("delete", CHECK_IN, first)) < league.events.index(
        ("send", CHECK_IN, posted[0]))
    texts = [check_in.messages[each].content for each in posted]
    for driver in reserves:
        assert sum(text.count(f"<@{driver}>") for text in texts) == 1
    assert json.loads((await _call_row(league))["distribution_msg_ids"]) == posted


@pytest.mark.parametrize("queue_ran_first", [
    pytest.param(False, id="the timer asks before the queue runs"),
    pytest.param(True, id="the timer asks after the queue has run"),
])
async def test_a_deadline_missed_asked_by_the_restart_and_its_timer_announces_once(
    tmp_path, queue_ran_first,
):
    """Round 3's deadline passed an hour ago while the bot was down, its timer armed with no
    lateness limit. The bot comes back: attendance's start-up step for check-in deadlines asks
    for it, and its timer, firing as the scheduler is resumed, asks for it too, either while the
    restart's ask still waits on the queue or once the queue has run it. Pro's check-in channel
    is sent one reserve announcement, and the queue holds one deadline change for round 3."""
    from leaguebot.attendance.wiring import start_up_steps

    league = await _league(tmp_path)

    await dict(start_up_steps(league.bot))["RSVP views and deadlines"]()
    if queue_ran_first:
        await run_queue(league.bot)
    await _ask(league)
    await run_queue(league.bot)

    assert len(_sent(league)) == 1
    assert len(await _deadline_changes(league)) == 1
    assert (await _call_row(league))["deadline_run_at"] is not None


@pytest.mark.parametrize("move, after_run, who, kind", [
    pytest.param("moved to the Reserve team", False, MARCO, RESERVE, id="full-timer moved to reserve"),
    pytest.param("promoted", False, RHEA, FULL_TIME, id="reserve promoted"),
    pytest.param("sacked", False, MARCO, NOT_SEATED, id="sacked"),
    pytest.param("released", False, MARCO, NOT_SEATED, id="released"),
    pytest.param("moved to another division", False, MARCO, NOT_SEATED, id="moved to Am"),
    pytest.param("moved to the Reserve team, not yet committed", False, MARCO, NOT_SEATED,
                 id="moved into an uncommitted seat"),
    pytest.param("moved to the Reserve team", True, MARCO, FULL_TIME, id="moved after the run"),
    pytest.param("placed after the call", False, LATE, None, id="placed late, never answered"),
])
async def test_the_deadline_records_the_seat_each_driver_holds_then(
    tmp_path, move, after_run, who, kind,
):
    """Round 3's call opened Liam's and Marco's rows full-time and Rhea's and Sam's as reserves.
    Marco accepted twenty minutes before the deadline, his answer kept in the round's history,
    and Rhea half an hour before it. One seat change is made before the deadline is asked
    (or, in one case, after its run), and the deadline runs.

    The deadline records each row with the seat its driver holds then, counting committed
    placements only: Marco moved to the Reserve team is recorded a reserve and placed at Echo;
    Rhea promoted into Echo is recorded full-time; Marco sacked, released, moved to Am or moved
    into a seat not yet committed holds no seat in Pro and is recorded not seated, his row and
    its answers kept; moved into a Reserve-team seat not yet committed, he is neither placed nor
    put on standby and the distribution post does not name him, a placement not yet committed
    being no seat for the distribution [ATT-RSV-014]. A move after the run changes
    nothing. A driver placed after the call who never answered is given no row. Every other row keeps the seat it opened with."""
    league = await _league(tmp_path)
    deadline = _deadline(league)
    await _reserves(league, rhea=deadline - timedelta(minutes=30),
                    sam=deadline + timedelta(minutes=10))
    await league.write(
        "UPDATE driver_round_attendance SET rsvp_status = 'ACCEPTED', accepted_at = ? "
        "WHERE round_id = ? AND driver_profile_id = ?",
        (deadline - timedelta(minutes=20)).isoformat(), ROUND_3, MARCO - 60,
    )
    [max_row] = await league.rows(
        "SELECT id FROM driver_round_attendance WHERE round_id = ? AND driver_profile_id = ?",
        ROUND_3, MARCO - 60,
    )
    await league.write(
        "INSERT INTO check_in_answers (attendance_id, answer, answered_at) "
        "VALUES (?, 'ACCEPTED', ?)", max_row["id"], (deadline - timedelta(minutes=20)).isoformat(),
    )
    await _open_as(league, {LIAM: FULL_TIME, MARCO: FULL_TIME, RHEA: RESERVE, SAM: RESERVE})

    if not after_run:
        await _MOVES[move](league)
    await _ask(league)
    await run_queue(league.bot)
    if after_run:
        await _MOVES[move](league)

    expected = {LIAM: FULL_TIME, MARCO: FULL_TIME, RHEA: RESERVE, SAM: RESERVE}
    if kind is not None:
        expected[who] = kind
    assert await _seat_kinds(league) == expected
    assert [row["rsvp_status"] for row in await league.rows(
        "SELECT rsvp_status FROM driver_round_attendance WHERE id = ?", max_row["id"],
    )] == ["ACCEPTED"]
    assert len(await league.rows(
        "SELECT id FROM check_in_answers WHERE attendance_id = ?", max_row["id"],
    )) == 1
    if (move, after_run) == ("moved to the Reserve team", False):
        assert await _placement(league, MARCO) == (ECHO, 0)
    if (move, after_run) == ("moved to the Reserve team, not yet committed", False):
        assert await _placement(league, MARCO) == (None, 0)
        [posted] = _sent(league)
        assert f"<@{MARCO}>" not in league.channel(CHECK_IN).messages[posted].content
    assert await stopped_job(league.db_path) is None


@pytest.mark.parametrize("promote_rhea", [
    pytest.param(True, id="Rhea promoted and Liam moved"),
    pytest.param(False, id="Liam moved"),
])
@pytest.mark.parametrize("asker", ["timer", "restart", "advance"])
async def test_the_deadline_reads_the_seats_as_they_stood_when_it_fell_due(
    tmp_path, asker, promote_rhea,
):
    """Rhea and Sam, reserves, accepted round 3's call before its deadline; Liam accepted and
    Marco did not answer, both at Echo, which has a seat empty. The deadline is asked, by its
    timer, by the restart or by `/test-mode advance`, and before the queue reaches it Liam is
    moved to the Reserve team and, in one case, Rhea promoted into Echo's empty seat.

    The deadline goes by the seats as they stood when it was asked: Rhea and Sam are both
    placed at Echo (Marco's unanswered seat and the empty one), Liam is not placed, and every
    row records the seat held at the ask: Liam and Marco full-time, Rhea and Sam reserves. The
    post names the two reserves placed at Echo and no team still short: at the ask Echo
    had two gaps and two reserves placed in it, where by the seats at the run, with Liam gone,
    it would have three."""
    league = await _league(tmp_path)
    deadline = _deadline(league)
    await _reserves(league, rhea=deadline - timedelta(minutes=30),
                    sam=deadline - timedelta(minutes=20))
    await _open_as(league, {LIAM: FULL_TIME, MARCO: FULL_TIME, RHEA: RESERVE, SAM: RESERVE})

    if asker == "timer":
        await _ask(league)
    elif asker == "restart":
        assert ROUND_3 in await _restart_asks(league)
    else:
        from tests.core.test_test_mode_advance import _ask_as_advance

        await _ask_as_advance(league, 7, ROUND_3, 3)
    if promote_rhea:
        await _seat(league, RHEA, ECHO, 3)
    await _seat(league, LIAM, RESERVE_TEAM, 3)
    await run_queue(league.bot)

    assert await _placement(league, RHEA) == (ECHO, 0)
    assert await _placement(league, SAM) == (ECHO, 0)
    assert await _placement(league, LIAM) == (None, 0)
    assert await _seat_kinds(league) == {
        LIAM: FULL_TIME, MARCO: FULL_TIME, RHEA: RESERVE, SAM: RESERVE,
    }
    assert await stopped_job(league.db_path) is None
    [posted] = _sent(league)
    assert league.channel(CHECK_IN).messages[posted].content == (
        "📋 **Reserve Distribution Results**\n"
        f"  <@{RHEA}> → **Echo Racing**\n"
        f"  <@{SAM}> → **Echo Racing**"
    )


async def test_the_announcement_names_the_reserves_by_their_seats_at_the_deadline(tmp_path):
    """Rhea and Sam, reserves, accepted round 3's call before its deadline, and the deadline
    places both at Echo. Discord refuses the announcement, so the queue stops there; Rhea is
    then promoted into Echo's empty seat, Discord is reachable again, and a league admin
    presses Retry. The announcement names both reserves, Rhea first, each placed at Echo
    Racing, as they stood at the deadline, and mentions both."""
    league = await _league(tmp_path)
    deadline = _deadline(league)
    await _reserves(league, rhea=deadline - timedelta(minutes=30),
                    sam=deadline - timedelta(minutes=20))
    checkin = league.channel(CHECK_IN)
    checkin.send_fails = http_error(discord.Forbidden, status=403, text="Missing Permissions")
    await _ask(league)
    await run_queue(league.bot)
    stopped = await stopped_job(league.db_path)
    assert stopped is not None and stopped["name"] == "announce"

    await _seat(league, RHEA, ECHO, 3)
    checkin.send_fails = None
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    [posted] = _sent(league)
    assert checkin.messages[posted].content == (
        "📋 **Reserve Distribution Results**\n"
        f"  <@{RHEA}> → **Echo Racing**\n"
        f"  <@{SAM}> → **Echo Racing**"
    )


async def test_a_seat_held_on_a_placement_not_yet_committed_is_a_vacancy_at_the_deadline(tmp_path):
    """Echo has two seats: Liam holds one and accepted round 3's call; Marco holds the other on
    a placement not yet committed, his acceptance given twenty minutes before the deadline while
    he was committed. Rhea, the one reserve and committed, accepted half an hour before it.

    A placement not yet committed is no seat for the distribution ([ATT-RSV-014], core
    spec :383): Marco's seat is empty for the round, so Rhea is placed at Echo, the post names
    her there and no team short, and Marco is neither placed nor on standby, his row recorded as
    holding no seat."""
    league = await _league(tmp_path)
    deadline = _deadline(league)
    await league.write("UPDATE team_instances SET max_seats = 2 WHERE id = ?", ECHO)
    await _reserves(league, rhea=deadline - timedelta(minutes=30))
    await league.write(
        "UPDATE driver_round_attendance SET rsvp_status = 'ACCEPTED', accepted_at = ? "
        "WHERE round_id = ? AND driver_profile_id = ?",
        (deadline - timedelta(minutes=20)).isoformat(), ROUND_3, MARCO - 60,
    )
    await _open_as(league, {LIAM: FULL_TIME, MARCO: FULL_TIME, RHEA: RESERVE})
    await league.write("UPDATE driver_season_assignments SET committed = 0 "
                       "WHERE driver_profile_id = ?", MARCO - 60)

    await _ask(league)
    await run_queue(league.bot)

    assert await _placement(league, RHEA) == (ECHO, 0)
    assert await _placement(league, MARCO) == (None, 0)
    assert (await _seat_kinds(league))[MARCO] == NOT_SEATED
    assert await stopped_job(league.db_path) is None
    [posted] = _sent(league)
    assert league.channel(CHECK_IN).messages[posted].content == (
        "📋 **Reserve Distribution Results**\n"
        f"  <@{RHEA}> → **Echo Racing**"
    )


async def test_a_league_without_reserves_closes_the_check_in_and_posts_nothing(tmp_path):
    """The Reserve team has no role, so the league runs without reserves. Liam accepted round 3's
    call and Marco never answered it, so Echo is short, and Liam's row of the round records a
    Reserve seat. The deadline falls and the queue runs it: the call's buttons are taken off, each
    driver's row records the full-time seat they hold, and the call is marked as run at the queue's
    clock. Nothing is posted, neither a placement nor the teams still short, and no announcement is
    recorded."""
    league = await _league(tmp_path, reserves=False)
    await _open_as(league, {LIAM: RESERVE})

    await _ask(league)
    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _edited(league) == [CALL]
    assert _sent(league) == []
    row = await _call_row(league)
    assert datetime.fromisoformat(row["deadline_run_at"]) == league.clock.now
    assert row["distribution_msg_id"] is None
    assert await _seat_kinds(league) == {LIAM: FULL_TIME, MARCO: FULL_TIME}


async def test_a_reserve_role_set_after_the_deadline_fell_changes_nothing_of_it(tmp_path):
    """Round 3's deadline falls while the Reserve team has no role. Before the queue reaches it, the
    Reserve team is given a role and Rhea, who had accepted the call half an hour before the
    deadline, is seated in it. The queue runs the deadline as the league stood when it fell due:
    the call is locked and marked as run, Rhea is neither placed nor on standby, and nothing is
    posted."""
    league = await _league(tmp_path, reserves=False)
    await _ask(league)
    await reserve_team_has_a_role(league.db_path)
    await _reserves(league, rhea=_deadline(league) - timedelta(minutes=30))

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _edited(league) == [CALL]
    assert (await _call_row(league))["deadline_run_at"] is not None
    assert await _placement(league, RHEA) == (None, 0)
    assert _sent(league) == []


async def test_closing_the_check_in_of_a_league_without_reserves_cannot_be_discarded(tmp_path):
    """The Reserve team has no role. The save of round 3's deadline fails and stops the queue at
    `distribute`. The log channel's notice names the job as closing the check-in of round 3 in
    Pro, and a league admin's Discard is refused, saying that check-in would never be closed; the
    queue stays stopped there. Once the fault is lifted, a Retry takes the call's buttons off and
    posts nothing."""
    league = await _league(tmp_path, reserves=False)
    await refuse_the_job(league.db_path, KIND, "distribute", True)
    await _ask(league)
    await run_queue(league.bot)

    [notice] = [line for line in league.bot.log_channel.sent if "The queue is stopped at" in line]
    assert ": closing the check-in of round 3 in **Pro** for " in notice
    refused = await discard_job(league.bot)
    assert acknowledgement(refused) == (
        "⛔ This job can't be discarded: without it the check-in of round 3 in **Pro** would "
        "never be closed. Fix what stopped it and press **Retry**."
    )
    assert (await stopped_job(league.db_path))["name"] == "distribute"

    await refuse_the_job(league.db_path, KIND, "distribute", False)
    await retry_job(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _edited(league) == [CALL]
    assert _sent(league) == []


async def test_a_deadline_queued_before_the_bot_recorded_its_reserves_is_still_run(tmp_path):
    """Round 3's deadline waits on the queue with a reading of the committed seats alone, as the
    bot queued it before it recorded whether the league ran with reserves. The queue runs it as a
    league with reserves: the call's buttons are taken off and the placements announced."""
    league = await _league(tmp_path)
    await _ask(league)
    await league.write(
        "UPDATE queued_changes SET payload = "
        "json_remove(payload, '$.seats_at_deadline.runs_reserves') WHERE kind = ?", KIND,
    )

    await run_queue(league.bot)

    assert await stopped_job(league.db_path) is None
    assert _edited(league) == [CALL]
    [posted] = _sent(league)
    assert (await _call_row(league))["distribution_msg_id"] == str(posted)
