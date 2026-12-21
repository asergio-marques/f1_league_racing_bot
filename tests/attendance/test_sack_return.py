"""A driver auto-sacked and seated again in the division (#840, slice 3).

A driver removed by an auto-sack and seated again in the division the sack came through has their
total there set, by the save that commits the seat that seats them again (a confirmation of
placements, a seat confirmed at once, or a move into the division), to the lower of their total
as the sheet shows it and the auto-sack limit then set, less one. The rows the figure is held on,
from the driver's latest scored row through the last round raced before the return, carry it as
`total_cap`, and the noted row the moment of the return as `sack_returned_at`. The change is
recorded as an `ATTENDANCE_TOTAL_SET` audit entry and stated beneath the placement's log line.

The league is `ongoing_league`'s with attendance on: Pro's round 1 is final, raced 30 days ago,
round 2 raced 3 days ago and awaiting its report verdicts, rounds 3 and 4 not run and 90 and 120
days ahead. The penalties are 1 for no check-in, 2 for an absence and 4 for a no-show, and the
auto-sack limit is 6. Max (102, profile 42) is on 7 in Pro: 3 at round 1 (no check-in, absent)
and 4 at round 2 (accepted, no-show), his round-2 row noting the auto-sack that removed him; he is
Not Signed Up and holds no seat. Lewis (101, profile 41) is on 2: 2 at round 1 (tentative,
absent), nought at round 2. Each test pins "now" through the league's queue clock.
"""
from __future__ import annotations

from datetime import timedelta, timezone

import pytest

from leaguebot.framework.db.database import get_connection
from tests.support.change_queue import run_queue
from tests.support.season_league import (
    ADMIN_ID,
    AM,
    AM_ROLE,
    FERRARI,
    LEWIS,
    MAX,
    MCLAREN,
    MCLAREN_ROLE,
    PRO,
    SEASON_ID,
    ongoing_league,
    post_mid_season_review,
    press_approve,
    profile_id,
    round_id,
)
from tests.support.settings_league import audit_rows, log_lines

_XFAIL = ("#840: the line stating a total set at a return names the driver by mention alone, "
          "not by their name on the server and then their mention")

#: Pro's Reserve team, made by `_confirmed_into` where Max goes back as a reserve.
PRO_RESERVE = 35

#: The kind of the audit entry a total set at a return writes.
_TOTAL_SET = "ATTENDANCE_TOTAL_SET"

#: Each way back into Pro: the header of the change's log line.
_HEADERS = {
    "confirmation": "| /season placements-review | Confirmed",
    "reserve": "| /season placements-review | Confirmed",
    "assign": "| /driver assign |",
    "assign-bulk": "| /driver assign-bulk |",
    "move": "| /driver move |",
}


def _detail(total: int, was: int, limit: int) -> str:
    """The line beneath the placement's log line stating Max's total set in Pro, naming him as
    every log line names a member: his name on the server, then his mention in code."""
    return (
        f"attendance total in Pro: Max (`<@{MAX}>`) set to {total} (was {was}), "
        f"the auto-sack limit being {limit}"
    )


async def _row(league, profile: int, rid: int, division: int, *, rsvp: str, attended: int,
               points: int | None = None, total: int | None = None,
               sanction: str | None = None) -> None:
    """Open, or overwrite, *profile*'s full-time row of round *rid* in *division*."""
    await league.write(
        "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
        "seat_kind, rsvp_status, attended, points_awarded, total_points_after, sanction) "
        "VALUES (?, ?, ?, 'FULL_TIME', ?, ?, ?, ?, ?) "
        "ON CONFLICT (round_id, division_id, driver_profile_id) DO UPDATE SET "
        "rsvp_status = excluded.rsvp_status, attended = excluded.attended, "
        "points_awarded = excluded.points_awarded, "
        "total_points_after = excluded.total_points_after, sanction = excluded.sanction",
        rid, division, profile, rsvp, attended, points, total, sanction,
    )


