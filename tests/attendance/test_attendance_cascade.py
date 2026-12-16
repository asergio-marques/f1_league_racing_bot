"""Carrying a round's totals forward without rebuilding its attended flags (issue #238).

A driver's attendance total is the sum of their rounds, but a copy of the answer is stored on
every round's row. Amending round 3 of ten corrected only round 3's copy, and rounds 4 to 10
went on holding a total worked out from the old figure — which the season's **final** sheet
then published, that sheet being drawn against the last round with results.

The cascade is the other half: the round's points are awarded and every later finalised
round's total is worked out again, in one transaction. What it must **not** do is rebuild the
attended flags, which is the subject of its own test below. It is
``_recalculate_forward(..., recompute="none")``, the mode an amendment's or a review's save
asks for once it has recorded the attendance itself.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import aiosqlite
import pytest

from leaguebot.framework.db.database import get_connection
from leaguebot.attendance.services.scoring import attendance_recompute, attendance_scoring
from leaguebot.attendance.services.scoring.attendance_scoring import distribute_attendance_points
from tests.attendance.test_attendance_tracking import (
    _add_session_result,
    _awarded,
    _make_two_round_db,
    _now_iso,
)


async def _total(db_file: str, round_id: int):
    async with aiosqlite.connect(db_file) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT total_points_after FROM driver_round_attendance WHERE round_id = ?",
            (round_id,),
        )
        row = await cur.fetchone()
    return None if row is None else row["total_points_after"]


async def _attended(db_file: str, round_id: int):
    async with aiosqlite.connect(db_file) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT attended FROM driver_round_attendance WHERE round_id = ?",
            (round_id,),
        )
        row = await cur.fetchone()
    return None if row is None else row["attended"]


async def _score_both_rounds(db_file: str, division_id: int, round_ids: list[int]) -> None:
    """Both rounds scored in order, as a season that ran them one after the other would be."""
    async with get_connection(db_file) as db:
        for round_id in round_ids:
            await distribute_attendance_points(db_file, round_id, division_id, db=db)
        await db.commit()


async def _carry_forward(db_file: str, round_id: int, division_id: int) -> list[int]:
    """The round's points awarded and its totals carried forward, no attended flag rebuilt, on a
    connection committed once the whole of it has run, as the save that asks for it commits."""
    async with get_connection(db_file) as db:
        touched = await attendance_recompute._recalculate_forward(
            db_file, round_id, division_id, recompute="none", db=db
        )
        await db.commit()
    return touched


async def _set_attended(db_file: str, round_id: int, value: int) -> None:
    async with get_connection(db_file) as db:
        await db.execute(
            "UPDATE driver_round_attendance SET attended = ? WHERE round_id = ?",
            (value, round_id),
        )
        await db.commit()


@pytest.mark.asyncio
async def test_a_later_round_s_total_is_corrected(tmp_path):
    """The whole of issue #238: amend the earlier round and the later one's stored total
    moves with it. Before the fix round 2 kept the total it was given when it was scored."""
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    await _score_both_rounds(db_file, division_id, round_ids)
    # No RSVP and absent, twice over: 2 + 1 a round.
    assert await _total(db_file, round_ids[0]) == 3
    assert await _total(db_file, round_ids[1]) == 6

    # The amendment shows the driver did race round 1, so only the missed check-in stands.
    await _set_attended(db_file, round_ids[0], 1)
    touched = await _carry_forward(db_file, round_ids[0], division_id)

    assert touched[-1] == round_ids[1], (
        "the division's current total stands on the last round touched, which is why the "
        "caller posts the sheet and enforces the sanctions against that round, and not "
        "against the amended one"
    )
    assert await _awarded(db_file, round_ids[0]) == 2
    assert await _total(db_file, round_ids[0]) == 2, (
        "the amended round holds the season's total rather than its own"
    )
    assert await _total(db_file, round_ids[1]) == 5, (
        "the later round still holds a total worked out from the amended round's old figure"
    )


@pytest.mark.asyncio
async def test_rounds_before_the_named_one_are_left_alone(tmp_path):
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    await _score_both_rounds(db_file, division_id, round_ids)

    await _carry_forward(db_file, round_ids[1], division_id)

    assert await _awarded(db_file, round_ids[0]) == 3
    assert await _total(db_file, round_ids[0]) == 3


@pytest.mark.asyncio
async def test_the_cascade_never_revokes_a_driver_s_attendance(tmp_path, monkeypatch):
    """Attendance recorded from results is only ever upgraded, never revoked, because the
    driver was given no opportunity to justify themselves and the record errs in their
    favour. So the cascade must not reach the full recompute, which flips either way."""
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    # Recorded present, with no session results behind it — a full recompute would say absent.
    await _set_attended(db_file, round_ids[0], 1)

    full_recompute = AsyncMock()
    monkeypatch.setattr(
        attendance_scoring,
        "record_attendance_from_results_full_recompute",
        full_recompute,
    )

    await _carry_forward(db_file, round_ids[0], division_id)

    full_recompute.assert_not_awaited()
    assert await _attended(db_file, round_ids[0]) == 1


@pytest.mark.asyncio
async def test_the_cascade_lands_whole_or_not_at_all(tmp_path, monkeypatch):
    """One transaction, as the recalculation is (#187): a failure part-way through the
    propagation leaves the division scored to one rule up to a round and another after it,
    and nothing a league manager runs on this path puts that right."""
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    assert await _awarded(db_file, round_ids[0]) is None

    real = attendance_scoring.distribute_attendance_points
    calls: list[int] = []

    async def failing_after_the_first(db_path, round_id, division_id, *, db=None):
        calls.append(round_id)
        if len(calls) > 1:
            raise RuntimeError("the propagation failed part-way through")
        return await real(db_path, round_id, division_id, db=db)

    monkeypatch.setattr(
        attendance_scoring, "distribute_attendance_points", failing_after_the_first
    )

    with pytest.raises(RuntimeError):
        await _carry_forward(db_file, round_ids[0], division_id)

    assert len(calls) == 2, "the propagation did not reach the second round"
    assert await _awarded(db_file, round_ids[0]) is None, (
        "the first round's points were committed despite the cascade failing"
    )


@pytest.mark.asyncio
async def test_it_returns_the_rounds_it_touched_in_order(tmp_path):
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)

    assert await _carry_forward(
        db_file, round_ids[0], division_id
    ) == round_ids


@pytest.mark.asyncio
async def test_an_unknown_recompute_mode_is_refused(tmp_path):
    """The three callers ask for one of three named amounts of rebuilding, and a fourth
    spelling would otherwise rebuild nothing and look like it had worked."""
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)

    with pytest.raises(ValueError, match="unknown recompute mode"):
        async with get_connection(db_file) as db:
            await attendance_recompute._recalculate_forward(
                db_file, round_ids[0], division_id, recompute="everything", db=db
            )
            await db.commit()

    assert await _awarded(db_file, round_ids[0]) is None


@pytest.mark.asyncio
async def test_a_round_scored_again_keeps_its_own_running_total(tmp_path):
    """A round's stored total is the driver's total **as at that round** (#238).

    The sum used to be taken over every *other* finalised round of the division, with
    nothing holding it to the ones before this one, so scoring round 1 a second time — with
    round 2 already scored — wrote the whole season's figure onto round 1. Each round's copy
    is kept precisely so a figure that looks wrong can be traced round by round, and a
    flattened one cannot be.
    """
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    await _score_both_rounds(db_file, division_id, round_ids)

    await _score_both_rounds(db_file, division_id, round_ids[:1])

    assert await _total(db_file, round_ids[0]) == 3
    assert await _total(db_file, round_ids[1]) == 6


async def _driver(db: aiosqlite.Connection) -> int:
    """The profile id of `_make_two_round_db`'s one driver."""
    row = await (await db.execute(
        "SELECT id FROM driver_profiles WHERE discord_user_id = '1001'"
    )).fetchone()
    return row[0]


async def _reseat(db_file: str, division_id: int, seat_now: str) -> None:
    """The driver's seat changed after both rounds were scored: moved to the division's
    Reserve team, sacked from every seat, or moved to a team of another division."""
    async with get_connection(db_file) as db:
        profile = await _driver(db)
        if seat_now == "reserve":
            cursor = await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, is_reserve) "
                "VALUES (?, 'Reserve', 'Reserve', 1)",
                (division_id,),
            )
            await db.execute(
                "UPDATE team_seats SET team_instance_id = ? WHERE driver_profile_id = ?",
                (cursor.lastrowid, profile),
            )
        elif seat_now == "sacked":
            await db.execute(
                "DELETE FROM driver_season_assignments WHERE driver_profile_id = ?", (profile,)
            )
            await db.execute("DELETE FROM team_seats WHERE driver_profile_id = ?", (profile,))
        else:
            cursor = await db.execute(
                "INSERT INTO divisions (season_id, name, mention_role_id) "
                "SELECT season_id, 'Beta', 778 FROM divisions WHERE id = ?",
                (division_id,),
            )
            other = cursor.lastrowid
            cursor = await db.execute(
                "INSERT INTO team_instances (division_id, name, full_name, is_reserve) "
                "VALUES (?, 'Beta Team', 'Beta Team', 0)",
                (other,),
            )
            await db.execute(
                "UPDATE team_seats SET team_instance_id = ? WHERE driver_profile_id = ?",
                (cursor.lastrowid, profile),
            )
            await db.execute(
                "UPDATE driver_season_assignments SET division_id = ? WHERE driver_profile_id = ?",
                (other, profile),
            )
        await db.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "seat_now, correction",
    [
        ("reserve", "raced"),
        ("reserve", "absence_pardon"),
        ("sacked", "raced"),
        ("other_division", "raced"),
    ],
    ids=["moved_to_reserve", "moved_to_reserve_pardon", "sacked", "left_the_division"],
)
async def test_a_recalculation_rescores_a_driver_whatever_their_seat_now(
    tmp_path, seat_now, correction
):
    """A recalculation charges the drivers the round scored, by the seat their row records,
    whatever seat they hold now.

    The driver was full-time in both rounds, answered neither and was absent from both: 2 + 1
    a round, totals 3 and 6. Their seat then changes, and round 1 is corrected: they raced it
    after all, or an absence pardon now stands on it. Round 1 awards 2, and the totals become
    2 and 5. A sacked driver's notes on round 2 stand as they were."""
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    await _score_both_rounds(db_file, division_id, round_ids)
    async with get_connection(db_file) as db:
        profile = await _driver(db)
        if correction == "raced":
            await _add_session_result(db, round_id=round_ids[0], driver_profile_id=profile,
                                      user_id=1001)
        else:
            await db.execute(
                "INSERT INTO attendance_pardons (attendance_id, pardon_type, justification, "
                "granted_by, granted_at) SELECT id, 'ABSENT', 'test', 999, ? "
                "FROM driver_round_attendance WHERE round_id = ?",
                (_now_iso(), round_ids[0]),
            )
        if seat_now == "sacked":
            await db.execute(
                "UPDATE driver_round_attendance SET sanction = 'AUTORESERVE', "
                "sanction_also = 'AUTOSACK' WHERE round_id = ?",
                (round_ids[1],),
            )
        await db.commit()
    await _reseat(db_file, division_id, seat_now)

    async with get_connection(db_file) as db:
        await attendance_recompute._recalculate_forward(
            db_file, round_ids[0], division_id, recompute="round", db=db
        )
        await db.commit()

    assert await _awarded(db_file, round_ids[0]) == 2
    assert await _total(db_file, round_ids[0]) == 2
    assert await _total(db_file, round_ids[1]) == 5
    if seat_now == "sacked":
        async with get_connection(db_file) as db:
            notes = await (await db.execute(
                "SELECT sanction, sanction_also FROM driver_round_attendance WHERE round_id = ?",
                (round_ids[1],),
            )).fetchone()
        assert tuple(notes) == ("AUTORESERVE", "AUTOSACK")


