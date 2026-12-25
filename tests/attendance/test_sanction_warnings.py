"""The warning of the sanctions an approval applies, before it is approved (#722).

Attendance reads, without writing, the totals a change would leave (the review of a round, an
amendment's last stage, a points amendment and a penalty change) and names each driver it would
move to Reserve or sack, counting the pardons staged. Results asks for the lines through the hook
(`AttendanceAfterReview.sanction_warnings`); the penalty commands through
`penalty_change_warnings`.

These tests read the lines loosely, by driver and by the sanction a line names, so that the
wording may be tuned without them: a line naming ``<@id>`` and "no sanction" is a driver the
division's last round spares, one naming "sack" an autosack and one naming "Reserve" an
autoreserve.

`test_the_warning_names_exactly_whom_the_change_then_sanctions` is the pin the projection is held
to: for each kind of change it reads the warning, then carries out the change's own writes and
asks `owed_sanctions` whom it sanctions, and the two must agree.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest

from leaguebot.attendance.services.scoring import attendance_recompute, attendance_scoring
from leaguebot.attendance.services.sanctions.attendance_sanctions import owed_sanctions
from leaguebot.framework.db.database import get_connection, run_migrations
from leaguebot.results.services.review.review_state import StagedPardon


NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
SEASON_ID = 51
DIVISION_ID = 61
#: Full-time drivers of team Alpha, and the stand-in of the Reserve team; each profile's Discord
#: id is its own number.
LIAM, STAND_IN, MARCO = 101, 102, 103
ALPHA, RESERVE = 10, 11
#: The penalties: no RSVP 2, absent 3, no-show 4. Auto-reserve is at 6 and auto-sack at 10.
NO_RSVP_PENALTY, ABSENT_PENALTY, NO_SHOW_PENALTY = 2, 3, 4
UNDER_REVIEW = "AWAITING_REPORT_VERDICTS"

#: Who missed what. Round 1: Liam accepted and did not race (4 points), Marco did not RSVP and
#: did not race (5). Round 2: both raced. Round 3: as each test gives it.
ROUNDS_1_AND_2 = {
    1: {LIAM: ("ACCEPTED", False), MARCO: ("NO_RSVP", False)},
    2: {LIAM: ("ACCEPTED", True), MARCO: ("ACCEPTED", True)},
}
#: Round 3, which carries both over a limit: Liam is a no-show (4 + 4 = 8, auto-reserve) and Marco
#: again neither RSVPs nor races (5 + 5 = 10, auto-sack).
BOTH_MISS_ROUND_3 = {LIAM: ("ACCEPTED", False), MARCO: ("NO_RSVP", False)}
#: Round 3 with both racing, which carries neither anywhere.
BOTH_RACE_ROUND_3 = {LIAM: ("ACCEPTED", True), MARCO: ("ACCEPTED", True)}


async def _league(
    tmp_path, *, statuses: dict[int, str], attendance: dict[int, dict[int, tuple[str, bool]]],
    pardons: dict[tuple[int, int], str] | None = None, attendance_on: bool = True,
    autoreserve: int | None = 6, autosack: int | None = 10, signed_off: tuple[int, ...] = (),
) -> str:
    """Season 51, ongoing, with division Pro: team Alpha seats Liam and Marco full-time and the
    Reserve team a stand-in, every placement confirmed. Round *n* has id *n* and the status
    *statuses* gives it. *attendance* gives, by round, each driver's RSVP and whether they raced
    (a Feature Race result); a stand-in given a round is allocated to Alpha for it. *pardons*
    gives a pardon recorded on a driver's row of a round. Every approved round is then scored in
    order by attendance's own writers, so its stored totals are those the bot keeps; a round not
    approved has its rows' attended flags unset, as before its review is approved."""
    db_path = os.path.join(str(tmp_path), "warnings.db")
    await run_migrations(db_path)
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO attendance_config (id, module_enabled, autoreserve_threshold, "
            "autosack_threshold, no_rsvp_penalty, absent_penalty, no_show_penalty) "
            "VALUES (1, ?, ?, ?, ?, ?, ?)",
            (int(attendance_on), autoreserve, autosack, NO_RSVP_PENALTY, ABSENT_PENALTY,
             NO_SHOW_PENALTY),
        )
        await db.execute(
            "INSERT INTO seasons (id, season_number, start_date, status, stage) "
            "VALUES (?, 6, '2026-01-01', 'ACTIVE', 'ONGOING')",
            (SEASON_ID,),
        )
        await db.execute(
            "INSERT INTO divisions (id, season_id, name, tier, mention_role_id) "
            "VALUES (?, ?, 'Pro', 1, 555)",
            (DIVISION_ID, SEASON_ID),
        )
        for number, status in sorted(statuses.items()):
            await db.execute(
                "INSERT INTO rounds (id, division_id, round_number, format, track_name, "
                "scheduled_at, status) VALUES (?, ?, ?, 'NORMAL', 'Silverstone', ?, ?)",
                (number, DIVISION_ID, number, f"2026-0{number}-01T18:00:00+00:00", status),
            )
        for team_id, name, is_reserve in ((ALPHA, "Alpha", 0), (RESERVE, "Reserve", 1)):
            await db.execute(
                "INSERT INTO team_instances (id, division_id, name, full_name, max_seats, "
                "is_reserve) VALUES (?, ?, ?, ?, 6, ?)",
                (team_id, DIVISION_ID, name, name, is_reserve),
            )
        for seat_id, team_id, seat, profile in ((20, ALPHA, 1, LIAM), (21, ALPHA, 2, MARCO),
                                                (22, RESERVE, 1, STAND_IN)):
            state = "NOT_SIGNED_UP" if profile in signed_off else "ASSIGNED"
            await db.execute(
                "INSERT INTO driver_profiles (id, discord_user_id, current_state) "
                "VALUES (?, ?, ?)",
                (profile, str(profile), state),
            )
            await db.execute(
                "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
                "VALUES (?, ?, ?, ?)",
                (seat_id, team_id, seat, profile),
            )
            await db.execute(
                "INSERT INTO driver_season_assignments (driver_profile_id, season_id, "
                "division_id, team_seat_id, committed) VALUES (?, ?, ?, ?, 1)",
                (profile, SEASON_ID, DIVISION_ID, seat_id),
            )
        for number, drivers in sorted(attendance.items()):
            session = await db.execute(
                "INSERT INTO session_results (round_id, division_id, session_type, status, "
                "config_name) VALUES (?, ?, 'FEATURE_RACE', 'ACTIVE', 'Standard')",
                (number, DIVISION_ID),
            )
            position = 0
            for profile, (rsvp, raced) in sorted(drivers.items()):
                await db.execute(
                    "INSERT INTO driver_round_attendance (round_id, division_id, "
                    "driver_profile_id, rsvp_status, assigned_team_id, seat_kind) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        number, DIVISION_ID, profile, rsvp,
                        ALPHA if profile == STAND_IN else None,
                        "RESERVE" if profile == STAND_IN else "FULL_TIME",
                    ),
                )
                if raced:
                    position += 1
                    await db.execute(
                        "INSERT INTO race_session_results (session_result_id, driver_user_id, "
                        "team_instance_id, finishing_position, outcome, base_time_ms, "
                        "points_awarded, driver_profile_id) "
                        "VALUES (?, ?, ?, ?, 'CLASSIFIED', 3600000, 0, ?)",
                        (session.lastrowid, profile, ALPHA, position, profile),
                    )
        for (number, profile), pardon_type in (pardons or {}).items():
            await db.execute(
                "INSERT INTO attendance_pardons (attendance_id, pardon_type, justification, "
                "granted_by, granted_at) VALUES (?, ?, 'Excused', 1, ?)",
                (await _row_id_on(db, number, profile), pardon_type, NOW.isoformat()),
            )
        for number, status in sorted(statuses.items()):
            if status in ("AWAITING_APPEAL_VERDICTS", "FINAL") and number in attendance:
                await attendance_scoring.record_attendance_from_results_full_recompute(
                    db_path, number, DIVISION_ID, db=db
                )
                await attendance_scoring.distribute_attendance_points(
                    db_path, number, DIVISION_ID, db=db
                )
        await db.commit()
    return db_path