async def _league(tmp_path, *, noted: bool = True):
    """The league of the module docstring, Max sacked. With *noted* False, his round-2 row notes
    no auto-sack, as `/driver sack` leaves it."""
    league = await ongoing_league(tmp_path, attendance=True)
    await league.write(
        "UPDATE attendance_config SET no_rsvp_penalty = 1, absent_penalty = 2, "
        "no_show_penalty = 4, autoreserve_threshold = NULL, autosack_threshold = 6"
    )
    for seat in (2, 3):
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, ?)", MCLAREN, seat
        )
    max_, lewis = profile_id(MAX), profile_id(LEWIS)
    await _row(league, max_, round_id(PRO, 1), PRO, rsvp="NO_RSVP", attended=0, points=3,
               total=3)
    await _row(league, max_, round_id(PRO, 2), PRO, rsvp="ACCEPTED", attended=0, points=4,
               total=7, sanction="AUTOSACK" if noted else None)
    await _row(league, lewis, round_id(PRO, 1), PRO, rsvp="TENTATIVE", attended=0, points=2,
               total=2)
    await _row(league, lewis, round_id(PRO, 2), PRO, rsvp="ACCEPTED", attended=1, points=0,
               total=2)
    await _sacked(league)
    return league


async def _sacked(league) -> None:
    """Max holds no seat and is Not Signed Up, as a sack leaves him."""
    max_ = profile_id(MAX)
    await league.write("DELETE FROM driver_season_assignments WHERE driver_profile_id = ?", max_)
    await league.write("UPDATE team_seats SET driver_profile_id = NULL WHERE driver_profile_id = ?",
                       max_)
    await league.write("UPDATE driver_profiles SET current_state = 'NOT_SIGNED_UP' WHERE id = ?",
                       max_)
    league.roles_held[MAX] = set()


async def _seat(league, team: int, seat: int, division: int, *, committed: int) -> None:
    """Max sits in *team*'s seat *seat* of *division*, the placement committed as said."""
    max_ = profile_id(MAX)
    cursor_rows = await league.rows(
        "SELECT id FROM team_seats WHERE team_instance_id = ? AND seat_number = ?", team, seat
    )
    seat_id = cursor_rows[0]["id"]
    await league.write("UPDATE team_seats SET driver_profile_id = ? WHERE id = ?", max_, seat_id)
    await league.write(
        "INSERT INTO driver_season_assignments (driver_profile_id, season_id, division_id, "
        "team_seat_id, committed) VALUES (?, ?, ?, ?, ?)",
        max_, SEASON_ID, division, seat_id, committed,
    )
    await league.write("UPDATE driver_profiles SET current_state = 'ASSIGNED' WHERE id = ?", max_)


async def _confirmed_into(league, division: str = "Pro") -> None:
    """A mid-season signup window placed Max, not yet committed, at Ferrari's second seat in Pro
    (in the first seat of Pro's Reserve team, made for it, for *division* "Pro Reserve"; or at
    McLaren's second seat in Am, for *division* "Am"); the admin presses ✅ Confirm placements on
    a mid-season `/season placements-review`."""
    await league.write("UPDATE seasons SET stage = 'ONGOING_PLACEMENTS' WHERE id = ?", SEASON_ID)
    if division == "Pro":
        await _seat(league, FERRARI, 2, PRO, committed=0)
    elif division == "Pro Reserve":
        await league.write(
            "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
            "is_reserve) VALUES (?, ?, 'Reserve', 'Reserve', 6, 1)", PRO_RESERVE, PRO,
        )
        await league.write(
            "INSERT INTO team_seats (team_instance_id, seat_number) VALUES (?, 1)", PRO_RESERVE
        )
        await _seat(league, PRO_RESERVE, 1, PRO, committed=0)
    else:
        await _seat(league, MCLAREN, 2, AM, committed=0)
    await press_approve(league, await post_mid_season_review(league))