@pytest.mark.asyncio
async def test_a_reserve_promoted_since_is_not_charged_for_a_round_they_sat_out(tmp_path):
    """A reserve not distributed for round 1, its row recording the Reserve seat, is
    promoted full-time before round 2, which they accepted and raced (0 points). Round 1 is
    synced from its results: it charges them nothing and stays unscored, and round 2's
    total stays 0."""
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    async with get_connection(db_file) as db:
        profile = await _driver(db)
        await db.execute(
            "UPDATE driver_round_attendance SET seat_kind = 'RESERVE' WHERE round_id = ?",
            (round_ids[0],),
        )
        await db.execute(
            "UPDATE driver_round_attendance SET rsvp_status = 'ACCEPTED', attended = 1 "
            "WHERE round_id = ?",
            (round_ids[1],),
        )
        await _add_session_result(db, round_id=round_ids[1], driver_profile_id=profile,
                                  user_id=1001)
        await db.commit()
    await _score_both_rounds(db_file, division_id, round_ids[1:])
    assert await _total(db_file, round_ids[1]) == 0

    async with get_connection(db_file) as db:
        await attendance_recompute._recalculate_forward(
            db_file, round_ids[0], division_id, recompute="all", db=db
        )
        await db.commit()

    assert await _awarded(db_file, round_ids[0]) is None
    assert await _total(db_file, round_ids[1]) == 0