async def _row_id_on(db, round_id: int, profile: int) -> int:
    row = await (await db.execute(
        "SELECT id FROM driver_round_attendance WHERE round_id = ? AND driver_profile_id = ?",
        (round_id, profile),
    )).fetchone()
    return int(row["id"])


async def _staged(db_path: str, round_id: int, profile: int, pardon_type: str) -> StagedPardon:
    """A pardon of *pardon_type* staged on the driver's row of the round."""
    async with get_connection(db_path) as db:
        attendance_id = await _row_id_on(db, round_id, profile)
    return StagedPardon(
        driver_user_id=profile, driver_profile_id=profile, attendance_id=attendance_id,
        pardon_type=pardon_type, justification="Excused", grantor_id=1,
    )


async def _drop_results(db_path: str, round_id: int, profiles: tuple[int, ...]) -> None:
    """The round's corrected classification, which an amendment's first stage has committed:
    *profiles* no longer have a result in it."""
    async with get_connection(db_path) as db:
        for profile in profiles:
            await db.execute(
                "DELETE FROM race_session_results WHERE driver_profile_id = ? AND "
                "session_result_id IN (SELECT id FROM session_results WHERE round_id = ?)",
                (profile, round_id),
            )
        await db.commit()


async def _recorded_attending(db_path: str, round_id: int, profile: int) -> None:
    """*profile* is recorded as having attended the round though they hold no result in it, as a
    manager's correction or a check-in leaves a driver, and the round's points are distributed
    again from that record, as attendance's own writer does."""
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE driver_round_attendance SET attended = 1 "
            "WHERE round_id = ? AND driver_profile_id = ?",
            (round_id, profile),
        )
        await attendance_scoring.distribute_attendance_points(
            db_path, round_id, DIVISION_ID, db=db
        )
        await db.commit()