async def _in_am(league) -> None:
    """Max was given a committed seat at McLaren in Am since the sack, holding Am's and McLaren's
    roles."""
    await _seat(league, MCLAREN, 2, AM, committed=1)
    league.roles_held[MAX] = {AM_ROLE, MCLAREN_ROLE}


async def _return(league, how: str) -> None:
    """Max seated again in Pro, at Ferrari, *how*: by the mid-season confirmation, by
    `/driver assign` confirmed at once while he holds a committed seat in Am, by a line of
    `/driver assign-bulk` confirmed at once likewise, or by `/driver move` from Am into Pro; or,
    for "reserve", in Pro's Reserve team by the mid-season confirmation. The queue runs it."""
    from tests.core.test_driver_assign import _ask_assign
    from tests.core.test_driver_assign_bulk import _paste
    from tests.core.test_driver_move import _ask_move

    if how == "confirmation":
        await _confirmed_into(league)
    elif how == "reserve":
        await _confirmed_into(league, "Pro Reserve")
    elif how == "assign":
        await _in_am(league)
        await _ask_assign(league, MAX, "Pro", "Ferrari")
    elif how == "assign-bulk":
        await _in_am(league)
        await _paste(league, f"<@{MAX}>, Pro, Ferrari")
    else:
        await _in_am(league)
        await _ask_move(league, MAX, "Am", "Ferrari", "Pro")
    await run_queue(league.bot)


async def _seated_in(league, division: int) -> bool:
    """Whether Max holds a committed seat in *division*."""
    return bool(await league.rows(
        "SELECT 1 FROM driver_season_assignments "
        "WHERE driver_profile_id = ? AND division_id = ? AND committed = 1",
        profile_id(MAX), division,
    ))


async def _rows_of(league, profile: int, division: int = PRO) -> dict[int, dict]:
    """*profile*'s attendance rows in *division*, by round number, every column read."""
    rows = await league.rows(
        "SELECT dra.*, r.round_number FROM driver_round_attendance dra "
        "JOIN rounds r ON r.id = dra.round_id "
        "WHERE dra.driver_profile_id = ? AND dra.division_id = ?",
        profile, division,
    )
    return {row["round_number"]: row for row in rows}


async def _sheet_totals(league, number: int) -> dict[int, int]:
    """Each driver's total on Pro's attendance sheet after round *number*, by profile id."""
    from leaguebot.attendance.services.sheet.attendance_sheet import _sheet_rows

    async with get_connection(league.db_path) as db:
        rows = await _sheet_rows(db, round_id(PRO, number), PRO)
    return {row["driver_profile_id"]: row["total_points_after"] for row in rows}


async def _beneath(league, how: str) -> list[str]:
    """The lines beneath the success line of the change that seated Max again."""
    [line] = [each for each in await log_lines(league)
              if _HEADERS[how] in each.splitlines()[0]]
    return [row.strip() for row in line.splitlines()[1:]]


async def _totals_set(league) -> list[dict]:
    return [row for row in await audit_rows(league.db_path) if row["change_type"] == _TOTAL_SET]


def _returned_at(league) -> str:
    """The queue's clock as the return records it: ISO 8601 with its UTC offset."""
    return league.clock.now.astimezone(timezone.utc).isoformat()