async def _capped_at_a_return(tmp_path) -> tuple[str, int, list[int]]:
    """`_make_two_round_db`'s driver over five rounds, the penalties 1 for no check-in, 2 for an
    absence and 4 for a no-show, their total set to 5 at a return after an auto-sack.

    Rounds 1 to 3 are finalised: no check-in and absent (3), accepted and absent (4, total 7),
    tentative and raced (0, total 7). The driver was auto-sacked on their round-3 row and seated
    again after round 4 was raced, round 4 not yet approved and their row there tentative and
    absent, so the return set their total to 5: rows 3 and 4 carry the cap 5 and row 3 the total
    5, over an actual 7. Round 5, still to race, has them not checked in and absent."""
    db_file, division_id, round_ids = await _make_two_round_db(tmp_path)
    async with get_connection(db_file) as db:
        profile = await _driver(db)
        await db.execute(
            "UPDATE attendance_config SET no_rsvp_penalty = 1, absent_penalty = 2, "
            "no_show_penalty = 4"
        )
        for number, status in ((3, "AWAITING_APPEAL_VERDICTS"), (4, "AWAITING_REPORT_VERDICTS"),
                               (5, "NOT_RUN")):
            cursor = await db.execute(
                "INSERT INTO rounds (division_id, round_number, format, status, scheduled_at) "
                "VALUES (?, ?, 'STANDARD', ?, ?)",
                (division_id, number, status, f"2026-06-0{number}T18:00:00+00:00"),
            )
            round_ids.append(cursor.lastrowid)
        for number, rsvp, attended in ((1, "NO_RSVP", 0), (2, "ACCEPTED", 0),
                                       (3, "TENTATIVE", 1), (4, "TENTATIVE", 0),
                                       (5, "NO_RSVP", 0)):
            await db.execute(
                "INSERT INTO driver_round_attendance (round_id, division_id, driver_profile_id, "
                "rsvp_status, attended, seat_kind) VALUES (?, ?, ?, ?, ?, 'FULL_TIME') "
                "ON CONFLICT (round_id, division_id, driver_profile_id) DO UPDATE SET "
                "rsvp_status = excluded.rsvp_status, attended = excluded.attended",
                (round_ids[number - 1], division_id, profile, rsvp, attended),
            )
        await _add_session_result(db, round_id=round_ids[2], driver_profile_id=profile,
                                  user_id=1001)
        await db.commit()
    await _score_both_rounds(db_file, division_id, round_ids[:3])
    assert [await _total(db_file, rid) for rid in round_ids[:3]] == [3, 7, 7]
    async with get_connection(db_file) as db:
        await db.execute(
            "UPDATE driver_round_attendance SET total_cap = 5 WHERE round_id IN (?, ?)",
            (round_ids[2], round_ids[3]),
        )
        await db.execute(
            "UPDATE driver_round_attendance SET total_points_after = 5, sanction = 'AUTOSACK', "
            "sack_returned_at = '2026-06-04T20:00:00+00:00' WHERE round_id = ?",
            (round_ids[2],),
        )
        await db.commit()
    return db_file, division_id, round_ids