async def _amended_round_2(db_path: str) -> None:
    """Round 2's corrected classification, without Liam or Marco, as an amendment's first stage
    commits it."""
    await _drop_results(db_path, 2, (LIAM, MARCO))


async def _marco_recorded_attending_round_3(db_path: str) -> None:
    """Marco is recorded as attending round 3 though he holds no result there, so he stays at 5: a
    rebuild of round 3 from its results would make him a no-show and take him to 9."""
    await _recorded_attending(db_path, 3, MARCO)


def _hook(db_path: str) -> Any:
    from leaguebot.attendance.services.hooks.attendance_after_review import (
        AttendanceAfterReview,
    )

    bot = MagicMock()
    bot.db_path = db_path
    return AttendanceAfterReview(bot, MagicMock())


def _named(lines: list[str]) -> dict[int, str]:
    """Each driver the lines name, by Discord id, with what the line says befalls them:
    ``"NONE"`` (the last round spares them), ``"AUTOSACK"`` or ``"AUTORESERVE"``."""
    named: dict[int, str] = {}
    for line in lines:
        mention = re.search(r"<@(\d+)>", line)
        if mention is None:
            continue
        lowered = line.lower()
        if "no sanction" in lowered:
            named[int(mention.group(1))] = "NONE"
        elif "sack" in lowered:
            named[int(mention.group(1))] = "AUTOSACK"
        elif "reserve" in lowered:
            named[int(mention.group(1))] = "AUTORESERVE"
    return named


def _line_of(lines: list[str], profile: int) -> str:
    return next(line for line in lines if f"<@{profile}>" in line)


async def test_the_warning_names_each_driver_the_review_carries_over_the_limit(tmp_path):
    """Rounds 1 and 2 of Pro are final and round 3 is under review, round 4 still to race.
    Round 3 takes Liam, a no-show, to 8 points (auto-reserve at 6) and Marco, who neither RSVPed
    nor raced, to 10 (auto-sack at 10). The review's warning names Liam as moved to Reserve and
    Marco as sacked, each line carrying the driver's total."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "NOT_RUN"},
        attendance={**ROUNDS_1_AND_2, 3: BOTH_MISS_ROUND_3},
    )

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=3, latest_round_id=3, mode="review"
    )

    assert _named(lines) == {LIAM: "AUTORESERVE", MARCO: "AUTOSACK"}
    assert "8" in _line_of(lines, LIAM)
    assert "10" in _line_of(lines, MARCO)


async def test_a_staged_pardon_keeping_a_driver_under_the_limit_drops_them(tmp_path):
    """As above, but the manager has staged a no-show pardon for Liam in round 3's review, which
    keeps him at 4, and Marco carries a no-RSVP pardon already recorded on round 3, which takes him
    to 8 rather than 10. The warning no longer names Liam, and names Marco as moved to Reserve,
    not sacked."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "NOT_RUN"},
        attendance={**ROUNDS_1_AND_2, 3: BOTH_MISS_ROUND_3}, pardons={(3, MARCO): "NO_RSVP"},
    )
    staged = await _staged(db_path, 3, LIAM, "NO_SHOW")

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=3, latest_round_id=3, mode="review", pardons=[staged]
    )

    assert _named(lines) == {MARCO: "AUTORESERVE"}