@pytest.mark.parametrize(
    "how, limit, total",
    [
        pytest.param("confirmation", 6, 5, id="mid-season confirmation",
                     marks=pytest.mark.xfail(strict=True, reason=_XFAIL)),
        pytest.param("assign", 6, 5, id="assign confirmed at once",
                     marks=pytest.mark.xfail(strict=True, reason=_XFAIL)),
        pytest.param("assign-bulk", 6, 5, id="assign-bulk confirmed line",
                     marks=pytest.mark.xfail(strict=True, reason=_XFAIL)),
        pytest.param("move", 6, 5, id="move from Am into Pro",
                     marks=pytest.mark.xfail(strict=True, reason=_XFAIL)),
        pytest.param("reserve", 6, 5, id="mid-season confirmation into Pro's Reserve team",
                     marks=pytest.mark.xfail(strict=True, reason=_XFAIL)),
        pytest.param("confirmation", 4, 3, id="limit lowered to 4",
                     marks=pytest.mark.xfail(strict=True, reason=_XFAIL)),
        pytest.param("confirmation", 9, 7, id="limit raised to 9"),
    ],
)
async def test_a_driver_auto_sacked_and_seated_again_has_their_total_set_under_the_limit(
    tmp_path, how, limit, total,
):
    """The league of the module docstring, the auto-sack limit set to *limit* since Max was
    sacked. Max is seated again in Pro as *how* says, at Ferrari or, for "reserve", in Pro's
    Reserve team (attendance spec :201, a Reserve seat counting), and the queue runs it: he then
    holds a committed seat there.

    His total in Pro is set to the lower of 7 and the limit less one: his round-2 row reads that
    total and carries the limit less one as its cap, his round-1 row and his unscored round-3 row
    are untouched and carry none, and the noted round-2 row records the return at the queue's
    clock, in ISO 8601 with its UTC offset. Pro's sheet reads the set total for him, and Lewis's
    rows and total stand as they were. Where the total moved, one `ATTENDANCE_TOTAL_SET` entry is
    written on Pro under the admin, from 7 to the total with the limit, and the line "attendance
    total in Pro: Max (`<@102>`) set to 5 (was 7), the auto-sack limit being 6" (its figures the
    case's) stands beneath the change's success line; where it did not move (the limit raised to
    9), neither is written though the cap is stored."""
    league = await _league(tmp_path)
    await league.write("UPDATE attendance_config SET autosack_threshold = ?", limit)
    await _return(league, how)

    assert await _seated_in(league, PRO)
    rows = await _rows_of(league, profile_id(MAX))
    assert rows[2]["total_points_after"] == total
    assert rows[2].get("total_cap") == limit - 1
    assert rows[2].get("sack_returned_at") == _returned_at(league)
    assert (rows[1]["total_points_after"], rows[1].get("total_cap")) == (3, None)
    assert (rows[3]["total_points_after"], rows[3].get("total_cap")) == (None, None)
    assert await _sheet_totals(league, 2) == {profile_id(LEWIS): 2, profile_id(MAX): total}
    lewis = await _rows_of(league, profile_id(LEWIS))
    assert [lewis[number]["total_points_after"] for number in (1, 2)] == [2, 2]
    entries = await _totals_set(league)
    beneath = await _beneath(league, how)
    if total == 7:
        assert entries == []
        assert not any(row.startswith("attendance total in") for row in beneath)
        return
    assert [(entry["old_value"], entry["new_value"], entry["division_id"], entry["actor_id"])
            for entry in entries] == [
        ({"total": 7}, {"total": total, "autosack_threshold": limit}, PRO, ADMIN_ID)
    ]
    assert _detail(total, 7, limit) in beneath