async def _round_1_rescored_unchanged(db_file, division_id, round_ids) -> None:
    """`/attendance sync` from round 1, which changes nothing in the record."""
    async with get_connection(db_file) as db:
        await attendance_recompute._recalculate_forward(
            db_file, round_ids[0], division_id, recompute="all", db=db
        )
        await db.commit()


async def _raced_round_2_after_all(db_file, division_id, round_ids) -> None:
    """A correction shows the driver raced round 2 after all: 4 points fewer, actual 3."""
    await _set_attended(db_file, round_ids[1], 1)
    await _carry_forward(db_file, round_ids[1], division_id)


async def _missed_round_3_after_all(db_file, division_id, round_ids) -> None:
    """A correction shows the driver did not race round 3 after all: 2 points more, actual 9."""
    await _set_attended(db_file, round_ids[2], 0)
    await _carry_forward(db_file, round_ids[2], division_id)


async def _round_4_approved(db_file, division_id, round_ids) -> None:
    """Round 4, raced before the return, is approved after it, charging the driver 2."""
    async with get_connection(db_file) as db:
        await db.execute("UPDATE rounds SET status = 'AWAITING_APPEAL_VERDICTS' WHERE id = ?",
                         (round_ids[3],))
        await db.commit()
    await _carry_forward(db_file, round_ids[3], division_id)