async def test_at_the_last_round_the_warning_says_no_sanction_applies(tmp_path):
    """Round 3 is under review and round 4 is cancelled, so round 3 is Pro's last round. Liam was
    already at 8, over the auto-reserve limit, after round 2 (a sanction discarded then); round 3
    takes Marco to 10. The warning names both, each as reaching the limit with no sanction applied,
    and names nobody as moved to Reserve or sacked."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "CANCELLED"},
        attendance={
            1: ROUNDS_1_AND_2[1],
            2: {LIAM: ("ACCEPTED", False), MARCO: ("ACCEPTED", True)},
            3: {LIAM: ("ACCEPTED", True), MARCO: ("NO_RSVP", False)},
        },
    )

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=3, latest_round_id=3, mode="review"
    )

    assert _named(lines) == {LIAM: "NONE", MARCO: "NONE"}


@pytest.mark.parametrize("autosack,named", [
    pytest.param(10, {LIAM: "AUTORESERVE"}, id="stand-in-over-the-autoreserve-limit-alone"),
    pytest.param(8, {LIAM: "AUTOSACK", STAND_IN: "AUTOSACK"}, id="stand-in-on-the-autosack-limit"),
])
async def test_a_reserve_team_driver_is_named_for_an_autosack_only_and_a_signed_off_driver_never(tmp_path, autosack, named):
    """Round 3 under review takes Liam to 8 and Marco to 10, as in the first test, but Marco has
    signed off; and the Reserve team's stand-in, allocated to Alpha in rounds 1 and 3 and a
    no-show in both, reaches 8. Auto-reserve is at 6. With auto-sack at 10, the warning names
    Liam alone, as moved to Reserve: a driver in the Reserve team is not moved there, and a
    signed-off driver is not sacked. With auto-sack at 8, it names Liam and the stand-in, each
    as sacked: an autosack reaches a Reserve-team driver as any other, while Marco, signed off,
    is still not named."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "NOT_RUN"},
        attendance={
            1: {**ROUNDS_1_AND_2[1], STAND_IN: ("ACCEPTED", False)},
            2: ROUNDS_1_AND_2[2],
            3: {**BOTH_MISS_ROUND_3, STAND_IN: ("ACCEPTED", False)},
        },
        signed_off=(MARCO,), autosack=autosack,
    )

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=3, latest_round_id=3, mode="review"
    )

    assert _named(lines) == named


#: The rounds after which a correction leaves the Reserve team's stand-in on the autosack limit
#: of 8, sitting out round 3: ``(round 4's status, the stand-in raced round 2 before the
#: correction, the round whose amendment is warned of, what the warning says befalls them)``.
RESERVE_CORRECTED_CASES = [
    pytest.param("NOT_RUN", True, 2, "AUTOSACK", id="not-the-last-round"),
    pytest.param("CANCELLED", False, 3, "NONE", id="the-last-round"),
]


@pytest.mark.parametrize("round_4,raced_round_2,subject,named", RESERVE_CORRECTED_CASES)
async def test_a_reserve_taken_over_the_limit_by_a_correction_is_named_though_they_sat_out_the_round_judged(  # noqa: E501
    tmp_path, round_4, raced_round_2, subject, named,
):
    """Rounds 1 to 3 of Pro are final; auto-reserve is at 6 and auto-sack at 8, and Liam (4) and
    Marco (5) stay under both. The Reserve team's stand-in was allocated to Alpha in rounds 1 and 2
    and accepted both, a no-show in round 1 (4 points), and sat out round 3.

    With round 4 still to race, the stand-in raced round 2, and an amendment of round 2 has
    committed a classification without them: its last stage makes them a no-show there, taking
    them to 8, and the warning, judged at round 3, names them as sacked on 8 points, though they
    hold no total at round 3. With round 4 cancelled, round 3 is the division's last round and
    round 2 already corrected, the stand-in a no-show there on 8: the warning of round 3's
    amendment names them on 8 points, saying no sanction applies, this being the last round. An
    amendment of round 2 is never the last-round case: it is judged at round 2."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: "FINAL", 4: round_4},
        attendance={
            1: {**ROUNDS_1_AND_2[1], STAND_IN: ("ACCEPTED", False)},
            2: {**ROUNDS_1_AND_2[2], STAND_IN: ("ACCEPTED", raced_round_2)},
            3: BOTH_RACE_ROUND_3,
        },
        autosack=8,
    )
    if raced_round_2:
        await _drop_results(db_path, 2, (STAND_IN,))

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=subject, latest_round_id=3, mode="amendment"
    )

    assert _named(lines) == {STAND_IN: named}
    assert "8 points, limit 8" in _line_of(lines, STAND_IN)


#: Rounds 1 to 3 final with both drivers racing rounds 2 and 3: Liam at 4 and Marco at 5 after
#: each. Liam carries a no-show pardon recorded on round 2, which changed nothing while he raced.
ALL_FINAL = {**ROUNDS_1_AND_2, 3: BOTH_RACE_ROUND_3}


async def test_an_amendment_projects_its_rebuild_and_exact_pardons(tmp_path):
    """Rounds 1 to 3 of Pro are final, round 4 still to race; Liam has a no-show pardon recorded
    on round 2. An amendment of round 2 has committed a classification without Liam or Marco, and
    its last stage keeps exactly the pardons it stages: a no-show pardon for Marco, Liam's dropped.
    Round 2 is rebuilt both ways, so both are no-shows there: Marco is pardoned and stays at 5,
    Liam goes to 8, carried to round 3. The warning of the amendment's last stage names Liam
    alone, as moved to Reserve."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: "FINAL", 4: "NOT_RUN"},
        attendance=ALL_FINAL, pardons={(2, LIAM): "NO_SHOW"},
    )
    await _drop_results(db_path, 2, (LIAM, MARCO))
    staged = await _staged(db_path, 2, MARCO, "NO_SHOW")

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=2, latest_round_id=3, mode="amendment", pardons=[staged]
    )

    assert _named(lines) == {LIAM: "AUTORESERVE"}