async def _sacked_at_round_3(league, *, raced: bool) -> None:
    """`_league`'s league moved on: rounds 1 to 3 of Pro are final, round 3 raced two days ago,
    and Max was sacked at round 3's approval on 7 (3 at round 1, nought at round 2, 4 at round
    3, the auto-sack noted on his round-3 row), after round 4's check-in deadline, so his round-4
    row stands full-time (tentative, absent) and is not yet scored. With *raced*, round 4 was
    raced yesterday and awaits its report verdicts; otherwise its moment is still 120 days ahead
    and it is not run. Round 5 is 150 days ahead and not run."""
    now = league.clock.now
    max_, lewis = profile_id(MAX), profile_id(LEWIS)
    for number, status, when in (
        (2, "FINAL", now - timedelta(days=3)), (3, "FINAL", now - timedelta(days=2)),
        (4, "AWAITING_REPORT_VERDICTS" if raced else "NOT_RUN",
         now - timedelta(days=1) if raced else now + timedelta(days=120)),
    ):
        await league.write("UPDATE rounds SET status = ?, scheduled_at = ? WHERE id = ?",
                           status, when.astimezone(timezone.utc).isoformat(),
                           round_id(PRO, number))
    await league.write(
        "INSERT INTO rounds (id, division_id, round_number, format, track_name, scheduled_at, "
        "status) VALUES (?, ?, 5, 'NORMAL', 'Silverstone', ?, 'NOT_RUN')",
        round_id(PRO, 5), PRO, (now + timedelta(days=150)).astimezone(timezone.utc).isoformat(),
    )
    await _row(league, max_, round_id(PRO, 2), PRO, rsvp="ACCEPTED", attended=1, points=0,
               total=3)
    await _row(league, max_, round_id(PRO, 3), PRO, rsvp="ACCEPTED", attended=0, points=4,
               total=7, sanction="AUTOSACK")
    await _row(league, max_, round_id(PRO, 4), PRO, rsvp="TENTATIVE", attended=0)
    await _row(league, lewis, round_id(PRO, 3), PRO, rsvp="ACCEPTED", attended=1, points=0,
               total=2)


async def _approved(league, number: int) -> None:
    """Pro's round *number* is approved: final, and its attendance scored as an approval's save
    scores it (`AttendanceAfterReview.record_on`), at the queue's clock."""
    from unittest.mock import MagicMock

    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview

    rid = round_id(PRO, number)
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", rid)
    async with get_connection(league.db_path) as db:
        await AttendanceAfterReview(league.bot, MagicMock()).record_on(
            db, rid, PRO, [], league.clock.now
        )
        await db.commit()


@pytest.mark.parametrize(
    "raced, capped_4, after_4, after_5",
    [
        pytest.param(True, 5, 5, 8, id="round 4 raced before the return"),
        pytest.param(False, None, 7, 10, id="round 4 still ahead at the return"),
    ],
)
async def test_a_round_raced_before_the_return_is_held_inside_the_set_total(
    tmp_path, raced, capped_4, after_4, after_5,
):
    """`_sacked_at_round_3`'s league, round 4 raced before the return or still ahead as the case
    says. Max is placed again at Ferrari in Pro and the admin confirms the placements mid-season;
    the queue runs it. His total is set to 5: his round-3 row reads 5 and carries the cap 5, and
    his round-4 row carries the cap 5 where round 4 was raced before the return, none where its
    moment was still ahead.

    Round 4 is then approved, charging him 2 (tentative, absent): where it was raced before the
    return its points are held inside the set figure and his total stays 5; where it was ahead,
    they count fresh, 7. Round 5, raced after the return, is approved charging him 3 (no
    check-in, absent), which counts fresh: 8, or 10."""
    league = await _league(tmp_path)
    await _sacked_at_round_3(league, raced=raced)
    await _return(league, "confirmation")

    assert await _seated_in(league, PRO)
    rows = await _rows_of(league, profile_id(MAX))
    assert (rows[3]["total_points_after"], rows[3].get("total_cap")) == (5, 5)
    assert (rows[4]["total_points_after"], rows[4].get("total_cap")) == (None, capped_4)

    await _approved(league, 4)
    assert (await _rows_of(league, profile_id(MAX)))[4]["total_points_after"] == after_4

    await _row(league, profile_id(MAX), round_id(PRO, 5), PRO, rsvp="NO_RSVP", attended=0)
    await _approved(league, 5)
    rows = await _rows_of(league, profile_id(MAX))
    assert (rows[5]["points_awarded"], rows[5]["total_points_after"]) == (3, after_5)


async def _sacked_with_the_sack_command(tmp_path):
    """Max was removed with `/driver sack`, which notes nothing on his rows."""
    return await _league(tmp_path, noted=False)