async def _rounds_4_and_5_approved(db_file, division_id, round_ids) -> None:
    """Round 4 approved as above, then round 5, raced after the return, charging 3."""
    await _round_4_approved(db_file, division_id, round_ids)
    async with get_connection(db_file) as db:
        await db.execute("UPDATE rounds SET status = 'AWAITING_APPEAL_VERDICTS' WHERE id = ?",
                         (round_ids[4],))
        await db.commit()
    await _carry_forward(db_file, round_ids[4], division_id)


@pytest.mark.xfail(strict=True, reason="#840: a re-score writes the raw sum over a total set at "
                                       "a return")
@pytest.mark.parametrize(
    "change, number, total",
    [
        pytest.param(_round_1_rescored_unchanged, 3, 5, id="a: round 1 re-scored unchanged"),
        pytest.param(_raced_round_2_after_all, 3, 3, id="b: a correction lowers the actual to 3"),
        pytest.param(_missed_round_3_after_all, 3, 5, id="c: a correction raises it to 9"),
        pytest.param(_round_4_approved, 4, 5,
                     id="d: round 4 raced before the return, approved after it"),
        pytest.param(_rounds_4_and_5_approved, 5, 8, id="e: round 5 raced after the return"),
    ],
)
async def test_a_recalculation_keeps_a_total_set_at_a_return(tmp_path, change, number, total):
    """`_capped_at_a_return`'s driver, their total set to 5 at a return over an actual 7, and the
    change the case names made and carried forward: (a) round 1 re-scored from its results with
    nothing changed; (b) a correction of round 2 lowering the actual to 3; (c) a correction of
    round 3 raising it to 9; (d) round 4, raced before the return, approved after it, charging 2;
    (e) round 4 so, then round 5, raced after the return, charging 3.

    The total on the round the case names is (a) 5, (b) 3, (c) 5, (d) 5 and (e) 8: a re-score
    holds the total set at the return, a correction moves it within that figure and never above
    it, a round raced before the return counts within it, and a round raced after it adds in
    full, though the round's cells then sum to 12."""
    db_file, division_id, round_ids = await _capped_at_a_return(tmp_path)

    await change(db_file, division_id, round_ids)

    assert await _total(db_file, round_ids[number - 1]) == total
    if number == 5:
        awarded = [await _awarded(db_file, rid) for rid in round_ids]
        assert (awarded, sum(awarded)) == ([3, 4, 0, 2, 3], 12)