async def _marco_moved_to_reserve(db_path: str) -> None:
    """Marco leaves his seat in Alpha for a seat of the Reserve team, his placement committed, as a
    manager's move after round 3 leaves him; his attendance rows are untouched."""
    async with get_connection(db_path) as db:
        await db.execute("UPDATE team_seats SET driver_profile_id = NULL WHERE id = 21")
        await db.execute(
            "INSERT INTO team_seats (id, team_instance_id, seat_number, driver_profile_id) "
            "VALUES (23, ?, 2, ?)",
            (RESERVE, MARCO),
        )
        await db.execute(
            "UPDATE driver_season_assignments SET team_seat_id = 23 WHERE driver_profile_id = ?",
            (MARCO,),
        )
        await db.commit()


async def test_an_amendment_s_warning_rescores_a_driver_moved_to_reserve_since(tmp_path):
    """Rounds 1 to 3 of Pro are final, round 4 still to race; auto-sack is at 9. Marco held a
    full-time seat in Alpha for all three, so his rows are recorded full-time: round 1 he neither
    RSVPed nor raced (5 points), rounds 2 and 3 he raced, and he carries a no-show pardon recorded
    on round 2. After round 3 he is moved to the Reserve team. An amendment of round 2 commits a
    classification without him, and its last stage stages no pardon, so Marco's is dropped: round 2
    makes him a no-show (4), taking him to 9. The warning of the amendment's last stage names Marco
    as sacked on 9 points: the round is re-scored by the seat he held for it, not the one he holds
    now. Liam, at 4, is not named."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: "FINAL", 4: "NOT_RUN"},
        attendance=ALL_FINAL, pardons={(2, MARCO): "NO_SHOW"}, autosack=9,
    )
    await _marco_moved_to_reserve(db_path)
    await _drop_results(db_path, 2, (MARCO,))

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=2, latest_round_id=3, mode="amendment", pardons=[]
    )

    assert _named(lines) == {MARCO: "AUTOSACK"}
    assert "9 points, limit 9" in _line_of(lines, MARCO)


async def test_a_penalty_change_projects_every_round_at_the_new_value(tmp_path):
    """Rounds 1 to 3 of Pro are final, round 4 still to race, and the season is ongoing: Liam was
    a no-show in round 1 (4 points) and Marco neither RSVPed nor raced (5). Raising the no-show
    penalty to 6 would take Liam to 6 from round 1 on. The penalty command's warning names Liam
    alone, as moved to Reserve, and reading it changes neither the penalty nor any total."""
    from leaguebot.attendance.services.settings.penalty_recalculation import (
        penalty_change_warnings,
    )

    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: "FINAL", 4: "NOT_RUN"},
        attendance=ALL_FINAL,
    )

    lines = await penalty_change_warnings(db_path, SEASON_ID, "no-show-penalty", 6)

    assert _named(lines) == {LIAM: "AUTORESERVE"}
    async with get_connection(db_path) as db:
        config = await (await db.execute(
            "SELECT no_show_penalty FROM attendance_config"
        )).fetchone()
        total = await (await db.execute(
            "SELECT total_points_after FROM driver_round_attendance "
            "WHERE round_id = 3 AND driver_profile_id = ?", (LIAM,)
        )).fetchone()
    assert config["no_show_penalty"] == NO_SHOW_PENALTY
    assert total["total_points_after"] == 4


async def test_the_projection_is_empty_where_attendance_holds_no_configuration(tmp_path):
    """Rounds 1 and 2 of Pro are final and round 3 is under review, taking Liam to 8 and Marco to
    10. Projected with the configuration stored, the review leaves totals for round 3; once the
    configuration row is gone, the projection of the same review is empty, so nobody is warned.
    Pins what the projection does where no penalties are stored, which reading them through one
    function shared with the other readers must not change."""
    from leaguebot.attendance.services.sanctions.sanction_warnings import (
        REVIEW,
        projected_totals_on,
    )

    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "NOT_RUN"},
        attendance={**ROUNDS_1_AND_2, 3: BOTH_MISS_ROUND_3},
    )

    async with get_connection(db_path) as db:
        configured = await projected_totals_on(
            db, DIVISION_ID, from_round_id=3, latest_round_id=3, mode=REVIEW
        )
        await db.execute("DELETE FROM attendance_config")
        unconfigured = await projected_totals_on(
            db, DIVISION_ID, from_round_id=3, latest_round_id=3, mode=REVIEW
        )

    assert configured[3][MARCO] == 10
    assert unconfigured == {}


async def _returned_on_5(db_path: str, capped: tuple[int, ...], scored: int) -> None:
    """Marco came back from an auto-sack at a limit of 6 (auto-reserve off): his rows of the rounds
    *capped* carry the cap of 5 a return sets, and his total after round *scored*, the latest
    scored at the return, reads 5."""
    async with get_connection(db_path) as db:
        await db.execute(
            "UPDATE attendance_config SET autoreserve_threshold = NULL, autosack_threshold = 6"
        )
        await db.execute(
            "UPDATE driver_round_attendance SET total_cap = 5 WHERE driver_profile_id = ? "
            f"AND round_id IN ({', '.join('?' for _ in capped)})",
            (MARCO, *capped),
        )
        await db.execute(
            "UPDATE driver_round_attendance SET total_points_after = 5 "
            "WHERE driver_profile_id = ? AND round_id = ?",
            (MARCO, scored),
        )
        await db.commit()


async def _marco_returned_after_round_2(db_path: str) -> None:
    """Marco, on 7 after round 2, came back with his round-2 row capped at 5."""
    await _returned_on_5(db_path, (2,), 2)


async def _marco_returned_with_round_4_raced(db_path: str) -> None:
    """Marco, on 7 after round 3, came back once round 4 was raced: his rows of rounds 3 and 4 are
    capped at 5, round 4's not yet scored."""
    await _returned_on_5(db_path, (3, 4), 3)