async def _auto_sacked_through_am(tmp_path):
    """Max was auto-sacked through Am, not Pro: Am's rounds 1 and 2 are final, raced 30 and 3
    days ago, and Max is on 7 there as in Pro (3, then 4), his Am round-2 row noting the
    auto-sack; his Pro rows note none."""
    league = await _league(tmp_path, noted=False)
    now, max_ = league.clock.now, profile_id(MAX)
    for number, days in ((1, 30), (2, 3)):
        await league.write(
            "UPDATE rounds SET status = 'FINAL', scheduled_at = ? WHERE id = ?",
            (now - timedelta(days=days)).astimezone(timezone.utc).isoformat(),
            round_id(AM, number),
        )
    await _row(league, max_, round_id(AM, 1), AM, rsvp="NO_RSVP", attended=0, points=3, total=3)
    await _row(league, max_, round_id(AM, 2), AM, rsvp="ACCEPTED", attended=0, points=4,
               total=7, sanction="AUTOSACK")
    return league


async def _auto_sacked_through_pro(tmp_path):
    """The league of the module docstring: Max auto-sacked through Pro."""
    return await _league(tmp_path)


async def _attendance_off(tmp_path):
    """The league of the module docstring, attendance since turned off."""
    league = await _league(tmp_path)
    await league.switch("attendance", False)
    return league


async def _limit_off(tmp_path):
    """The league of the module docstring, the auto-sack limit since turned off (0)."""
    league = await _league(tmp_path)
    await league.write("UPDATE attendance_config SET autosack_threshold = 0")
    return league


@pytest.mark.parametrize(
    "arrange, back_in, answered",
    [
        pytest.param(_sacked_with_the_sack_command, "Pro", False, id="/driver sack"),
        pytest.param(_auto_sacked_through_am, "Pro", False,
                     id="auto-sacked through Am, seated again in Pro"),
        pytest.param(_auto_sacked_through_pro, "Am", False,
                     id="auto-sacked through Pro, seated again in Am only"),
        pytest.param(_attendance_off, "Pro", False, id="attendance off"),
        pytest.param(_limit_off, "Pro", True, id="auto-sack limit 0 at the return"),
    ],
)
async def test_no_total_is_set_where_no_auto_sack_stands_in_the_division(
    tmp_path, arrange, back_in, answered,
):
    """The league of the module docstring, arranged as the case says. Max is placed again at
    Ferrari in Pro, or at McLaren in Am where the case says Am, and the admin confirms the
    placements mid-season; the queue runs it, and he then holds a committed seat there.

    No total is set: his rows in Pro read 3 and 7 as before (and in Am, where he was auto-sacked
    through Am, 3 and 7), none carries a cap, no `ATTENDANCE_TOTAL_SET` entry is written and no
    line about an attendance total stands beneath the confirmation's log line. An auto-sack note
    stays unanswered (`sack_returned_at` empty), save where the auto-sack limit is off at the
    return: Pro's sack, answered there, records the return at the queue's clock though nothing is
    set."""
    league = await arrange(tmp_path)
    noted = {
        (row["division_id"], row["round_number"])
        for division in (PRO, AM)
        for row in (await _rows_of(league, profile_id(MAX), division)).values()
        if row["sanction"] == "AUTOSACK"
    }
    before = {
        division: {number: row["total_points_after"]
                   for number, row in (await _rows_of(league, profile_id(MAX), division)).items()}
        for division in (PRO, AM)
    }
    await _confirmed_into(league, back_in)
    await run_queue(league.bot)

    assert await _seated_in(league, PRO if back_in == "Pro" else AM)
    for division in (PRO, AM):
        rows = await _rows_of(league, profile_id(MAX), division)
        assert {number: row["total_points_after"] for number, row in rows.items()} == (
            before[division]
        )
        assert [row.get("total_cap") for row in rows.values()] == [None] * len(rows)
        returned = {number: row.get("sack_returned_at") for number, row in rows.items()
                    if (division, number) in noted}
        assert returned == {
            number: _returned_at(league) if answered else None
            for (noted_in, number) in noted if noted_in == division
        }
    assert await _totals_set(league) == []
    assert not any(row.startswith("attendance total in")
                   for row in await _beneath(league, "confirmation"))


async def _auto_sacked_again(league, number: int) -> None:
    """Pro's round *number* is judged on the auto-sack limit then set and the auto-sack Max owes
    is applied on one save, as an approval's or a sync's applies it
    (`attendance_sanctions.apply_sanction_on`, through the league's placement service, at the
    queue's clock); the roles it names are taken back."""
    from leaguebot.attendance.services.sanctions import attendance_sanctions

    async with get_connection(league.db_path) as db:
        owed, _signed_off = await attendance_sanctions.owed_sanctions(
            league.db_path, round_id(PRO, number), PRO, SEASON_ID, db=db
        )
        [candidate] = [each for each in owed if each["driver_profile_id"] == profile_id(MAX)]
        assert candidate["sanction"] == "AUTOSACK"
        await attendance_sanctions.apply_sanction_on(
            db, league.bot.placement_service, round_id(PRO, number), PRO, candidate,
            actor_id=ADMIN_ID, actor_name="admin", now=league.clock.now,
        )
        await db.commit()
    league.roles_held[MAX] = set()


async def _earned_3_and_sacked_at_round_3(league) -> None:
    """Round 3 of Pro, raced since the first return, is approved charging Max 3 (no check-in,
    absent), taking him from 5 to 8, and he is auto-sacked at round 3 on the limit of 6, the
    auto-sack noted on his round-3 row. The limit is then raised to 7."""
    await _row(league, profile_id(MAX), round_id(PRO, 3), PRO, rsvp="NO_RSVP", attended=0)
    await _approved(league, 3)
    assert (await _rows_of(league, profile_id(MAX)))[3]["total_points_after"] == 8
    await _auto_sacked_again(league, 3)
    await league.write("UPDATE attendance_config SET autosack_threshold = 7")


async def _limit_lowered_and_sacked_on_the_same_row(league) -> None:
    """The auto-sack limit is lowered to 4, and a sync judging round 2 auto-sacks Max on his
    set total of 5, the auto-sack noted on the same round-2 row, whose sack is open again."""
    await league.write("UPDATE attendance_config SET autosack_threshold = 4")
    await _auto_sacked_again(league, 2)