#: The rounds a review of each case approves.
REVIEWED = {
    "review": 3, "review-at-the-last-round": 3, "review-out-of-order": 2,
    "review-after-a-return": 3, "review-of-a-round-capped-at-a-return": 4,
}


async def _warned_and_owed(
    db_path: str, case: str
) -> tuple[dict[int, str], dict[int, str], list[str]]:
    """The drivers the warning of the change *case* names as sanctioned, then those
    `owed_sanctions` names once the change's own writes are made, on one connection left
    uncommitted, then the warning's lines as given."""
    hook = _hook(db_path)
    if case == "penalties":
        from leaguebot.attendance.services.settings.penalty_recalculation import (
            penalty_change_warnings,
        )

        warned = await penalty_change_warnings(db_path, SEASON_ID, "no-show-penalty", 6)
    else:
        subject, latest, mode, pardons = {
            "review": (3, 3, "review", ()),
            "review-at-the-last-round": (3, 3, "review", ()),
            "review-out-of-order": (2, 3, "review", ()),
            "review-after-a-return": (3, 3, "review", ()),
            "review-of-a-round-capped-at-a-return": (4, 4, "review", ()),
            "amendment": (2, 3, "amendment", (await _staged(db_path, 2, MARCO, "NO_SHOW"),)),
            "points": (3, 3, "points", ()),
        }[case]
        warned = await hook.sanction_warnings(
            DIVISION_ID, subject_round_id=subject, latest_round_id=latest, mode=mode,
            pardons=pardons,
        )
    warned_sanctions = {
        profile: sanction for profile, sanction in _named(warned).items() if sanction != "NONE"
    }

    async with get_connection(db_path) as db:
        if case in REVIEWED:
            # A report approval: the round approved, then its attendance recorded with its
            # pardons, so that the totals carried to a later round already approved count it
            # (#722), then the sanctions owed read.
            subject = REVIEWED[case]
            await db.execute(
                "UPDATE rounds SET status = 'AWAITING_APPEAL_VERDICTS' WHERE id = ?", (subject,)
            )
            await hook.record_on(db, subject, DIVISION_ID, [], NOW)
        elif case == "amendment":
            subject = 2
            await hook.rewrite_pardons_on(db, subject, list(pardons), NOW)
            await hook.recalculate_on(db, subject, DIVISION_ID)
        elif case == "points":
            # A points amendment changes nobody's attendance (#722): the totals are carried
            # forward from the latest round, and no attended flag is rebuilt from its results.
            subject = 3
            await attendance_recompute._recalculate_forward(
                db_path, subject, DIVISION_ID, recompute="none", db=db
            )
        else:
            # A penalty change: the value saved, then a sync from the first approved round.
            subject = 1
            await db.execute("UPDATE attendance_config SET no_show_penalty = 6")
            await attendance_recompute._recalculate_forward(
                db_path, subject, DIVISION_ID, recompute="all", db=db
            )
        owed, _signed_off = await owed_sanctions(db_path, subject, DIVISION_ID, SEASON_ID, db=db)
        await db.rollback()
    return warned_sanctions, {
        int(candidate["driver_profile_id"]): candidate["sanction"] for candidate in owed
    }, list(warned)