@pytest.mark.xfail(strict=True, reason=_XFAIL)
@pytest.mark.parametrize(
    "sacked_again, number, limit, was, total",
    [
        pytest.param(_earned_3_and_sacked_at_round_3, 3, 7, 8, 6,
                     id="a: earned 3 more and auto-sacked at round 3"),
        pytest.param(_limit_lowered_and_sacked_on_the_same_row, 2, 4, 5, 3,
                     id="b: limit lowered to 4 and auto-sacked on the same row"),
    ],
)
async def test_a_second_auto_sack_and_return_sets_the_total_again(
    tmp_path, sacked_again, number, limit, was, total,
):
    """The league of the module docstring, Pro's round 2 since approved. Max is placed again at
    Ferrari in Pro and the admin confirms the placements mid-season: his total is set to 5, his
    round-2 row carrying the cap 5. An hour later he is auto-sacked a second time as the case
    says: (a) round 3, raced after that return, charges him 3, taking him to 8, and he is
    auto-sacked at round 3 on the limit of 6, which is then raised to 7; (b) the limit is lowered
    to 4 and a sync auto-sacks him on his 5, on the same round-2 row. He is placed again at
    Ferrari and the admin confirms the placements a second time.

    His total is set again, to the lower of his latest total and the limit then set less one:
    (a) 6 on his round-3 row, which carries the cap 6, his round-2 row keeping its 5, its cap and
    the first return's moment; (b) 3 on his round-2 row, its cap lowered to 3. The row noting the
    second auto-sack records the second return at the queue's clock. Two `ATTENDANCE_TOTAL_SET`
    entries stand, the first from 7 to 5 at the limit of 6 and the second from (a) 8 to 6 at 7 or
    (b) 5 to 3 at 4, and the second confirmation's log line carries "attendance total in Pro:
    Max (`<@102>`) set to 6 (was 8), the auto-sack limit being 7" (its figures the case's)."""
    league = await _league(tmp_path)
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", round_id(PRO, 2))
    await _return(league, "confirmation")
    first_return = _returned_at(league)
    assert (await _rows_of(league, profile_id(MAX)))[2]["total_points_after"] == 5

    league.clock.advance(hours=1)
    await sacked_again(league)
    assert not await _seated_in(league, PRO)
    await _return(league, "confirmation")

    assert await _seated_in(league, PRO)
    rows = await _rows_of(league, profile_id(MAX))
    assert rows[number]["total_points_after"] == total
    assert rows[number].get("total_cap") == limit - 1
    assert rows[number].get("sack_returned_at") == _returned_at(league)
    if number == 3:
        assert (rows[2]["total_points_after"], rows[2].get("total_cap"),
                rows[2].get("sack_returned_at")) == (5, 5, first_return)
    assert [(entry["old_value"], entry["new_value"]) for entry in await _totals_set(league)] == [
        ({"total": 7}, {"total": 5, "autosack_threshold": 6}),
        ({"total": was}, {"total": total, "autosack_threshold": limit}),
    ]
    *_, second = [each for each in await log_lines(league)
                  if _HEADERS["confirmation"] in each.splitlines()[0]]
    assert _detail(total, was, limit) in [row.strip() for row in second.splitlines()[1:]]


async def test_a_driver_placed_again_but_not_yet_committed_is_owed_no_sanction(tmp_path):
    """The league of the module docstring, Pro's round 2 since approved and round 3, raced two
    days ago, under review, Lewis having raced it. Max, on 7 in Pro over the auto-sack limit of
    6, has been placed again at Ferrari in Pro, the placement not yet committed.

    The warning on round 3's review names nobody, and once the review's own writes are made
    (round 3 approved and its attendance recorded) no sanction is owed in Pro, so none is tried
    and nothing stops the queue: Max stands outside the championship until his placement is
    committed (core specification, Ongoing placements)."""
    from leaguebot.attendance.services.hooks.attendance_after_review import AttendanceAfterReview
    from leaguebot.attendance.services.sanctions.attendance_sanctions import owed_sanctions

    league = await _league(tmp_path)
    when = (league.clock.now - timedelta(days=2)).astimezone(timezone.utc).isoformat()
    await league.write("UPDATE rounds SET status = 'FINAL' WHERE id = ?", round_id(PRO, 2))
    await league.write(
        "UPDATE rounds SET status = 'AWAITING_REPORT_VERDICTS', scheduled_at = ? WHERE id = ?",
        when, round_id(PRO, 3),
    )
    await _row(league, profile_id(LEWIS), round_id(PRO, 3), PRO, rsvp="ACCEPTED", attended=1)
    await _seat(league, FERRARI, 2, PRO, committed=0)
    hook = AttendanceAfterReview(league.bot, league.bot.placement_service)

    warned = await hook.sanction_warnings(
        PRO, subject_round_id=round_id(PRO, 3), latest_round_id=round_id(PRO, 3), mode="review",
    )
    async with get_connection(league.db_path) as db:
        await db.execute("UPDATE rounds SET status = 'AWAITING_APPEAL_VERDICTS' WHERE id = ?",
                         (round_id(PRO, 3),))
        await hook.record_on(db, round_id(PRO, 3), PRO, [], league.clock.now)
        owed, _signed_off = await owed_sanctions(
            league.db_path, round_id(PRO, 3), PRO, SEASON_ID, db=db
        )
        await db.rollback()

    assert warned == []
    assert owed == []
    assert not await _seated_in(league, PRO)