#: A round in which Liam races and Marco races without having RSVPed (2 points).
AFTER_A_RETURN = {LIAM: ("ACCEPTED", True), MARCO: ("NO_RSVP", True)}

#: The changes the warning is held to, each with Pro's rounds and attendance:
#: ``(case, round statuses, attendance, recorded pardons, a step on the league before the
#: change)``.
CONSISTENCY_CASES = [
    # Round 3's review in order: Liam to 8 and Marco to 10.
    pytest.param("review", {1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "NOT_RUN"},
                 {**ROUNDS_1_AND_2, 3: BOTH_MISS_ROUND_3}, {}, None, id="review"),
    # The same review where round 4 is cancelled, so round 3 is the last and nobody is
    # sanctioned.
    pytest.param("review-at-the-last-round",
                 {1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "CANCELLED"},
                 {**ROUNDS_1_AND_2, 3: BOTH_MISS_ROUND_3}, {}, None,
                 id="review-at-the-last-round"),
    # Round 2 reviewed after round 3 is already final: Liam, a no-show in round 2, reaches 8
    # there, and round 3's total is whatever the approval carries to it.
    pytest.param("review-out-of-order",
                 {1: "FINAL", 2: UNDER_REVIEW, 3: "FINAL", 4: "NOT_RUN"},
                 {1: ROUNDS_1_AND_2[1], 2: {LIAM: ("ACCEPTED", False), MARCO: ("ACCEPTED", True)},
                  3: BOTH_RACE_ROUND_3}, {}, None, id="review-out-of-order"),
    # Round 2 amended without Liam or Marco, Liam's recorded pardon dropped and Marco pardoned.
    pytest.param("amendment", {1: "FINAL", 2: "FINAL", 3: "FINAL", 4: "NOT_RUN"}, ALL_FINAL,
                 {(2, LIAM): "NO_SHOW"}, _amended_round_2, id="amendment"),
    # A points amendment once round 3, a no-show for Liam, left him at 8, and Marco, with no
    # result in round 3 but recorded as attending it, at 5.
    pytest.param("points", {1: "FINAL", 2: "FINAL", 3: "FINAL", 4: "NOT_RUN"},
                 {**ROUNDS_1_AND_2, 3: {LIAM: ("ACCEPTED", False), MARCO: ("ACCEPTED", False)}},
                 {}, _marco_recorded_attending_round_3, id="points"),
    # The no-show penalty raised from 4 to 6, taking Liam to 6 from round 1.
    pytest.param("penalties", {1: "FINAL", 2: "FINAL", 3: "FINAL", 4: "NOT_RUN"}, ALL_FINAL,
                 {}, None, id="penalties"),
    # Marco, on 7 after rounds 1 and 2 (5 and 2), came back from an auto-sack at 6 with his
    # round-2 total set to 5. Round 3's review charges him 2: 7, not the raw sum's 9.
    pytest.param("review-after-a-return",
                 {1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "NOT_RUN"},
                 {1: ROUNDS_1_AND_2[1], 2: AFTER_A_RETURN, 3: AFTER_A_RETURN}, {},
                 _marco_returned_after_round_2, id="review-after-a-return"),
    # Marco, on 7 after round 3, came back after round 4 was raced: his rows of rounds 3 and 4
    # are capped at 5. Round 4's review charges him 2, and he stays on 5.
    pytest.param("review-of-a-round-capped-at-a-return",
                 {1: "FINAL", 2: "FINAL", 3: "FINAL", 4: UNDER_REVIEW, 5: "NOT_RUN"},
                 {1: ROUNDS_1_AND_2[1], 2: ROUNDS_1_AND_2[2], 3: AFTER_A_RETURN,
                  4: AFTER_A_RETURN}, {},
                 _marco_returned_with_round_4_raced, id="review-of-a-round-capped-at-a-return"),
]


@pytest.mark.parametrize("case,statuses,attendance,pardons,before", CONSISTENCY_CASES)
async def test_the_warning_names_exactly_whom_the_change_then_sanctions(
    tmp_path, case, statuses, attendance, pardons, before,
):
    """For each kind of change in Pro (a round's review, in order, at the division's last round,
    after a later round is already final, after a return from an auto-sack set Marco's total to 5,
    and of a round raced before that return, whose row carries the cap; an amendment of round 2 that drops Liam and Marco
    from its classification; a points amendment, with Marco recorded as attending round 3 though he
    has no result there, whom a rebuild of round 3 would take over the limit; and the no-show
    penalty raised to 6), the warning is read first, then the change's own writes are made and
    attendance asked whom the change sanctions. The drivers the warning names as moved to Reserve
    or sacked, and the sanction for each, are exactly those. A points amendment's heading names
    the division, its panel carrying one warning for each; a review's does not. After the return,
    round 3 takes Marco to 7 and both name him sacked on 7, not the raw sum's 9; round 4's review
    holds him on 5, and neither names anybody."""
    db_path = await _league(tmp_path, statuses=statuses, attendance=attendance, pardons=pardons)
    if before is not None:
        await before(db_path)

    warned, owed, lines = await _warned_and_owed(db_path, case)

    assert warned == owed
    if case == "review-after-a-return":
        assert warned == {MARCO: "AUTOSACK"}
        assert "7 points, limit 6" in _line_of(lines, MARCO)
    elif case == "review-of-a-round-capped-at-a-return":
        assert lines == []
    named = len(lines) - 1
    if case == "points":
        assert lines[0] == f"**Attendance limits reached on approval in Pro ({named}):**"
    elif case == "review":
        assert lines[0] == f"**Attendance limits reached on approval ({named}):**"


#: The leagues in which no warning is owed: ``(attendance on, auto-reserve, auto-sack, round 3)``.
NO_WARNING_CASES = [
    pytest.param(False, 6, 10, BOTH_MISS_ROUND_3, id="attendance-off"),
    pytest.param(True, None, None, BOTH_MISS_ROUND_3, id="no-threshold-set"),
    pytest.param(True, 6, 10, BOTH_RACE_ROUND_3, id="nobody-reaches-a-limit"),
]


@pytest.mark.parametrize("attendance_on,autoreserve,autosack,round_3", NO_WARNING_CASES)
async def test_no_warning_while_attendance_is_off_or_no_threshold_is_set(
    tmp_path, attendance_on, autoreserve, autosack, round_3,
):
    """Round 3 of Pro is under review, round 4 still to race. With attendance off, or with
    neither threshold set, though round 3 would take Liam to 8 and Marco to 10; or with both
    racing round 3, so neither reaches a limit: the hook gives no warning lines at all."""
    db_path = await _league(
        tmp_path, statuses={1: "FINAL", 2: "FINAL", 3: UNDER_REVIEW, 4: "NOT_RUN"},
        attendance={**ROUNDS_1_AND_2, 3: round_3}, attendance_on=attendance_on,
        autoreserve=autoreserve, autosack=autosack,
    )

    lines = await _hook(db_path).sanction_warnings(
        DIVISION_ID, subject_round_id=3, latest_round_id=3, mode="review"
    )

    assert lines == []
